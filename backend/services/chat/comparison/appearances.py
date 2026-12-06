"""Loads and merges the frames where a person appears."""
from typing import Any, Optional
from services.chat.context import _chat_user_id, _run_in_executor, get_transcription_from_any_source
from services.chat.visual_refs import _cosine_similarity, _load_speaker_reference_embedding, _owner_scoped_screenshot_url, _parse_vector, _timestamp_from_screenshot_url


def _video_duration_seconds(video_hash: str, appearances: list[dict]) -> float:
    transcription = get_transcription_from_any_source(video_hash)
    segments = (transcription or {}).get("transcription", {}).get("segments", [])
    duration = 0.0
    for segment in segments:
        try:
            duration = max(duration, float(segment.get("end") or segment.get("start") or 0))
        except Exception:
            continue
    for appearance in appearances:
        duration = max(duration, float(appearance.get("end_time") or appearance.get("start_time") or 0))
    return max(duration, 1.0)


def _chunks(values: list[Any], size: int) -> list[list[Any]]:
    return [values[i:i + size] for i in range(0, len(values), size)]


# Each face row carries a large embedding, and Supabase/Cloudflare can reject or
# terminate larger PostgREST responses, so face rows load 8 ids per request. Image
# rows (one CLIP vector each) load 100 per request, like `search_images_within_many`.
_FACE_ROW_BATCH = 8
_IMAGE_ROW_BATCH = 100
# Face rows (face vector and bbox) load for at most this many images: the strongest
# _FACE_ROWS_TOP_BY_SIMILARITY, which covers every top-N cut in state_pairs.py, then
# picks spread over the person's time range. Every other image still becomes an
# appearance, with its scene vector and the face similarity from the match. ADR 0008.
_FACE_ROWS_MAX_IMAGES = 400
_FACE_ROWS_TOP_BY_SIMILARITY = 200
_FACE_ROWS_TIME_BUCKETS = 40
FAINT_FRAME_CAP = 15


def _best_match_per_image(matches: list[dict]) -> dict[str, dict]:
    """One row per image: its strongest face match."""
    best: dict[str, dict] = {}
    for row in matches:
        image_id = str(row.get("image_embedding_id") or "")
        if not image_id:
            continue
        similarity = float(row.get("similarity") or 0.0)
        current = best.get(image_id)
        if current is None or similarity > current["similarity"]:
            start = float(row.get("start_time") or 0.0)
            best[image_id] = {
                "similarity": similarity,
                "start_time": start,
                "end_time": float(row.get("end_time") or start),
            }
    return best


def _strongest_first(best: dict[str, dict]) -> list[str]:
    return sorted(best, key=lambda image_id: (-best[image_id]["similarity"], image_id))


def _confident_and_top_faint(best: dict[str, dict], confident_threshold: float) -> list[str]:
    """All confident images plus the strongest FAINT_FRAME_CAP faint ones, strongest first."""
    ordered = _strongest_first(best)
    confident = [i for i in ordered if best[i]["similarity"] >= confident_threshold]
    faint = [i for i in ordered if best[i]["similarity"] < confident_threshold]
    return confident + faint[:FAINT_FRAME_CAP]


def _face_row_ids(best: dict[str, dict], image_ids: list[str]) -> list[str]:
    """The images whose face rows load: the strongest, then the strongest of each time bucket
    in turn, so late scenes, whose faces match more weakly, keep their face vectors and bboxes.
    Deterministic, because the swap endpoint reloads the appearances and must find the same frames."""
    if len(image_ids) <= _FACE_ROWS_MAX_IMAGES:
        return list(image_ids)
    ordered = sorted(image_ids, key=lambda i: (-best[i]["similarity"], i))
    chosen = ordered[:_FACE_ROWS_TOP_BY_SIMILARITY]
    taken = set(chosen)
    starts = [best[i]["start_time"] for i in ordered]
    first, span = min(starts), max(max(starts) - min(starts), 1e-6)
    buckets: list[list[str]] = [[] for _ in range(_FACE_ROWS_TIME_BUCKETS)]
    for image_id in ordered:
        if image_id in taken:
            continue
        index = int((best[image_id]["start_time"] - first) / span * _FACE_ROWS_TIME_BUCKETS)
        buckets[min(index, _FACE_ROWS_TIME_BUCKETS - 1)].append(image_id)
    while len(chosen) < _FACE_ROWS_MAX_IMAGES and any(buckets):
        for bucket in buckets:
            if bucket and len(chosen) < _FACE_ROWS_MAX_IMAGES:
                chosen.append(bucket.pop(0))
    print(
        f"[Chat] Face comparison loads face rows for {len(chosen)} of {len(image_ids)} images "
        f"(top {_FACE_ROWS_TOP_BY_SIMILARITY} plus picks across the time range)"
    )
    return chosen


async def _load_rows(client, table: str, columns: str, id_column: str, user_id: str,
                     video_hash: str, ids: list[str], batch_size: int) -> list[dict]:
    rows: list[dict] = []
    for batch in _chunks(ids, batch_size):
        try:
            response = await _run_in_executor(
                lambda batch=batch: client.table(table)
                .select(columns)
                .eq("user_id", user_id)
                .eq("video_hash", video_hash)
                .in_(id_column, batch)
                .execute()
            )
            rows.extend(response.data or [])
        except Exception as e:
            print(f"[Chat] Face comparison {table} batch skipped ({len(batch)} ids): {e}")
    return rows


async def _load_comparison_presence_rows(
    client,
    user_id: str,
    video_hash: str,
    image_ids: list[str],
    face_row_ids: list[str],
) -> tuple[list[dict], list[dict]]:
    """Image rows for every image; face rows (large embeddings) only for `face_row_ids`."""
    image_rows = await _load_rows(
        client, "image_embeddings", "id,start_time,end_time,speaker,screenshot_url,embedding", "id",
        user_id, video_hash, image_ids, _IMAGE_ROW_BATCH,
    )
    face_rows = await _load_rows(
        client, "image_face_presence", "image_embedding_id,face_embedding,bbox,start_time,end_time",
        "image_embedding_id", user_id, video_hash, face_row_ids, _FACE_ROW_BATCH,
    )
    return face_rows, image_rows


async def _load_person_appearances(
    video_hash: str,
    person_name: str,
    *,
    threshold: Optional[float] = None,
) -> list[dict]:
    """Find indexed face appearances for a manually tagged person.

    `threshold` gates which faces qualify (cosine similarity). Defaults to the
    relaxed comparison threshold so faint faces (dim/profile/distant scenes)
    still surface; pass an explicit value to override.
    """
    from config import settings
    from services.image_embedding_service import image_embedding_service
    from services.supabase_service import supabase as get_supabase

    if threshold is None:
        threshold = settings.FACE_PRESENCE_COMPARISON_THRESHOLD
    user_id = _chat_user_id.get()
    if not user_id:
        return []

    reference_embedding = _load_speaker_reference_embedding(video_hash, person_name)
    if not reference_embedding:
        return []

    # Every match, not the strongest 500: a long film's later scenes match more weakly (ADR 0007).
    matches = await _run_in_executor(
        image_embedding_service.face_matches, video_hash, user_id, reference_embedding, threshold,
    )
    best_match = _best_match_per_image(matches)
    # Guardrail: keep all confident frames (>= global threshold) plus at most the
    # top N faint frames, so relaxing the gate widens the pool without flooding
    # the timeline strip with low-similarity noise. Applied before loading any rows.
    image_ids = _confident_and_top_faint(best_match, settings.FACE_PRESENCE_SIMILARITY_THRESHOLD)
    if not image_ids:
        return []

    client = get_supabase()
    try:
        face_rows, image_rows = await _load_comparison_presence_rows(
            client,
            user_id,
            video_hash,
            image_ids,
            _face_row_ids(best_match, image_ids),
        )
    except Exception as e:
        print(
            f"[Chat] Face comparison presence row lookup failed for "
            f"'{person_name}' ({len(image_ids)} ids): {e}"
        )
        return []

    images_by_id = {
        str(row.get("id")): row
        for row in image_rows
        if row.get("id")
    }

    best_faces: dict[str, dict] = {}
    for row in face_rows:
        image_id = str(row.get("image_embedding_id") or "")
        face_embedding = _parse_vector(row.get("face_embedding"))
        if not image_id or image_id not in best_match:
            continue
        similarity = (
            _cosine_similarity(reference_embedding, face_embedding)
            if face_embedding
            else best_match[image_id]["similarity"]
        )
        if similarity < threshold:
            continue
        current = best_faces.get(image_id)
        if current is None or similarity > current["similarity"]:
            best_faces[image_id] = {
                "face_embedding": face_embedding,
                "bbox": row.get("bbox"),
                "similarity": similarity,
            }

    appearances = []
    for image_id in image_ids:
        image = images_by_id.get(image_id)
        if not image:
            continue
        match = best_match[image_id]
        face = best_faces.get(image_id, {})
        scene_embedding = _parse_vector(image.get("embedding"))
        screenshot_url = image.get("screenshot_url")
        if not screenshot_url:
            continue
        owned_url = _owner_scoped_screenshot_url(screenshot_url, video_hash)
        if not owned_url:
            continue
        start = float(image.get("start_time") or match["start_time"])
        end = float(image.get("end_time") or match["end_time"] or start)
        similarity = max(face.get("similarity", 0.0), match["similarity"])
        appearances.append({
            "image_embedding_id": image_id,
            "start_time": start,
            "end_time": end,
            "speaker": image.get("speaker") or person_name,
            "screenshot_url": owned_url,
            "bbox": face.get("bbox"),
            "face_embedding": face.get("face_embedding"),
            "scene_embedding": scene_embedding,
            "similarity": similarity,
            # Faint match: surfaced only because of the relaxed comparison
            # threshold. Below the global 0.5 confidence bar -> badge in the UI.
            "low_confidence": similarity < settings.FACE_PRESENCE_SIMILARITY_THRESHOLD,
        })

    appearances.sort(key=lambda row: (-row.get("similarity", 0.0), row["image_embedding_id"]))

    if len(appearances) < 2:
        print(
            f"[Chat] Face comparison presence matches for '{person_name}' yielded "
            f"{len(appearances)} usable appearances; falling back to manual face tags"
        )
        appearances = _merge_comparison_appearances(
            appearances,
            _load_face_tag_appearances(video_hash, person_name, reference_embedding),
        )
    return appearances


async def _load_person_appearances_with_fallback(video_hash: str, person_name: str) -> list[dict]:
    """Load automatic face-presence appearances, then merge manual tags as a fallback."""
    appearances = await _load_person_appearances(video_hash, person_name)
    reference_embedding = _load_speaker_reference_embedding(video_hash, person_name)
    tagged_appearances = (
        _load_face_tag_appearances(video_hash, person_name, reference_embedding)
        if reference_embedding
        else []
    )
    return _merge_comparison_appearances(appearances, tagged_appearances)


def _comparison_appearance_key(appearance: dict) -> str:
    url = appearance.get("screenshot_url") or ""
    try:
        from services.gcs_service import gcs_service
        return gcs_service.extract_gcs_path_from_signed_url(url) or url.split("?", 1)[0]
    except Exception:
        return url.split("?", 1)[0]


def _merge_comparison_appearances(primary: list[dict], fallback: list[dict]) -> list[dict]:
    merged = []
    seen = set()
    for appearance in [*primary, *fallback]:
        key = _comparison_appearance_key(appearance)
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(appearance)
    merged.sort(key=lambda row: row.get("similarity", 0.0), reverse=True)
    return merged


def _load_face_tag_appearances(
    video_hash: str,
    person_name: str,
    reference_embedding: Optional[list[float]],
) -> list[dict]:
    """Fallback appearances from manually tagged screenshots."""
    try:
        from services.supabase_service import supabase as get_supabase
        user_id = _chat_user_id.get()
        if not user_id:
            return []

        client = get_supabase()
        result = (
            client.table("face_tags")
            .select("screenshot_url,bbox_x,bbox_y,bbox_w,bbox_h,embedding")
            .eq("user_id", user_id)
            .eq("video_hash", video_hash)
            .eq("speaker_name", person_name)
            .execute()
        )
        appearances = []
        for idx, row in enumerate(result.data or []):
            screenshot_url = row.get("screenshot_url")
            if not screenshot_url:
                continue
            owned_url = _owner_scoped_screenshot_url(screenshot_url, video_hash)
            if not owned_url:
                continue
            face_embedding = _parse_vector(row.get("embedding"))
            start = _timestamp_from_screenshot_url(screenshot_url)
            bbox = None
            if all(row.get(key) is not None for key in ("bbox_x", "bbox_y", "bbox_w", "bbox_h")):
                bbox = {
                    "x": float(row.get("bbox_x")),
                    "y": float(row.get("bbox_y")),
                    "w": float(row.get("bbox_w")),
                    "h": float(row.get("bbox_h")),
                }
            appearances.append({
                "image_embedding_id": f"face_tag_{idx}",
                "start_time": start,
                "end_time": start + 1.0,
                "speaker": person_name,
                "screenshot_url": owned_url,
                "bbox": bbox,
                "face_embedding": face_embedding,
                "scene_embedding": None,
                "similarity": (
                    _cosine_similarity(reference_embedding, face_embedding)
                    if reference_embedding and face_embedding
                    else 1.0
                ),
            })
        appearances.sort(key=lambda row: row.get("similarity", 0.0), reverse=True)
        return appearances
    except Exception as e:
        print(f"[Chat] Face-tag comparison fallback failed: {e}")
        return []
