"""Screenshot retrieval: CLIP search, face-tag frames and scene scoring."""
import asyncio
import math
import time
from typing import Awaitable, Callable, Iterable, Optional
from models.chat import MAX_VISUAL_RANGE_SECONDS
from services.image_embedding_service import image_embedding_service
from services.chat.context import _chat_user_id, _hash_resources_allowed, _run_in_executor, get_transcription_from_any_source
from services.chat import frame_check
from services.chat.visual_diagnostics import VisualDiagnostics
from services.chat.query import (
    _asks_to_see,
    _has_visual_subject,
    _clean_query_for_retrieval,
    _extract_all_speakers_from_query,
    _extract_time_range,
    _query_matches_user_visual_terms,
    _visual_query_variants,
)
from services.chat.visual_refs import _cosine_similarity, _load_speaker_face_embeddings, _load_speaker_reference_embedding, _owner_scoped_screenshot_url, _parse_vector, _timestamp_from_screenshot_url


def _format_visual_results(
    image_results: list[dict], video_hash: str
) -> tuple[list[dict], list[str], str, list[dict]]:
    owned_image_results = []
    for result in image_results:
        screenshot_reference = (
            result.get('screenshot_url') or result.get('screenshot_path', '')
        )
        screenshot_url = _owner_scoped_screenshot_url(
            screenshot_reference, video_hash
        )
        if not screenshot_url:
            continue
        result = dict(result)
        result['screenshot_url'] = screenshot_url
        result.pop('screenshot_path', None)
        owned_image_results.append(result)

    image_paths = [result['screenshot_url'] for result in owned_image_results]
    visual_parts = []
    visual_sources = []
    for i, img_result in enumerate(owned_image_results):
        metadata = img_result['metadata']
        screenshot_url = img_result['screenshot_url']

        speaker_display = ', '.join(img_result.get('likely_speakers', [])) or metadata.get('speaker') or 'unknown'
        caption_note = f", Caption: {img_result['caption']}" if img_result.get('caption') else ''
        visual_parts.append(
            f"Screenshot {i+1} - Timestamp: {metadata['start']:.2f}s - {metadata['end']:.2f}s"
            f"{_people_note(img_result)}{caption_note}"
        )

        visual_sources.append({
            "start_time": f"{int(metadata['start'] // 3600):02d}:{int((metadata['start'] % 3600) // 60):02d}:{int(metadata['start'] % 60):02d}",
            "end_time": f"{int(metadata['end'] // 3600):02d}:{int((metadata['end'] % 3600) // 60):02d}:{int(metadata['end'] % 60):02d}",
            "start": metadata['start'],
            "end": metadata['end'],
            "speaker": speaker_display,
            "screenshot_url": screenshot_url,
            "type": "visual",
            "likely_speakers": img_result.get('likely_speakers', []),
            "overlap_score": img_result.get('overlap_score', 0),
            "visual_query_variant": img_result.get('visual_query_variant'),
            "visual_similarity": img_result.get('similarity'),
            "hybrid_score": img_result.get('hybrid_score'),
            "face_score": img_result.get('face_score'),
            "caption": img_result.get("caption"),
            "caption_similarity": img_result.get("caption_similarity"),
            "source_kind": img_result.get('source') or "clip",
            "frame_check": img_result.get("frame_check"),
            "evidence_label": (
                "Time range"
                if img_result.get("source") == "time_range"
                else "Identity match"
                if img_result.get('source') == "face_tag"
                else "Caption match"
                if img_result.get("source") == "caption"
                else "Scene + identity"
                if img_result.get('likely_speakers')
                else "Scene match"
            )
        })

    return owned_image_results, image_paths, "\n".join(visual_parts), visual_sources


NOT_CHECKED_LABEL = "Not checked"


def _label_unchecked(visual_sources: list[dict]) -> None:
    for source in visual_sources:
        if not source.get("frame_check"):
            source["evidence_label"] = NOT_CHECKED_LABEL


_NON_PERSON_SPEAKERS = frozenset({"", "unknown", "visual", "ambient", "silent", "none"})


def _people_note(result: dict) -> str:
    """Who a face match puts on screen, and whose voice is heard: the transcript's speaker is
    often off-screen, so it must not read as the person in the image."""
    notes = []
    if float(result.get("face_score") or 0.0) >= 0.5 and result.get("likely_speakers"):
        notes.append(f"On screen (face match): {', '.join(result['likely_speakers'])}")
    voice = str((result.get("metadata") or {}).get("speaker") or "")
    if voice.lower() not in _NON_PERSON_SPEAKERS:
        notes.append(f"Voice at this moment (may be off-screen): {voice}")
    return "".join(f", {note}" for note in notes)


def _image_result_key(result: dict) -> str:
    url = result.get('screenshot_url') or result.get('screenshot_path', '')
    try:
        from services.media_storage import get_media_storage
        return get_media_storage().parse_screenshot_key(url) or url.split("?", 1)[0]
    except Exception:
        return url.split("?", 1)[0]


async def _face_tag_image_results(
    video_hash: str,
    speaker_names: list[str],
    limit: int,
) -> list[dict]:
    """Use manually tagged faces as visual candidates for named-person queries."""
    if not speaker_names:
        return []

    try:
        from services.supabase_service import supabase as get_supabase
        user_id = _chat_user_id.get()
        if not user_id:
            return []
        face_client = get_supabase()
        rows = []
        for speaker_name in speaker_names:
            response = (
                face_client.table("face_tags")
                .select("speaker_name, screenshot_url, embedding")
                .eq("user_id", user_id)
                .eq("video_hash", video_hash)
                .eq("speaker_name", speaker_name)
                .limit(max(limit * 2, limit))
                .execute()
            )
            for row in response.data or []:
                rows.append(row)

        from config import settings
        references = {
            name: _load_speaker_reference_embedding(video_hash, name)
            for name in speaker_names
        }
        results = []
        seen_paths = set()
        for row in rows:
            screenshot_url = row.get("screenshot_url")
            if not screenshot_url:
                continue
            # A tag far from the person's reference is a mis-tag; don't let it
            # surface as identity evidence.
            reference = references.get(row.get("speaker_name"))
            tag_embedding = _parse_vector(row.get("embedding"))
            face_score = 1.0
            if reference and tag_embedding:
                face_score = max(0.0, _cosine_similarity(reference, tag_embedding))
                if face_score < settings.FACE_PRESENCE_SIMILARITY_THRESHOLD:
                    continue
            try:
                from services.gcs_service import gcs_service
                dedupe_key = gcs_service.extract_gcs_path_from_signed_url(screenshot_url) or screenshot_url.split("?", 1)[0]
            except Exception:
                dedupe_key = screenshot_url.split("?", 1)[0]
            if dedupe_key in seen_paths:
                continue
            seen_paths.add(dedupe_key)

            start = _timestamp_from_screenshot_url(screenshot_url)
            owned_url = _owner_scoped_screenshot_url(screenshot_url, video_hash)
            if not owned_url:
                continue
            results.append({
                "screenshot_url": owned_url,
                "metadata": {
                    "video_hash": video_hash,
                    "segment_id": f"face_tag_{len(results)}",
                    "start": start,
                    "end": start + 1.0,
                    "speaker": row.get("speaker_name") or speaker_names[0],
                },
                # A manual face tag is strong identity evidence, but it is
                # not evidence that the frame matches the requested action or
                # object. Keep it below CLIP scene matches so named-person
                # action queries do not get flooded by face-only examples.
                "similarity": 0.25,
                "face_score": face_score,
                "overlap_score": 0,
                "likely_speakers": [row.get("speaker_name") or speaker_names[0]],
                "source": "face_tag",
            })
            if len(results) >= limit:
                break

        if results:
            print(
                f"Face-tag visual candidates: {len(results)} screenshots for "
                f"{', '.join(speaker_names)}"
            )
        return results
    except Exception as e:
        print(f"Face-tag visual candidate lookup failed (non-critical): {e}")
        return []


# match_faces_by_embedding (009) ends in LIMIT GREATEST(match_limit, 0): NULL would mean
# LIMIT 0, so "no limit" is the largest INTEGER. PostgREST returns at most 1,000 rows per
# response, so the rows are read in pages. Each page re-runs the function, so the order is
# total enough to be the same on every page: two faces of one image with equal similarity
# can still swap, which changes nothing (same image, same score). Faces written between
# pages (a backfill) can repeat or skip one row; repeats only duplicate a time span.
_FACE_MATCH_NO_LIMIT = 2_147_483_647
_FACE_MATCH_PAGE_ROWS = 1000
_FACE_MATCH_MAX_PAGES = 10


def _all_face_matches(client, user_id: str, video_hash: str, embedding, threshold: float) -> list[dict]:
    """Every face of the owner's video at or above `threshold`, up to 10 pages.

    Pages until an empty page, not a short one, so a server cap below the page size
    can't end the loop early. Hitting the page bound is logged, never silent."""
    rows: list[dict] = []
    for _ in range(_FACE_MATCH_MAX_PAGES):
        page = client.rpc(
            "match_faces_by_embedding",
            {
                "p_user_id": user_id,
                "target_video_hash": video_hash,
                "query_embedding": embedding,
                "similarity_threshold": threshold,
                "match_limit": _FACE_MATCH_NO_LIMIT,
            },
        ).order("similarity", desc=True).order("image_embedding_id").range(
            len(rows), len(rows) + _FACE_MATCH_PAGE_ROWS - 1
        ).execute().data or []
        if not page:
            return rows
        rows.extend(page)
    print(
        f"  WARNING: face matching stopped at {_FACE_MATCH_MAX_PAGES} pages ({len(rows)} faces); "
        "the weakest matches beyond them are not used"
    )
    return rows


async def _load_face_presence(
    video_hash: str,
    speaker_face_embeddings: dict[str, list[float]],
) -> tuple[dict[str, dict[str, float]], dict[str, list[tuple[float, float]]]]:
    """
    Load pre-indexed face-presence matches for named speakers.

    Returns:
      - face_presence_by_image: image_embedding_id -> speaker_name -> similarity
      - presence_timelines: speaker_name -> [(start, end), ...]
    """
    face_presence_by_image: dict[str, dict[str, float]] = {}
    presence_timelines: dict[str, list[tuple[float, float]]] = {
        speaker: [] for speaker in speaker_face_embeddings
    }
    if not speaker_face_embeddings:
        return face_presence_by_image, presence_timelines

    try:
        from config import settings
        from services.supabase_service import supabase as get_supabase

        face_client = get_supabase()
        user_id = _chat_user_id.get()
        if not user_id:
            return face_presence_by_image, presence_timelines
        for speaker, embedding in speaker_face_embeddings.items():
            matches = await _run_in_executor(
                _all_face_matches, face_client, user_id, video_hash, embedding,
                settings.FACE_PRESENCE_SIMILARITY_THRESHOLD,
            )
            for row in matches:
                image_id = str(row.get("image_embedding_id") or "")
                if not image_id:
                    continue
                similarity = float(row.get("similarity") or 0.0)
                face_presence_by_image.setdefault(image_id, {})[speaker] = max(
                    similarity,
                    face_presence_by_image.get(image_id, {}).get(speaker, 0.0),
                )
                presence_timelines.setdefault(speaker, []).append((
                    float(row.get("start_time") or 0.0),
                    float(row.get("end_time") or 0.0),
                ))
    except Exception as e:
        print(f"  Face presence lookup failed (non-critical): {e}")
        return {}, {speaker: [] for speaker in speaker_face_embeddings}

    for speaker, timeline in presence_timelines.items():
        if timeline:
            print(f"  Face presence for '{speaker}': {len(timeline)} matched screenshots")

    return face_presence_by_image, presence_timelines


# BAAI/bge-small-en-v1.5 caption cosines sit in ~0.50-0.78 while CLIP ViT-B-32
# image-text cosines sit in ~0.18-0.35.
_CAPTION_CAL_LOW = 0.50
_CAPTION_CAL_HIGH = 0.78
_CLIP_CAL_LOW = 0.18
_CLIP_CAL_HIGH = 0.36
_FACE_PRESENCE_PROXIMITY_SECONDS = 15.0
_PERSON_SCENE_PAD_SECONDS = 15.0
_PERSON_SCOPED_SCENE_WEIGHT = 0.95
_MIN_FRAME_SPACING_SECONDS = 4.0
# Maximal marginal relevance: how much a frame's similarity to the frames already picked
# counts against its relevance. Frames closer in time than about this many seconds, or
# whose CLIP image vectors are this close, count as the same moment.
_MMR_LAMBDA = 1.0
_MMR_CANDIDATES = 40
_MMR_TEMPORAL_SECONDS = 20.0
_MMR_VISUAL_FLOOR = 0.6
_FACE_DETECTION_LIMIT = 12
_RANGE_RANK_CANDIDATES = 40
_RANGE_RANK_MAX_FRAMES = 200
_FOLLOWUP_SCENE_FRAMES = 1
_FOLLOWUP_SCENE_PADDING_SECONDS = 15.0
def _clip_pool_size(eligible_frames: Optional[int], n_images: int) -> int:
    """CLIP candidates per query variant: about 4% of the video's frames, within 32-120."""
    return max(n_images * 4, min(120, max(32, (eligible_frames or 0) // 25)))


def _merge_spans(spans) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _person_scene_spans(timelines: dict[str, list[tuple[float, float]]]) -> list[tuple[float, float]]:
    pad = _PERSON_SCENE_PAD_SECONDS
    return _merge_spans(
        (start - pad, end + pad) for spans in timelines.values() for start, end in spans
    )


def _within_spans(start: float, end: float, spans: list[tuple[float, float]]) -> bool:
    return any(start <= span_end and end >= span_start for span_start, span_end in spans)


async def _person_scene_frames(
    video_hash: str, user_id: str, speaker_names: list[str]
) -> tuple[Optional[tuple], list[str]]:
    face_embeddings = _load_speaker_face_embeddings(video_hash, speaker_names)
    if not face_embeddings:
        return None, []
    presence = await _load_face_presence(video_hash, face_embeddings)
    face_matched_ids = sorted(presence[0])
    spans = _person_scene_spans(presence[1])
    if not spans:
        return (face_embeddings, presence), face_matched_ids
    try:
        frames = await _run_in_executor(image_embedding_service.frame_times, video_hash, user_id)
    except Exception as e:
        print(f"  Person scene frame lookup failed (using face-matched frames): {e}")
        return (face_embeddings, presence), face_matched_ids
    return (face_embeddings, presence), sorted(
        str(frame["id"])
        for frame in frames
        if _within_spans(float(frame.get("start_time") or 0.0), float(frame.get("end_time") or 0.0), spans)
    )


def _frame_start(result: dict) -> float:
    return float((result.get("metadata") or {}).get("start") or 0.0)


def _frame_similarity(a: dict, b: dict, vectors: dict) -> float:
    temporal = math.exp(-abs(_frame_start(a) - _frame_start(b)) / _MMR_TEMPORAL_SECONDS)
    va = vectors.get(str((a.get("metadata") or {}).get("image_embedding_id")))
    vb = vectors.get(str((b.get("metadata") or {}).get("image_embedding_id")))
    if va is None or vb is None:
        return temporal
    # Frames of one video share a CLIP cosine of about 0.5-0.6 even when unrelated.
    visual = max(0.0, (float(va @ vb) - _MMR_VISUAL_FLOOR) / (1.0 - _MMR_VISUAL_FLOOR))
    return max(temporal, visual)


def _scene_ranges_around(frames: list[dict]) -> list[tuple[float, float]]:
    """The scenes of the best frames (in score order), padded and merged: what a "there"
    follow-up on the next turn refers to."""
    windows = []
    for frame in frames[:_FOLLOWUP_SCENE_FRAMES]:
        start = _frame_start(frame)
        end = max(start, float((frame.get("metadata") or {}).get("end") or start))
        windows.append((
            round(max(0.0, start - _FOLLOWUP_SCENE_PADDING_SECONDS), 2),
            round(end + _FOLLOWUP_SCENE_PADDING_SECONDS, 2),
        ))
    return [r for r in _merge_spans(windows) if r[1] - r[0] <= MAX_VISUAL_RANGE_SECONDS]


def _relevance_relative_to_best(scores: list[float]) -> list[float]:
    high = max(scores, default=0.0)
    return [max(0.0, score) / high if high > 0 else 1.0 for score in scores]


def _mmr_order(
    candidates: list[dict], score_key: Callable[[dict], float], vectors: dict, picked: tuple = ()
) -> list[dict]:
    """Candidates in maximal-marginal-relevance order; ties keep score order. `picked` are
    frames already chosen, whose similarity counts against the candidates from the start."""
    ranked = sorted(candidates, key=score_key, reverse=True)
    head, tail = ranked[:_MMR_CANDIDATES], ranked[_MMR_CANDIDATES:]
    if len(head) <= 1 and not picked:
        return ranked
    scores = [score_key(item) for item in head]
    relevance = _relevance_relative_to_best(scores)
    order: list[int] = []
    penalty = [max((_frame_similarity(item, p, vectors) for p in picked), default=0.0) for item in head]
    remaining = list(range(len(head)))
    while remaining:
        best = max(remaining, key=lambda i: _MMR_LAMBDA * relevance[i] - (1 - _MMR_LAMBDA) * penalty[i])
        remaining.remove(best)
        order.append(best)
        for i in remaining:
            penalty[i] = max(penalty[i], _frame_similarity(head[i], head[best], vectors))
    return [head[i] for i in order] + tail


async def _clip_vectors(
    video_hash: str, user_id: str, candidates: list[dict], score_key: Callable[[dict], float]
) -> dict:
    """Unit CLIP vectors of the top MMR candidates; empty when the lookup fails."""
    import numpy as np

    if _MMR_LAMBDA >= 1.0:
        return {}
    top = sorted(candidates, key=score_key, reverse=True)[:_MMR_CANDIDATES]
    ids = [str(i) for i in ((r.get("metadata") or {}).get("image_embedding_id") for r in top) if i]
    if len(ids) < 2:
        return {}
    try:
        raw = await _run_in_executor(image_embedding_service.clip_embeddings_by_ids, video_hash, user_id, ids)
    except Exception as e:
        print(f"CLIP vector lookup failed, selecting by time only: {type(e).__name__}")
        return {}
    vectors = {}
    for image_id, values in raw.items():
        vector = np.asarray(values, dtype=np.float32)
        norm = float(np.linalg.norm(vector))
        if norm > 0:
            vectors[image_id] = vector / norm
    return vectors


def _calibrated_caption_score(caption_sim: float) -> float:
    if caption_sim <= 0:
        return 0.0
    if caption_sim <= _CAPTION_CAL_LOW:
        return _CLIP_CAL_LOW * (caption_sim / _CAPTION_CAL_LOW)
    fraction = min(1.0, (caption_sim - _CAPTION_CAL_LOW) / (_CAPTION_CAL_HIGH - _CAPTION_CAL_LOW))
    return _CLIP_CAL_LOW + fraction * (_CLIP_CAL_HIGH - _CLIP_CAL_LOW)


def _scene_score(result: dict) -> float:
    if result.get("source") == "caption":
        caption_sim = result.get("caption_similarity")
        if caption_sim is None:
            caption_sim = result.get("similarity") or 0.0
        return _calibrated_caption_score(float(caption_sim or 0.0))

    clip_sim = float(result.get("similarity") or 0.0)
    if clip_sim == 0.0 and "distance" in result:
        clip_sim = float(max(0.0, 1.0 - result["distance"]))
    caption_sim = float(result.get("caption_similarity") or 0.0)
    if caption_sim > 0.0:
        scaled_caption = _calibrated_caption_score(caption_sim)
        return max(clip_sim, scaled_caption) + 0.02 * min(clip_sim, scaled_caption)
    return clip_sim


def _normalized_scene_score(result: dict) -> float:
    scene = _scene_score(result)
    scaled = max(0.0, min(1.0, (scene - _CLIP_CAL_LOW) / (_CLIP_CAL_HIGH - _CLIP_CAL_LOW)))
    return scaled + 0.01 * scene


def _identity_score(result: dict, face_tags_available: bool, has_face_presence: bool) -> float:
    if face_tags_available:
        face_score = float(result.get("face_score", 0.0) or 0.0)
        proximity = float(result.get("presence_proximity", 0.0) or 0.0)
        if face_score >= 0.5:
            return 0.85 + 0.15 * min(1.0, (face_score - 0.5) / 0.35)
        partial_face = 0.5 * (face_score / 0.5) if face_score > 0 else 0.0
        scene_proximity = 0.70 * proximity if (has_face_presence and proximity > 0) else 0.0
        if partial_face > 0 or scene_proximity > 0:
            return max(partial_face, scene_proximity)
        if not has_face_presence and result.get("overlap_score", 0) > 0:
            return 0.50 * min(result.get("overlap_score", 0), 3) / 3
        return 0.0
    return min(result.get("overlap_score", 0), 3) / 3


def _merge_clip_candidates(
    variant_results: list[dict],
    query_variant: str,
    seen_image_paths: set[str],
    image_results: list[dict],
    diag: VisualDiagnostics,
    strategy: str,
) -> int:
    added = 0
    for result in variant_results:
        key = _image_result_key(result)
        if key in seen_image_paths:
            continue
        seen_image_paths.add(key)
        result["visual_query_variant"] = query_variant
        image_results.append(result)
        added += 1
    diag.strategy(strategy, len(variant_results), added)
    diag.exclude("duplicate", len(variant_results) - added)
    return added


def _merge_caption_candidates(
    caption_results: list[dict],
    seen_image_paths: set[str],
    image_results: list[dict],
    min_similarity: float,
    diag: VisualDiagnostics,
    strategy: str,
) -> int:
    caption_added = 0
    below = 0
    merged = 0
    for result in caption_results:
        sim = float(result.get("similarity") or 0.0)
        if sim < min_similarity:
            below += 1
            continue
        key = _image_result_key(result)
        if key in seen_image_paths:
            merged += 1
            for existing in image_results:
                if _image_result_key(existing) == key:
                    existing_cap = float(existing.get("caption_similarity") or 0.0)
                    if sim >= existing_cap:
                        existing["caption"] = result.get("caption")
                        existing["caption_similarity"] = sim
                    break
            continue
        seen_image_paths.add(key)
        result["caption_similarity"] = sim
        image_results.append(result)
        caption_added += 1
    diag.strategy(strategy, len(caption_results), caption_added)
    diag.exclude("caption_below_min_similarity", below)
    diag.exclude("caption_already_in_pool", merged)
    return caption_added


def _select_with_caption_cap(
    candidates: list[dict],
    limit: int,
    score_key: Callable[[dict], float],
    max_caption_share: float = 0.5,
    min_gap_seconds: float = _MIN_FRAME_SPACING_SECONDS,
    vectors: Optional[dict] = None,
) -> list[dict]:
    if limit <= 0 or not candidates:
        return []
    if len(candidates) <= limit:
        return sorted(candidates, key=score_key, reverse=True)
    ranked = _mmr_order(candidates, score_key, vectors or {})
    max_caption_only = max(1, math.ceil(limit * max_caption_share))
    selected: list[dict] = []
    selected_starts: list[float] = []
    deferred_captions: list[dict] = []
    deferred_nearby: list[dict] = []
    caption_count = 0
    for item in ranked:
        start = float((item.get("metadata") or {}).get("start") or 0.0)
        if min_gap_seconds > 0 and any(abs(start - s) < min_gap_seconds for s in selected_starts):
            deferred_nearby.append(item)
            continue
        if item.get("source") == "caption":
            if caption_count < max_caption_only:
                selected.append(item)
                selected_starts.append(start)
                caption_count += 1
            else:
                deferred_captions.append(item)
        else:
            selected.append(item)
            selected_starts.append(start)
        if len(selected) == limit:
            break

    deferred_nearby_captions: list[dict] = []
    for item in deferred_nearby:
        if len(selected) == limit:
            break
        if item.get("source") == "caption":
            if caption_count < max_caption_only:
                selected.append(item)
                caption_count += 1
            else:
                deferred_nearby_captions.append(item)
        else:
            selected.append(item)
    for item in deferred_captions:
        if len(selected) == limit:
            break
        selected.append(item)
    for item in deferred_nearby_captions:
        if len(selected) == limit:
            break
        selected.append(item)
    selected.sort(key=score_key, reverse=True)
    return selected


async def _ranked_images_in_ranges(
    video_hash: str, user_id: str, ranges: list[tuple[float, float]], n_images: int, query: str
) -> list:
    """The range frames that best match the query, diverse, signed and in time order."""
    batches = await asyncio.gather(*(
        _run_in_executor(
            image_embedding_service.get_images_in_range,
            video_hash, user_id, start, end, limit=None, sign_urls=False,
        )
        for start, end in ranges
    ))
    rows = sorted(
        (row for batch in batches for row in batch if row.get("id")),
        key=lambda row: float(row.get("start_time") or 0.0),
    )
    captions: dict[str, Optional[str]] = {}
    for row in image_embedding_service._evenly_sample(rows, _RANGE_RANK_MAX_FRAMES):
        captions.setdefault(str(row["id"]), row.get("caption"))
    if not captions:
        return []
    ranked = await _run_in_executor(
        image_embedding_service.search_images_within,
        video_hash, query, user_id, list(captions), n_results=len(captions),
    )
    for frame in ranked:
        frame["caption"] = captions.get(str(frame["metadata"].get("image_embedding_id")))
        frame["source"] = "time_range"
    # Every requested range keeps its best frame; the rest are filled by relevance and diversity.
    picked: list[dict] = []
    for start, end in ranges:
        best = next((f for f in ranked if start <= _frame_start(f) <= end and f not in picked), None)
        if best is not None and len(picked) < n_images:
            picked.append(best)
    rest = [f for f in ranked if f not in picked][:_RANGE_RANK_CANDIDATES]
    vectors = await _clip_vectors(video_hash, user_id, picked + rest, _scene_score)
    filled = _mmr_order(rest, _scene_score, vectors, picked=tuple(picked))[: n_images - len(picked)]
    return sorted(picked + filled, key=_frame_start)


async def _frames_for_ranges(
    video_hash: str, user_id: str, ranges: list[tuple[float, float]], n_images: int, query: str
) -> tuple[list, bool]:
    """Frames for a time range or active scene, and whether they were ranked by the query.

    Ranked when the query names something to look for; otherwise, or when ranking fails,
    spread evenly across the ranges."""
    if _has_visual_subject(query):
        try:
            ranked = await _ranked_images_in_ranges(video_hash, user_id, ranges, n_images, query)
        except Exception as e:
            print(f"Ranking frames in the range failed, spreading them evenly: {type(e).__name__}")
            ranked = []
        if ranked:
            return ranked, True
    return await _images_in_ranges(video_hash, user_id, ranges, n_images), False


async def _images_in_ranges(
    video_hash: str, user_id: str, ranges: list[tuple[float, float]], n_images: int
) -> list:
    """Signed, owner-scoped frames from each range, at most n_images, evenly spread and in time order."""
    per_range = max(1, math.ceil(n_images / len(ranges)))
    batches = await asyncio.gather(*(
        _run_in_executor(
            image_embedding_service.get_images_in_range,
            video_hash, user_id, start, end, limit=per_range, sign_urls=True,
        )
        for start, end in ranges
    ))
    collected, seen = [], set()
    for frame in (frame for batch in batches for frame in batch):
        key = (frame.get("metadata") or {}).get("image_embedding_id") or frame.get("screenshot_url")
        if key not in seen:
            seen.add(key)
            collected.append(frame)
    collected.sort(key=lambda item: float((item.get("metadata") or {}).get("start") or 0.0))
    return image_embedding_service._evenly_sample(collected, n_images)


_FRAME_CHECK_NOT_FOUND_NOTE = (
    "Screenshot check: the {n} screenshots that best matched this request were each checked "
    "for it, and none shows it; any screenshots below were not checked. Tell the user it wasn't "
    "found in the frames checked; don't claim it is absent from the video. Answer the rest of the "
    "question from the transcript and the screenshots below."
)
_SELECTION_RANKS_REPORTED = 10


def _refill_after_check(
    pool: list[dict],
    kept: list[dict],
    excluded_keys: set,
    n_images: int,
    score_key: Callable[[dict], float],
    vectors: dict,
) -> list[dict]:
    if len(kept) >= n_images:
        return []
    rest = [r for r in pool if _image_result_key(r) not in excluded_keys]
    return _spaced_after(kept, _mmr_order(rest, score_key, vectors, picked=tuple(kept)), n_images)


def _spaced_after(kept: list[dict], candidates: Iterable[dict], n_images: int) -> list[dict]:
    needed = n_images - len(kept)
    if needed <= 0:
        return []
    starts = [_frame_start(r) for r in kept]
    added: list[dict] = []
    for item in candidates:
        start = _frame_start(item)
        if any(abs(start - other) < _MIN_FRAME_SPACING_SECONDS for other in starts):
            continue
        added.append(item)
        starts.append(start)
        if len(added) == needed:
            break
    return added


async def _apply_frame_check(
    video_hash: str,
    user_id: str,
    check_question: str,
    pool: list[dict],
    selected: list[dict],
    n_images: int,
    score_key: Callable[[dict], float],
    vectors: dict,
    diag: VisualDiagnostics,
) -> tuple[list[dict], bool]:
    from config import settings

    stage_started = time.monotonic()
    to_check = selected[:frame_check.TURN_CALLS]
    checked_keys = {_image_result_key(r) for r in to_check}
    to_caption = [r for r in selected[frame_check.TURN_CALLS:] + pool
                  if not r.get("caption") and _image_result_key(r) not in checked_keys]
    try:
        outcome = await frame_check.check_frames(
            video_hash, user_id, check_question, to_check, to_caption,
            settings.CHAT_FRAME_CHECK_TIMEOUT_SECONDS,
        )
    except Exception as error:
        diag.frame_check = {"status": frame_check.UNCHECKED, "reason": f"error:{type(error).__name__}"}
        return selected, False
    finally:
        diag.timed("frame_check", stage_started)
    diag.frame_check = outcome.summary()
    diag._frame_check_calls = outcome.calls
    if outcome.status in (frame_check.UNCHECKED, frame_check.FAILED):
        return selected, False

    yes, kept, dropped = [], [], 0
    for result in selected:
        if _image_result_key(result) not in checked_keys:
            kept.append(result)
            continue
        result["frame_check"] = frame_check.label(outcome.answers.get(frame_check.frame_id(result) or ""))
        if result["frame_check"] == "no":
            dropped += 1
        elif result["frame_check"] == "yes":
            yes.append(result)
        else:
            kept.append(result)
    yes.sort(key=score_key, reverse=True)
    kept_all = yes + kept
    refills = _refill_after_check(
        pool, kept_all, {_image_result_key(r) for r in selected}, n_images, score_key, vectors
    )
    diag.exclude("frame_check_no", dropped)
    return kept_all + refills, outcome.status == frame_check.NOT_FOUND


async def _retrieve_visual_context(
    video_hash: str,
    question: str,
    n_images: int,
    user_visual_terms: Optional[set[str]] = None,
    user_visual_phrases: Optional[list[str]] = None,
    phase_cb: Optional[Callable[[str, str], Awaitable[None]]] = None,
    scene_ranges: Optional[list[tuple[float, float]]] = None,
) -> dict:
    diag = VisualDiagnostics()
    result = await _retrieve_visual_context_impl(
        video_hash,
        question,
        n_images,
        user_visual_terms=user_visual_terms,
        user_visual_phrases=user_visual_phrases,
        phase_cb=phase_cb,
        scene_ranges=scene_ranges,
        diag=diag,
    )
    if diag.eligible_frames is not None or diag.error:
        diag.log()
    result["visual_diagnostics"] = diag
    return result


async def _retrieve_visual_context_impl(
    video_hash: str,
    question: str,
    n_images: int,
    user_visual_terms: Optional[set[str]] = None,
    user_visual_phrases: Optional[list[str]] = None,
    phase_cb: Optional[Callable[[str, str], Awaitable[None]]] = None,
    scene_ranges: Optional[list[tuple[float, float]]] = None,
    *,
    diag: VisualDiagnostics,
) -> dict:
    """
    Search image embeddings, apply temporal + face re-ranking, and return visual context.

    scene_ranges: the active scene's (start, end) ranges from the previous turn. Used like
                  an explicit time range when the question names none. The ranges that
                  served frames are returned as visual_ranges.
    phase_cb: optional async callback(phase_name, label) called before each sub-stage.
              The streaming endpoint passes a coroutine that emits SSE phase events;
              the sync endpoint passes None.

    Returns a dict with keys:
        images_indexed (bool) - False means images are not indexed; all other keys absent
        image_paths, visual_context, visual_sources, visual_query_used,
        image_results, face_tags_available, speaker_names
    """
    if not _hash_resources_allowed.get():
        return {"images_indexed": False}
    user_id = _chat_user_id.get()
    if not user_id:
        return {"images_indexed": False}
    diag.eligible_frames = image_embedding_service.indexed_image_count(video_hash, user_id)
    images_indexed = diag.eligible_frames > 0

    try:
        # Extract ALL speaker names from the query
        speaker_names = _extract_all_speakers_from_query(question, video_hash)
        transcription = None
        segments = []
        transcription = get_transcription_from_any_source(video_hash)
        if transcription:
            segments = transcription.get('transcription', {}).get('segments', [])

        # CLIP doesn't know specific people by name; replace names with generic "person"/"people"
        visual_query = _clean_query_for_retrieval(question)
        if speaker_names:
            import re
            replacement = "person" if len(speaker_names) == 1 else "people"
            for speaker_name in speaker_names:
                visual_query = re.sub(
                    rf'\b{re.escape(speaker_name)}\b',
                    replacement,
                    visual_query,
                    flags=re.IGNORECASE
                )
            print(f"Visual search: transformed '{question}' -> '{visual_query}'")
            visual_query_used = visual_query
        else:
            visual_query_used = question

        image_results = []
        query_variants = []
        caption_query = visual_query
        user_visual_terms = user_visual_terms or set()
        user_visual_phrases = user_visual_phrases or []
        configured_visual_query = _query_matches_user_visual_terms(visual_query, user_visual_terms)
        preloaded_presence = None
        person_scoped = False
        if images_indexed:
            print(f"Visual analysis requested, searching for {n_images} relevant images...")

            if phase_cb is not None:
                await phase_cb("analyzing_scenes", "Analyzing scenes")

            requested_range = _extract_time_range(question)
            ranges = [requested_range] if requested_range is not None else list(scene_ranges or [])
            if ranges:
                stage_started = time.monotonic()
                range_results, ranked = await _frames_for_ranges(
                    video_hash, user_id, ranges, n_images, visual_query
                )
                diag.timed("time_range", stage_started)
                diag.strategy(
                    "time_range_ranked" if ranked else "time_range", len(range_results), len(range_results)
                )
                if range_results:
                    owned_results, image_paths, visual_context, visual_sources = _format_visual_results(
                        range_results[:n_images], video_hash
                    )
                    diag.exclude("not_owned", len(range_results[:n_images]) - len(owned_results))
                    if owned_results:
                        diag.path = "time_range"
                        diag.record_pool(range_results)
                        diag.record_selection(owned_results)
                        print(f"Found {len(owned_results)} time-range images ({ranges})")
                        print(f"Visual context: {visual_context}")
                        return {
                            "images_indexed": True,
                            "image_paths": image_paths,
                            "visual_context": visual_context,
                            "visual_sources": visual_sources,
                            "visual_query_used": visual_query_used,
                            "visual_query_variants": [],
                            "image_results": owned_results,
                            "face_tags_available": False,
                            "speaker_names": speaker_names,
                            # The scene these frames came from, for the next turn (within the request cap).
                            "visual_ranges": [r for r in ranges if r[1] - r[0] <= MAX_VISUAL_RANGE_SECONDS],
                        }

            seen_image_paths = set()
            query_variants = _visual_query_variants(
                visual_query,
                user_visual_terms=user_visual_terms,
                user_visual_phrases=user_visual_phrases,
            )[:6]
            pool_size = _clip_pool_size(diag.eligible_frames, n_images)
            from config import settings
            caption_query = query_variants[0] if query_variants else visual_query
            caption_limit = max(n_images * 4, 24)

            if speaker_names:
                stage_started = time.monotonic()
                preloaded_presence, scene_ids = await _person_scene_frames(
                    video_hash, user_id, speaker_names
                )
                if scene_ids:
                    clip_hits, caption_hits = await asyncio.gather(
                        _run_in_executor(
                            image_embedding_service.search_images_within_many,
                            video_hash, query_variants, user_id, scene_ids, pool_size,
                        ),
                        _run_in_executor(
                            image_embedding_service.search_images_by_caption_within,
                            video_hash, caption_query, user_id, scene_ids, caption_limit,
                        ),
                    )
                    for query_variant, variant_results in zip(query_variants, clip_hits):
                        _merge_clip_candidates(
                            variant_results, query_variant, seen_image_paths, image_results, diag, "person_clip"
                        )
                    _merge_caption_candidates(
                        caption_hits, seen_image_paths, image_results, settings.CAPTION_MIN_SIMILARITY,
                        diag, "person_caption",
                    )
                    person_scoped = bool(image_results)
                    print(
                        f"Person-scoped scene search: {len(scene_ids)} frames in the scenes of "
                        f"{', '.join(speaker_names)}, {len(image_results)} candidates"
                    )
                diag.timed("person", stage_started)

            if not person_scoped:
                stage_started = time.monotonic()
                for query_variant in query_variants:
                    variant_results = await _run_in_executor(
                        image_embedding_service.search_images_exact,
                        video_hash,
                        query_variant,
                        user_id,
                        n_results=pool_size,
                    )
                    _merge_clip_candidates(
                        variant_results, query_variant, seen_image_paths, image_results, diag, "clip"
                    )
                diag.timed("clip", stage_started)

                if len(query_variants) > 1:
                    print(
                        f"Visual multi-query search: {len(query_variants)} variants, "
                        f"{len(image_results)} unique CLIP candidates"
                    )

                if len(image_results) > pool_size:
                    image_results.sort(key=_scene_score, reverse=True)
                    diag.exclude("clip_pool_trim", len(image_results) - pool_size)
                    image_results = image_results[:pool_size]

                # Third candidate source: vision-caption semantic search. Captions
                # capture actions CLIP can't encode.
                stage_started = time.monotonic()
                caption_results = await _run_in_executor(
                    image_embedding_service.search_images_by_caption,
                    video_hash,
                    caption_query,
                    user_id,
                    caption_limit,
                )
                caption_added = _merge_caption_candidates(
                    caption_results, seen_image_paths, image_results, settings.CAPTION_MIN_SIMILARITY,
                    diag, "caption",
                )
                diag.timed("caption", stage_started)
                if caption_results:
                    print(
                        f"Caption search: {len(caption_results)} matches, "
                        f"{caption_added} new candidates added"
                    )
        else:
            print(
                f"Images not indexed for video {video_hash}. "
                "Checking face tags before falling back to text-only analysis."
            )

        person_frames_found = bool(preloaded_presence and preloaded_presence[1][0])

        face_tag_results = []
        # Tagged frames are only a fallback when the face-presence index has no
        # frames for this person; otherwise they crowd out scene-relevant ones.
        if speaker_names and not person_frames_found:
            face_tag_results = await _face_tag_image_results(
                video_hash,
                speaker_names,
                n_images,
            )
            if face_tag_results:
                if configured_visual_query and image_results:
                    diag.strategy("face_tag", len(face_tag_results), 0)
                    print(
                        "Face-tag candidates available, but using them for identity "
                        "scoring only because the query matches configured visual search terms."
                    )
                else:
                    deduped = []
                    seen_paths = set()
                    # For identity-only questions, include manually tagged
                    # face screenshots as candidates. For action questions,
                    # keep CLIP scene matches as the candidate pool and use
                    # face tags only to score whether those scenes include the
                    # named person.
                    for source_results in (image_results, face_tag_results):
                        for result in source_results:
                            key = _image_result_key(result)
                            if key in seen_paths:
                                continue
                            seen_paths.add(key)
                            deduped.append(result)
                    diag.strategy("face_tag", len(face_tag_results), len(deduped) - len(image_results))
                    image_results = deduped

        face_tags_available = False

        if configured_visual_query and image_results:
            before_trim = len(image_results)
            image_results = _select_with_caption_cap(image_results, n_images, _scene_score)
            diag.exclude("configured_query_trim", before_trim - len(image_results))
            if before_trim != len(image_results):
                print(
                    "Configured visual query: trimmed scene candidates before "
                    f"face scoring ({before_trim} -> {len(image_results)})"
                )

        # Phase 1: Temporal Correlation Scoring
        if speaker_names and image_results:
            print(f"Applying presence correlation scoring for speakers: {speaker_names}")

            if preloaded_presence:
                speaker_face_embeddings = preloaded_presence[0]
                face_presence_by_image, presence_timelines = preloaded_presence[1]
            else:
                speaker_face_embeddings = _load_speaker_face_embeddings(video_hash, speaker_names)
                face_presence_by_image, presence_timelines = await _load_face_presence(
                    video_hash,
                    speaker_face_embeddings,
                )
            face_tags_available = bool(speaker_face_embeddings)
            has_face_presence = any(presence_timelines.values())

            if transcription:
                if has_face_presence:
                    speaker_timelines = presence_timelines
                    for name in speaker_names:
                        print(f"  Speaker '{name}': {len(speaker_timelines.get(name, []))} face-presence spans")
                else:
                    speaker_timelines = {}
                    for name in speaker_names:
                        speaker_timelines[name] = [
                            (seg['start'], seg['end'])
                            for seg in segments
                            if seg.get('speaker', '').lower() == name.lower()
                        ]
                        print(f"  Speaker '{name}': {len(speaker_timelines[name])} voice segments")

                for result in image_results:
                    img_start = float(result['metadata'].get('start', 0) or 0)
                    img_end = float(result['metadata'].get('end', 0) or 0)

                    overlap_score = 0
                    overlapping_speakers = []
                    proximity = 0.0

                    for speaker, timeline in speaker_timelines.items():
                        exact = False
                        min_gap = None
                        for seg_start, seg_end in timeline:
                            if img_start <= seg_end and img_end >= seg_start:
                                overlap_score += 1
                                exact = True
                                proximity = 1.0
                                if speaker not in overlapping_speakers:
                                    overlapping_speakers.append(speaker)
                            elif has_face_presence:
                                gap = seg_start - img_end if img_end < seg_start else img_start - seg_end
                                if min_gap is None or gap < min_gap:
                                    min_gap = gap
                        if (
                            not exact
                            and has_face_presence
                            and min_gap is not None
                            and min_gap <= _FACE_PRESENCE_PROXIMITY_SECONDS
                        ):
                            prox = 1.0 - (min_gap / _FACE_PRESENCE_PROXIMITY_SECONDS) * 0.5
                            if prox > proximity:
                                proximity = prox
                            if speaker not in overlapping_speakers:
                                overlapping_speakers.append(speaker)

                    from config import settings
                    if settings.CHAT_DEBUG_LOGS and overlap_score == 0 and speaker_timelines:
                        first_speaker = list(speaker_timelines.keys())[0]
                        tl = speaker_timelines[first_speaker]
                        if tl:
                            print(f"  DEBUG overlap=0: img=[{img_start:.1f}-{img_end:.1f}], "
                                  f"first segment=[{tl[0][0]:.1f}-{tl[0][1]:.1f}], "
                                  f"last segment=[{tl[-1][0]:.1f}-{tl[-1][1]:.1f}], "
                                  f"total={len(tl)} segments")

                    result['overlap_score'] = overlap_score
                    result['likely_speakers'] = overlapping_speakers
                    result['presence_proximity'] = proximity

                # Sub-stage: face re-ranking (only if face tags exist)
                if face_tags_available:
                    if phase_cb is not None:
                        await phase_cb("matching_faces", "Matching faces")

                    print("Computing face scores for visual results...")
                    try:
                        for result in image_results:
                            # Manually tagged face rows are already positive
                            # identity evidence; re-running face detection on
                            # them is slow and can fail on marginal frames.
                            if result.get("source") == "face_tag":
                                result.setdefault('face_score', 1.0)
                                if not result.get('likely_speakers'):
                                    result['likely_speakers'] = speaker_names
                                continue

                            image_id = str(result.get('metadata', {}).get('image_embedding_id') or "")
                            speaker_scores = face_presence_by_image.get(image_id, {})
                            if speaker_scores:
                                result['face_score'] = max(speaker_scores.values())
                                likely = [
                                    speaker for speaker, score in speaker_scores.items()
                                    if score >= 0.5
                                ]
                                if likely:
                                    result['likely_speakers'] = sorted(set(result.get('likely_speakers', []) + likely))
                                continue

                            result['face_score'] = 0.0

                        if not has_face_presence:
                            from services.face_service import face_service
                            print("No face-presence rows found; falling back to query-time face detection")
                            for result in sorted(image_results, key=_scene_score, reverse=True)[:_FACE_DETECTION_LIMIT]:
                                if result.get("source") == "face_tag":
                                    continue
                                screenshot_reference = result.get('screenshot_url') or result.get('screenshot_path', '')
                                screenshot_url = _owner_scoped_screenshot_url(
                                    screenshot_reference, video_hash
                                )
                                if not screenshot_url:
                                    continue

                                detected = await _run_in_executor(face_service.detect_faces, screenshot_url)
                                if not detected:
                                    continue

                                max_sim = 0.0
                                matched_speakers = []
                                for det_face in detected:
                                    for speaker, ref_emb in speaker_face_embeddings.items():
                                        sim = face_service.compute_face_similarity(
                                            det_face['embedding'], ref_emb
                                        )
                                        if sim >= 0.5:
                                            matched_speakers.append(speaker)
                                        max_sim = max(max_sim, sim)
                                result['face_score'] = max(0.0, max_sim)
                                if matched_speakers:
                                    result['likely_speakers'] = sorted(
                                        set(result.get('likely_speakers', []) + matched_speakers)
                                    )
                    except Exception as e:
                        print(f"  Face scoring failed (falling back to no face): {e}")
                        face_tags_available = False

                # Hybrid ranking: temporal is on-screen face presence (or proximity)
                # when the face-presence index exists, otherwise speaker voice overlap.
                if person_scoped:
                    scene_weight, identity_label = _PERSON_SCOPED_SCENE_WEIGHT, "identity in person scenes"
                elif face_tags_available and configured_visual_query:
                    scene_weight, identity_label = 0.90, "identity"
                elif face_tags_available:
                    scene_weight, identity_label = 0.70, "identity"
                else:
                    scene_weight, identity_label = 0.80, "temporal"
                for result in image_results:
                    norm_scene = _normalized_scene_score(result)
                    identity = _identity_score(result, face_tags_available, has_face_presence)
                    result['hybrid_score'] = scene_weight * norm_scene + (1 - scene_weight) * identity

                image_results.sort(key=lambda x: x.get('hybrid_score', 0), reverse=True)
                ranking_mode = f"{scene_weight:.0%} scene + {1 - scene_weight:.0%} {identity_label}"
                print(f"Scored {len(image_results)} visual results with hybrid ranking ({ranking_mode})")
                from config import settings
                if settings.CHAT_DEBUG_LOGS:
                    for i, result in enumerate(image_results[:3]):
                        face_info = f", face={result.get('face_score', 0):.3f}" if face_tags_available else ""
                        print(f"  Result {i+1}: hybrid={result.get('hybrid_score', 0):.3f}, "
                              f"clip={result.get('similarity', 0):.3f}, "
                              f"overlap={result.get('overlap_score', 0)}{face_info}, "
                              f"variant={result.get('visual_query_variant', result.get('source', 'unknown'))}, "
                              f"speakers={result.get('likely_speakers', [])}")

        image_paths = []
        visual_context = ""
        visual_sources = []
        visual_evidence = None

        if image_results:
            score_key = (
                (lambda x: x.get("hybrid_score", 0))
                if any("hybrid_score" in result for result in image_results)
                else _scene_score
            )
            diag.record_pool(image_results)
            candidate_count = len(image_results)
            stage_started = time.monotonic()
            vectors = await _clip_vectors(video_hash, user_id, image_results, score_key)
            diag.timed("vectors", stage_started)
            pool = image_results
            image_results = _select_with_caption_cap(image_results, n_images, score_key, vectors=vectors)
            diag.exclude("not_selected", candidate_count - len(image_results))
            if _asks_to_see(question):
                diag.record_selection_ranks(
                    _select_with_caption_cap(pool, _SELECTION_RANKS_REPORTED, score_key, vectors=vectors)
                )
                if phase_cb is not None:
                    await phase_cb("analyzing_visuals", "Inspecting screenshots")
                image_results, not_found = await _apply_frame_check(
                    video_hash, user_id, visual_query, pool, image_results, n_images, score_key,
                    vectors, diag,
                )
                if not_found:
                    visual_evidence = frame_check.NOT_FOUND
            diag.record_chosen(image_results)
            chosen = len(image_results)
            stage_started = time.monotonic()
            image_results, image_paths, visual_context, visual_sources = _format_visual_results(
                image_results, video_hash
            )
            diag.timed("sign", stage_started)
            diag.exclude("not_owned", chosen - len(image_results))
            diag.record_selection(image_results)
            if visual_evidence == frame_check.NOT_FOUND:
                _label_unchecked(visual_sources)
                note = _FRAME_CHECK_NOT_FOUND_NOTE.format(n=diag.frame_check["planned"])
                visual_context = f"{note}\n{visual_context}" if visual_context else note
            print(f"Found {len(image_results)} relevant images")
            print(f"Visual context: {visual_context}")
        else:
            print("No relevant images found for the query")
            if not images_indexed:
                return {"images_indexed": False}

        return {
            "images_indexed": images_indexed or bool(image_results),
            "image_paths": image_paths,
            "visual_context": visual_context,
            "visual_sources": visual_sources,
            "visual_query_used": visual_query_used,
            "visual_query_variants": query_variants,
            "image_results": image_results,
            "face_tags_available": face_tags_available,
            "speaker_names": speaker_names,
            "followup_ranges": _scene_ranges_around(image_results),
            "visual_evidence": visual_evidence,
            "frames_checked": (diag.frame_check or {}).get("planned", 0),
        }

    except Exception as e:
        print(f"Warning: Failed to search images: {str(e)}")
        diag.error = type(e).__name__
        return {
            "images_indexed": True,
            "image_paths": [],
            "visual_context": "",
            "visual_sources": [],
            "visual_query_used": question,
            "visual_query_variants": [],
            "image_results": [],
            "face_tags_available": False,
            "speaker_names": [],
        }
