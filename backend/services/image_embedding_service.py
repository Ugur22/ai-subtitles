"""
Image Embedding Service using Supabase pgvector
Handles persistent storage of CLIP embeddings for video screenshots
"""

import asyncio
import concurrent.futures
import math
import os
import re
import time
import httpx
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, List, Dict, Optional
from PIL import Image
from sentence_transformers import SentenceTransformer
from services.supabase_service import supabase
from services.media_storage import get_media_storage
from services.gcs_service import GCS_SCREENSHOT_WORKERS
from config import settings
from services.index_errors import IncompleteIndexError
from services import visual_encoder


_REFUSAL_PATTERN = re.compile(
    r"(?i)\b(i can'?t|i cannot|i'?m sorry|i am sorry|i won'?t|"
    r"unable to (assist|help|describe|provide)|"
    r"against (my|our|the).{0,20}(policy|guidelines)|"
    r"not able to (help|assist|describe)|as an ai)\b"
)


CAPTION_PROVIDERS = ("xai", "openai", "anthropic")
_INT4_MAX = 2_147_483_647
_SUPABASE_MAX_ROWS = 1000
FACE_MATCH_MAX_PAGES = 10
StepTimer = Callable[[str, float], None]
PathRecorder = Callable[[str, str], None]
# Migration 032's caps; a request beyond any of them uses the download path instead.
DB_RANK_MAX_QUERIES = 8
DB_RANK_MAX_CLIP_ROWS = 120
DB_RANK_MAX_CAPTION_ROWS = 200
DB_RANK_MAX_IDS = 5000


def _no_timer(step: str, started: float) -> None:
    pass


def _no_path(path: str, reason: str) -> None:
    pass


def _db_rank_failure(error: Exception) -> str:
    """Why ranking in the database failed, without the message (it can echo vectors or ids)."""
    if getattr(error, "code", None) == "PGRST202":
        return "missing_function"
    return f"error.{type(error).__name__}"


def resolve_caption_provider(params: Optional[Dict]) -> Optional[str]:
    raw = (params or {}).get("caption_provider")
    if raw is None:
        return "xai"
    if not isinstance(raw, str):
        return None
    normalized = _normalized_caption_provider(raw)
    return normalized if normalized in CAPTION_PROVIDERS else None


def new_caption_provider(name: str, api_key: Optional[str] = None):
    import llm_providers

    factory = {
        "xai": llm_providers.GrokProvider,
        "openai": llm_providers.OpenAIProvider,
        "anthropic": llm_providers.AnthropicProvider,
    }.get(_normalized_caption_provider(name))
    if not factory:
        return None
    provider = factory()
    if api_key:
        provider.api_key = api_key
    return provider


def _normalized_caption_provider(name: Optional[str]) -> str:
    normalized = (name or "").strip().lower()
    return "xai" if normalized == "grok" else normalized


@dataclass
class CaptionRun:
    """Counts survive a timeout: the worker and the backfill read them after wait_for."""
    claimed: int = 0
    attempted: int = 0
    stored: int = 0
    key_problem: Optional[str] = None


def _looks_like_refusal(text: Optional[str]) -> bool:
    """Vision-model refusals must be stored as NULL, not indexed as captions."""
    if not text or not text.strip():
        return True
    return bool(_REFUSAL_PATTERN.search(text[:120]))


def _split_caption_sentences(caption: str) -> List[str]:
    """Sentences of a caption, for per-sentence retrieval scoring. Whole-caption
    embeddings dilute the action with scene details, so search scores against
    individual sentences and takes the per-image max."""
    parts = re.split(r'(?<=[.!?])\s+', caption.strip())
    return [p.strip() for p in parts if len(p.strip()) >= 15]


def _row_timestamp(row: Dict) -> Optional[float]:
    start = row.get("start_time")
    if start is not None:
        try:
            return float(start)
        except (TypeError, ValueError):
            pass
    url = row.get("screenshot_url") or ""
    stem = os.path.basename(url.split("?", 1)[0]).rsplit(".", 1)[0]
    try:
        return float(stem)
    except ValueError:
        return None


def _chronological_rows(rows: List[Dict]) -> List[Dict]:
    indexed = [(i, _row_timestamp(row), row) for i, row in enumerate(rows)]
    indexed.sort(key=lambda item: (item[1] is None, item[1] if item[1] is not None else 0.0, item[0]))
    return [row for _, _, row in indexed]


def _bisect_order(rows: List[Dict]) -> List[Dict]:
    n = len(rows)
    if n <= 2:
        return list(rows)
    order = [0, n - 1]
    queue = deque([(0, n - 1)])
    while queue:
        lo, hi = queue.popleft()
        mid = (lo + hi) // 2
        if mid > lo:
            order.append(mid)
            queue.append((lo, mid))
            queue.append((mid, hi))
    return [rows[i] for i in order]


class ImageEmbeddingService:
    """Service for storing and searching image embeddings in Supabase"""

    def __init__(self):
        """Initialize the image embedding service"""
        self._clip_model = None

    @property
    def clip_model(self) -> SentenceTransformer:
        """
        Lazy load CLIP model for image embeddings

        Returns:
            CLIP model from sentence-transformers
        """
        if self._clip_model is None:
            print(f"[ImageEmbedding] Loading CLIP model ({settings.CLIP_MODEL})...")
            self._clip_model = SentenceTransformer(settings.CLIP_MODEL)
            print("[ImageEmbedding] CLIP model loaded successfully")
        return self._clip_model

    def _materialize_screenshot(
        self,
        reference: str,
        user_id: str,
        video_hash: str,
        allow_legacy: bool,
    ) -> str:
        return get_media_storage().materialize_screenshot(
            reference,
            user_id=user_id,
            video_hash=video_hash,
            allow_legacy=allow_legacy,
        )

    def _generate_embedding(self, image_path: str) -> Optional[List[float]]:
        """
        Generate CLIP embedding for a single image

        Args:
            image_path: Path to image file

        Returns:
            Embedding as list of floats, or None if failed
        """
        try:
            img = Image.open(image_path).convert('RGB')
            embedding = self.clip_model.encode(
                [img],
                convert_to_numpy=True
            ).tolist()[0]
            return embedding
        except Exception as e:
            print(f"[ImageEmbedding] Failed to generate embedding for {image_path}: {e}")
            return None

    def _upsert_with_retry(
        self,
        client,
        records: List[Dict],
        batch_num: int,
        total_batches: int,
        max_retries: int = 3,
        table: str = 'image_embeddings',
        on_conflict: str = 'user_id,video_hash,segment_id',
    ) -> None:
        # Supabase sits behind Cloudflare which closes idle sockets after ~60s, so a pooled
        # connection can be dead by the next batch. The retry opens a fresh connection; never
        # close the client here, it is the process-wide singleton and a closed httpx client
        # cannot be reused.
        last_err: Optional[Exception] = None
        for attempt in range(max_retries):
            try:
                client.table(table).upsert(records, on_conflict=on_conflict).execute()
                print(
                    f"[ImageEmbedding] Inserted batch {batch_num}/{total_batches} "
                    f"({len(records)} rows)"
                )
                return
            except (httpx.RemoteProtocolError, httpx.ConnectError, httpx.ReadError) as e:
                last_err = e
                backoff = 0.5 * (2 ** attempt)
                print(
                    f"[ImageEmbedding] Retry {attempt + 1}/{max_retries} for batch "
                    f"{batch_num} after {type(e).__name__}: {e}. Sleeping {backoff}s"
                )
                time.sleep(backoff)
        raise last_err if last_err else RuntimeError("batch upsert failed")

    def _insert_face_presence_with_retry(
        self,
        client,
        records: List[Dict],
        batch_num: int,
        total_batches: int,
        max_retries: int = 3,
    ) -> None:
        last_err: Optional[Exception] = None
        for attempt in range(max_retries):
            try:
                client.table('image_face_presence').insert(records).execute()
                print(
                    f"[ImageEmbedding] Inserted face batch {batch_num}/{total_batches} "
                    f"({len(records)} rows)"
                )
                return
            except (httpx.RemoteProtocolError, httpx.ConnectError, httpx.ReadError) as e:
                last_err = e
                backoff = 0.5 * (2 ** attempt)
                print(
                    f"[ImageEmbedding] Retry {attempt + 1}/{max_retries} for face batch "
                    f"{batch_num} after {type(e).__name__}: {e}. Sleeping {backoff}s"
                )
                time.sleep(backoff)
        raise last_err if last_err else RuntimeError("face batch insert failed")

    def _normalize_embedding(self, embedding: List[float]) -> List[float]:
        import numpy as np

        arr = np.array(embedding, dtype=np.float32)
        norm = np.linalg.norm(arr)
        if norm == 0:
            return arr.tolist()
        return (arr / norm).tolist()

    def _index_face_presence_from_segments(
        self,
        client,
        user_id: str,
        video_hash: str,
        indexed_segments: List[Dict],
        force_reindex: bool = False,
    ) -> int:
        """Detect faces in already-indexed screenshots and persist ArcFace vectors."""
        if not indexed_segments:
            return 0

        try:
            existing = client.table('image_face_presence').select('id').eq(
                'user_id', user_id
            ).eq('video_hash', video_hash).limit(1).execute()
            if existing.data and not force_reindex:
                print(f"[ImageEmbedding] Face presence already indexed for video {video_hash}")
                return 0
        except Exception as e:
            print(f"[ImageEmbedding] Face presence existence check skipped: {e}")

        segment_ids = [str(seg.get('segment_id', '')) for seg in indexed_segments if seg.get('segment_id') is not None]
        id_by_segment: Dict[str, str] = {}
        for i in range(0, len(segment_ids), 100):
            chunk_ids = segment_ids[i:i + 100]
            try:
                rows = client.table('image_embeddings').select(
                    'id, segment_id'
                ).eq('user_id', user_id).eq(
                    'video_hash', video_hash
                ).in_('segment_id', chunk_ids).execute()
                for row in rows.data or []:
                    id_by_segment[str(row.get('segment_id'))] = row.get('id')
            except Exception as e:
                print(f"[ImageEmbedding] Could not load image embedding ids for face indexing: {e}")

        if not id_by_segment:
            print(f"[ImageEmbedding] No image embedding ids found for face indexing ({video_hash})")
            return 0

        if force_reindex:
            try:
                client.table('image_face_presence').delete().eq(
                    'user_id', user_id
                ).eq('video_hash', video_hash).execute()
            except Exception as e:
                print(f"[ImageEmbedding] Could not clear old face presence rows: {e}")

        print(f"[ImageEmbedding] Indexing face presence for video {video_hash}...")
        face_records: List[Dict] = []
        try:
            from services.face_service import face_service
            for seg in indexed_segments:
                image_embedding_id = id_by_segment.get(str(seg.get('segment_id', '')))
                image_path = seg.get('local_path') or seg.get('screenshot_url')
                if not image_embedding_id or not image_path:
                    continue

                try:
                    detections = face_service.detect_faces(image_path)
                except Exception as e:
                    print(f"[ImageEmbedding] Face detection failed for segment {seg.get('segment_id')}: {e}")
                    continue

                for face in detections or []:
                    embedding = face.get('embedding')
                    if not embedding:
                        continue
                    face_records.append({
                        'user_id': user_id,
                        'image_embedding_id': image_embedding_id,
                        'video_hash': video_hash,
                        'start_time': seg.get('start', 0.0),
                        'end_time': seg.get('end', 0.0),
                        'face_embedding': self._normalize_embedding(embedding),
                        'bbox': face.get('bbox'),
                        'det_score': face.get('confidence'),
                    })
        except Exception as e:
            print(f"[ImageEmbedding] Face presence indexing unavailable: {e}")
            return 0

        if not face_records:
            print(f"[ImageEmbedding] No faces detected for video {video_hash}")
            return 0

        insert_batch_size = 50
        total_batches = (len(face_records) + insert_batch_size - 1) // insert_batch_size
        inserted_count = 0
        for i in range(0, len(face_records), insert_batch_size):
            batch = face_records[i:i + insert_batch_size]
            batch_num = i // insert_batch_size + 1
            try:
                self._insert_face_presence_with_retry(client, batch, batch_num, total_batches)
                inserted_count += len(batch)
            except Exception as e:
                print(
                    f"[ImageEmbedding] Face batch {batch_num}/{total_batches} permanently "
                    f"failed after retries: {e}"
                )

        print(
            f"[ImageEmbedding] Successfully indexed {inserted_count}/{len(face_records)} "
            f"face presence rows for video {video_hash}"
        )
        return inserted_count

    def index_face_presence_for_video(
        self,
        video_hash: str,
        user_id: str,
        force_reindex: bool = False,
    ) -> int:
        """Backfill face presence from persisted image_embeddings rows."""
        client = supabase()

        try:
            existing = client.table('image_face_presence').select('id').eq(
                'user_id', user_id
            ).eq('video_hash', video_hash).limit(1).execute()
            if existing.data and not force_reindex:
                return 0
        except Exception as e:
            print(f"[ImageEmbedding] Face presence backfill check failed: {e}")

        rows = client.table('image_embeddings').select(
            'id, user_id, segment_id, start_time, end_time, speaker, screenshot_url'
        ).eq('user_id', user_id).eq('video_hash', video_hash).execute()

        segments = []
        temp_files = []
        for row in rows.data or []:
            screenshot_url = row.get('screenshot_url')
            if not screenshot_url:
                continue
            try:
                local_path = self._materialize_screenshot(
                    screenshot_url, user_id, video_hash, False
                )
            except Exception as e:
                print(f"[ImageEmbedding] Rejected screenshot during face backfill: {e}")
                continue
            temp_files.append(local_path)
            segments.append({
                'local_path': local_path,
                'screenshot_url': screenshot_url,
                'segment_id': row.get('segment_id'),
                'start': row.get('start_time', 0.0),
                'end': row.get('end_time', 0.0),
                'speaker': row.get('speaker', 'SPEAKER_00'),
            })

        try:
            return self._index_face_presence_from_segments(
                client,
                user_id,
                video_hash,
                segments,
                force_reindex=force_reindex,
            )
        finally:
            for temp_path in temp_files:
                try:
                    os.unlink(temp_path)
                except Exception:
                    pass

    @staticmethod
    def _resolve_screenshot_keys(
        storage, segments: List[Dict], user_id: str, video_hash: str,
        available_keys: List[str],
    ) -> List[tuple]:
        """Pair each segment with its owned screenshot object key, skipping segments whose
        screenshot is missing. Metadata only; nothing is downloaded."""
        keys_by_timestamp = {
            key.rsplit('/', 1)[-1].rsplit('.', 1)[0]: key
            for key in available_keys
        }
        resolved = []
        for seg in segments:
            screenshot_url = seg.get('screenshot_url') or seg.get('screenshot_path')

            object_key = storage.parse_screenshot_key(screenshot_url) if screenshot_url else None
            if not object_key:
                start = seg.get('start', 0)
                ts_str = f"{start:.2f}"
                if ts_str not in keys_by_timestamp:
                    ts_str = f"{seg.get('screenshot_timestamp', start):.2f}"
                object_key = keys_by_timestamp.get(ts_str)
            if not object_key or not storage.is_owned_screenshot_key(
                object_key, user_id, video_hash, False
            ):
                continue
            resolved.append((seg, object_key))
        return resolved

    def _frame_ids_by_segment(
        self, client, user_id: str, video_hash: str, segment_ids: List[str]
    ) -> Dict[str, str]:
        ids: Dict[str, str] = {}
        for i in range(0, len(segment_ids), 100):
            rows = client.table('image_embeddings').select('id,segment_id').eq(
                'user_id', user_id
            ).eq('video_hash', video_hash).in_('segment_id', segment_ids[i:i + 100]).execute().data or []
            ids.update({str(row['segment_id']): str(row['id']) for row in rows})
        return ids

    def _frames_with_visual_embeddings(
        self, client, user_id: str, video_hash: str, image_ids: List[str], model: str
    ) -> set:
        done = set()
        for i in range(0, len(image_ids), 100):
            rows = client.table('image_visual_embeddings').select('image_embedding_id').eq(
                'user_id', user_id
            ).eq('video_hash', video_hash).eq('embedding_model', model).in_(
                'image_embedding_id', image_ids[i:i + 100]
            ).execute().data or []
            done.update(str(row['image_embedding_id']) for row in rows)
        return done

    def _index_visual_embeddings(
        self,
        client,
        user_id: str,
        video_hash: str,
        segments: List[Dict],
        check_cancelled: Optional[Callable[[], None]] = None,
        chunk_size: int = 64,
    ) -> int:
        """Write SigLIP vectors for the frames just indexed, chunk by chunk, so each stored chunk
        counts toward coverage. Frames that already have one are skipped: a reindex keeps the
        image_embeddings id, and a segment's screenshot is keyed by its timestamp, so the stored
        vector still matches its image. Failures stop this step only; a cancellation propagates."""
        model = settings.VISUAL_EMBEDDING_MODEL
        stored = 0
        try:
            try:
                ids = self._frame_ids_by_segment(
                    client, user_id, video_hash, [str(seg['segment_id']) for seg in segments]
                )
                done = self._frames_with_visual_embeddings(
                    client, user_id, video_hash, list(ids.values()), model
                )
            except Exception as e:
                print(f"[ImageEmbedding] SigLIP indexing skipped (non-critical): {type(e).__name__}")
                return 0
            pending = [
                (ids[str(seg['segment_id'])], seg['local_path']) for seg in segments
                if str(seg['segment_id']) in ids and ids[str(seg['segment_id'])] not in done
            ]
            for start in range(0, len(pending), chunk_size):
                if check_cancelled is not None:
                    check_cancelled()
                chunk = pending[start:start + chunk_size]
                try:
                    vectors = visual_encoder.encode_images([path for _id, path in chunk])
                    stored += self.store_visual_embeddings(
                        user_id, video_hash,
                        {image_id: vector.tolist() for (image_id, _path), vector in zip(chunk, vectors)},
                        model,
                    )
                except Exception as e:
                    print(
                        f"[ImageEmbedding] SigLIP indexing stopped at {stored}/{len(pending)} "
                        f"frames (non-critical): {type(e).__name__}"
                    )
                    break
            print(
                f"[ImageEmbedding] SigLIP vectors stored for {stored}/{len(pending)} frames "
                f"({len(done)} already had one)"
            )
            return stored
        finally:
            visual_encoder.release_image_model()

    def index_video_images(
        self,
        video_hash: str,
        segments: List[Dict],
        user_id: str,
        force_reindex: bool = False,
        collect_segments: Optional[List[Dict]] = None,
        face_force: Optional[bool] = None,
        check_cancelled: Optional[Callable[[], None]] = None,
    ) -> int:
        """
        Index video screenshot images into Supabase using CLIP embeddings

        Args:
            video_hash: Unique hash of the video
            segments: List of transcription segments with screenshot_url field
            force_reindex: If True, delete existing embeddings and re-index
            user_id: Owner ID for tenant isolation

        Returns:
            Number of images indexed
        """
        if not segments:
            print("[ImageEmbedding] No segments to index")
            return 0
        if not user_id:
            raise ValueError("user_id is required for owner-scoped image indexing")

        client = supabase()
        storage = get_media_storage()
        available_keys = storage.list_screenshot_keys(
            user_id, video_hash, allow_legacy=False
        )
        resolved = self._resolve_screenshot_keys(
            storage, segments, user_id, video_hash, available_keys
        )

        # Check if already indexed (unless force_reindex). A partial index left by a failed run
        # must not count as done, so compare against the screenshots that actually exist.
        if not force_reindex:
            existing = client.table('image_embeddings').select('id', count='exact').eq(
                'user_id', user_id
            ).eq('video_hash', video_hash).limit(1).execute()
            count = existing.count or len(existing.data or [])

            if count and count >= len(resolved):
                print(f"[ImageEmbedding] Video {video_hash} already has {count} indexed images")
                print(
                    "[ImageEmbedding] Face presence catch-up skipped in image indexing path; "
                    "use /api/jobs/backfill-face-presence for background backfill."
                )
                return count
            if count:
                print(
                    f"[ImageEmbedding] Video {video_hash} has {count}/{len(resolved)} "
                    "indexed images, completing the index"
                )

        def fetch(item) -> Optional[Dict]:
            seg, object_key = item
            try:
                local_path = storage.materialize_screenshot(
                    object_key, user_id, video_hash, False
                )
                screenshot_url = storage.generate_download_url(object_key)
            except (OSError, ValueError) as e:
                print(f"[ImageEmbedding] Rejected screenshot {object_key}: {e}")
                return None
            return {
                'local_path': local_path,
                'screenshot_url': screenshot_url,
                'segment_id': seg.get('id', ''),
                'start': seg.get('start', 0.0),
                'end': seg.get('end', 0.0),
                'speaker': seg.get('speaker', 'SPEAKER_00')
            }

        fetch_start = time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=GCS_SCREENSHOT_WORKERS) as executor:
            segments_to_index = [s for s in executor.map(fetch, resolved) if s]
        print(
            f"[ImageEmbedding] Fetched {len(segments_to_index)}/{len(resolved)} screenshots "
            f"in {time.monotonic() - fetch_start:.1f}s"
        )

        if not segments_to_index:
            print("[ImageEmbedding] No valid screenshots found to index")
            return 0

        total = len(segments_to_index)
        # Phase A: encode all images into an in-memory records list (no DB traffic).
        # Doing this up front keeps the Supabase TCP connection idle-free during Phase B,
        # avoiding the Cloudflare edge timeout that was killing the old interleaved loop.
        print(f"[ImageEmbedding] Encoding {total} images with CLIP for video {video_hash}...")
        encode_batch_size = 32
        records: List[Dict] = []

        for start_i in range(0, total, encode_batch_size):
            chunk = segments_to_index[start_i:start_i + encode_batch_size]
            images: List[Image.Image] = []
            kept: List[Dict] = []
            for seg in chunk:
                try:
                    images.append(Image.open(seg['local_path']).convert('RGB'))
                    kept.append(seg)
                except Exception as e:
                    print(f"[ImageEmbedding] Failed to load {seg['local_path']}: {e}")

            if images:
                try:
                    embeddings = self.clip_model.encode(
                        images,
                        convert_to_numpy=True,
                        batch_size=encode_batch_size,
                    ).tolist()
                except Exception as e:
                    print(
                        f"[ImageEmbedding] CLIP encode failed for chunk at offset "
                        f"{start_i}: {e}"
                    )
                    embeddings = []

                for seg, emb in zip(kept, embeddings):
                    record = {
                        'user_id': user_id,
                        'video_hash': video_hash,
                        'segment_id': str(seg['segment_id']),
                        'start_time': seg['start'],
                        'end_time': seg['end'],
                        'speaker': seg['speaker'],
                        'screenshot_url': seg['screenshot_url'],
                        'embedding': emb,
                    }
                    records.append(record)

            # Free PIL handles immediately. Keep temp files until Phase C so
            # face indexing can reuse the same downloaded screenshots.
            for img in images:
                try:
                    img.close()
                except Exception:
                    pass

            done = min(start_i + encode_batch_size, total)
            print(f"[ImageEmbedding] Encoded {done}/{total} images")

        if not records:
            print("[ImageEmbedding] No embeddings generated")
            for seg in segments_to_index:
                try:
                    os.unlink(seg['local_path'])
                except Exception:
                    pass
            return 0

        # Phase B: bulk insert back-to-back. Connection stays warm, and each batch is
        # wrapped in _upsert_with_retry to recover from occasional transport errors.
        insert_batch_size = 50
        total_batches = (len(records) + insert_batch_size - 1) // insert_batch_size
        print(
            f"[ImageEmbedding] Inserting {len(records)} embeddings in {total_batches} "
            f"batches of {insert_batch_size}..."
        )

        indexed_count = 0
        for i in range(0, len(records), insert_batch_size):
            batch = records[i:i + insert_batch_size]
            batch_num = i // insert_batch_size + 1
            try:
                self._upsert_with_retry(
                    client, batch, batch_num, total_batches,
                    table='image_embeddings', on_conflict='user_id,video_hash,segment_id',
                )
                indexed_count += len(batch)
            except Exception as e:
                # Upsert is idempotent, so a permanently-failed batch doesn't poison later
                # batches — keep going and report what we got.
                print(
                    f"[ImageEmbedding] Batch {batch_num}/{total_batches} permanently "
                    f"failed after retries: {e}"
                )

        print(
            f"[ImageEmbedding] Successfully indexed {indexed_count}/{len(records)} "
            f"images for video {video_hash}"
        )
        try:
            if settings.VISUAL_EMBEDDING_INDEXING:
                self._index_visual_embeddings(
                    client, user_id, video_hash, segments_to_index, check_cancelled
                )
            try:
                self._index_face_presence_from_segments(
                    client,
                    user_id,
                    video_hash,
                    segments_to_index,
                    force_reindex=face_force if face_force is not None else force_reindex,
                )
            except Exception as e:
                print(f"[ImageEmbedding] Face presence indexing failed (non-critical): {e}")
        finally:
            if collect_segments is not None:
                collect_segments.extend(segments_to_index)
            else:
                for seg in segments_to_index:
                    try:
                        os.unlink(seg['local_path'])
                    except Exception:
                        pass
        if indexed_count < len(records):
            raise IncompleteIndexError(indexed_count, len(records))
        return indexed_count

    def _format_search_results(
        self, items: List[Dict], user_id: str, video_hash: str, sign_urls: bool = True
    ) -> List[Dict]:
        """Shape raw image_embeddings rows into search results with ownership-checked
        screenshot references: fresh signed URLs, or the bare object keys when the caller
        signs only the frames it finally keeps (each signature is an IAM signBlob call)."""
        formatted_results = []
        for item in items:
            formatted_results.append({
                'screenshot_url': item['screenshot_url'],
                'metadata': {
                    'video_hash': item['video_hash'],
                    'segment_id': item['segment_id'],
                    'image_embedding_id': item.get('id'),
                    'start': item['start_time'],
                    'end': item['end_time'],
                    'speaker': item['speaker']
                },
                'similarity': item['similarity']
            })

        storage = get_media_storage()
        refreshed_results = []
        for image_result in formatted_results:
            object_key = storage.parse_screenshot_key(image_result['screenshot_url'])
            if not object_key or not storage.is_owned_screenshot_key(
                object_key, user_id, video_hash, allow_legacy=False
            ):
                print("[ImageEmbedding] Ignoring unrecognized screenshot reference")
                continue
            if not sign_urls:
                image_result['screenshot_url'] = object_key
                refreshed_results.append(image_result)
                continue
            try:
                image_result['screenshot_url'] = storage.generate_download_url(object_key)
            except (OSError, ValueError) as refresh_error:
                print(f"[ImageEmbedding] Screenshot refresh failed closed: {refresh_error}")
                continue
            refreshed_results.append(image_result)
        return refreshed_results


    def search_images_within(
        self,
        video_hash: str,
        query: str,
        user_id: str,
        image_embedding_ids: List[str],
        n_results: int = 5,
    ) -> List[Dict]:
        """CLIP text search restricted to the given image_embeddings ids.

        Used to find scene matches among frames where a named person appears;
        a global top-K would be dominated by other people's frames.
        """
        return self.search_images_within_many(
            video_hash, [query], user_id, image_embedding_ids, n_results
        )[0]

    def search_images_within_many(
        self,
        video_hash: str,
        queries: List[str],
        user_id: str,
        image_embedding_ids: List[str],
        n_results: int = 5,
        timed: StepTimer = _no_timer,
        path: PathRecorder = _no_path,
    ) -> List[List[Dict]]:
        """`search_images_within` for several queries: ranked in the database (migration 032),
        or, when that fails or the request exceeds its caps, by reading the frames' vectors once."""
        import json
        import numpy as np

        if not image_embedding_ids or not queries:
            return [[] for _ in queries]
        client = supabase()
        started = time.monotonic()
        query_vecs = np.asarray(
            self.clip_model.encode(list(queries), convert_to_numpy=True), dtype=np.float32
        ).reshape(len(queries), -1)
        query_norms = np.linalg.norm(query_vecs, axis=1)
        timed("encode", started)

        ids = list(dict.fromkeys(image_embedding_ids))
        if (len(queries) <= DB_RANK_MAX_QUERIES and 0 <= n_results <= DB_RANK_MAX_CLIP_ROWS
                and len(ids) <= DB_RANK_MAX_IDS):
            started = time.monotonic()
            try:
                ranked = client.rpc("rank_image_ids_by_clip", {
                    "p_user_id": user_id,
                    "target_video_hash": video_hash,
                    "image_ids": ids,
                    "query_embeddings": query_vecs.tolist(),
                    "match_count": n_results,
                }).execute().data or []
            except Exception as error:
                reason = _db_rank_failure(error)
                print(f"[ImageEmbedding] CLIP ranking in the database failed ({reason}); scoring in Python")
            else:
                timed("rank", started)
                path("db", "")
                grouped: List[List[Dict]] = [[] for _ in queries]
                for row in ranked:
                    index = row.pop("query_index", None)
                    if isinstance(index, int) and 0 <= index < len(queries):
                        grouped[index].append(row)
                return [
                    self._format_search_results(rows[:n_results], user_id, video_hash, sign_urls=False)
                    for rows in grouped
                ]
            timed("rank", started)
        else:
            reason = "caps"
        path("python", reason)

        rows_kept = []
        vectors = []
        for i in range(0, len(ids), 100):
            started = time.monotonic()
            rows = client.table('image_embeddings').select(
                'id, video_hash, segment_id, start_time, end_time, speaker, '
                'screenshot_url, embedding'
            ).eq('user_id', user_id).eq('video_hash', video_hash).in_(
                'id', ids[i:i + 100]
            ).execute()
            timed("download", started)
            started = time.monotonic()
            for row in rows.data or []:
                embedding = row.pop('embedding', None)
                if isinstance(embedding, str):
                    embedding = json.loads(embedding)
                if not embedding:
                    continue
                vec = np.asarray(embedding, dtype=np.float32)
                norm = np.linalg.norm(vec)
                if norm == 0:
                    continue
                rows_kept.append(row)
                vectors.append(vec / norm)
            timed("parse", started)

        started = time.monotonic()
        results: List[List[Dict]] = []
        for query, query_vec, query_norm in zip(queries, query_vecs, query_norms):
            if query_norm == 0 or not vectors:
                results.append([])
                continue
            similarities = np.stack(vectors) @ (query_vec / query_norm)
            scored = [
                {**row, 'similarity': float(similarity)}
                for row, similarity in zip(rows_kept, similarities)
            ]
            scored.sort(key=lambda r: r['similarity'], reverse=True)
            results.append(
                self._format_search_results(scored[:n_results], user_id, video_hash, sign_urls=False)
            )
            print(
                f"[ImageEmbedding] Found {len(results[-1])} results among {len(ids)} "
                f"restricted frames for query: {query}"
            )
        timed("score", started)
        return results

    def store_visual_embeddings(
        self, user_id: str, video_hash: str, vectors: Dict[str, List[float]], model: str
    ) -> int:
        """Store per-model vectors for the owner's frames of this video. Ids that are not the
        owner's frames of this video are dropped, so every row's video_hash is its frame's."""
        if not user_id or not video_hash:
            raise ValueError("user_id and video_hash are required to store visual embeddings")
        ids = [str(i) for i in vectors if i]
        if not ids:
            return 0
        client = supabase()
        owned = set()
        for i in range(0, len(ids), 100):
            rows = client.table('image_embeddings').select('id').eq('user_id', user_id).eq(
                'video_hash', video_hash
            ).in_('id', ids[i:i + 100]).execute().data or []
            owned.update(str(row['id']) for row in rows)
        records = [
            {
                'user_id': user_id,
                'video_hash': video_hash,
                'image_embedding_id': image_id,
                'embedding_model': model,
                'embedding': [float(v) for v in vectors[image_id]],
            }
            for image_id in ids if image_id in owned
        ]
        batch_size = 50
        total_batches = (len(records) + batch_size - 1) // batch_size
        for i in range(0, len(records), batch_size):
            self._upsert_with_retry(
                client, records[i:i + batch_size], i // batch_size + 1, total_batches,
                table='image_visual_embeddings', on_conflict='image_embedding_id,embedding_model',
            )
        return len(records)

    def visual_embedding_coverage(self, video_hash: str, user_id: str, model: str) -> Optional[tuple]:
        """(frames, frames with a vector for the model) of the owner's video; None when unknown."""
        if not user_id:
            return None
        try:
            rows = supabase().rpc("visual_embedding_coverage", {
                "p_user_id": user_id,
                "target_video_hash": video_hash,
                "target_model": model,
            }).execute().data or []
        except Exception as error:
            print(f"[ImageEmbedding] Visual embedding coverage unavailable: {type(error).__name__}")
            return None
        row = rows[0] if rows else {}
        return int(row.get("frames") or 0), int(row.get("embedded") or 0)

    def search_images_exact(
        self,
        video_hash: str,
        query: str,
        user_id: str,
        n_results: int = 60,
        exclude_ids: Optional[List[str]] = None,
    ) -> List[Dict]:
        """CLIP search over every frame of the owner's video (migration 028), with captions."""
        if not user_id:
            raise ValueError("user_id is required for screenshot search")
        query_embedding = self.clip_model.encode([query], convert_to_numpy=True).tolist()[0]
        try:
            rows = supabase().rpc("search_video_images_exact", {
                "p_user_id": user_id,
                "target_video_hash": video_hash,
                "query_embedding": query_embedding,
                "match_count": n_results,
                "exclude_ids": list(exclude_ids or []),
            }).execute().data or []
        except Exception as e:
            raise RuntimeError(f"Exact image search failed: {e}") from e
        captions = {row["id"]: row.get("caption") for row in rows}
        results = self._format_search_results(rows, user_id, video_hash, sign_urls=False)
        for item in results:
            item["caption"] = captions.get(item["metadata"]["image_embedding_id"])
        return results

    def clip_embeddings_by_ids(
        self, video_hash: str, user_id: str, image_ids: List[str]
    ) -> Dict[str, List[float]]:
        """The stored CLIP vectors of at most 64 of the owner's frames of this video."""
        from services.chat.visual_refs import _parse_vector

        if not user_id:
            raise ValueError("user_id is required for screenshot vectors")
        ids = list(dict.fromkeys(i for i in image_ids if i))[:64]
        if not ids:
            return {}
        rows = supabase().rpc("image_clip_embeddings_by_ids", {
            "p_user_id": user_id,
            "target_video_hash": video_hash,
            "image_ids": ids,
        }).execute().data or []
        vectors = {}
        for row in rows:
            vector = _parse_vector(row.get("embedding"))
            if vector:
                vectors[str(row["id"])] = vector
        return vectors

    @property
    def caption_embedding_model(self) -> SentenceTransformer:
        from services.transcript_embedding_service import transcript_embedding_service
        return transcript_embedding_service.embedding_model

    @staticmethod
    def _video_caption_cap(duration_seconds: Optional[float]) -> int:
        max_frames = max(0, int(settings.CAPTION_MAX_FRAMES))
        if max_frames <= 0:
            return 0
        interval = float(getattr(settings, "CAPTION_TARGET_INTERVAL_SECONDS", 0) or 0)
        if duration_seconds and duration_seconds > 0 and interval > 0:
            floor_frames = max(0, int(settings.CAPTION_WORKER_MAX_FRAMES))
            return min(max_frames, max(floor_frames, math.ceil(duration_seconds / interval)))
        return max_frames

    @staticmethod
    def _count_captioned_frames(client, user_id: str, video_hash: str, model_name: str) -> int:
        if not user_id:
            raise ValueError("user_id is required for caption indexing")
        if not callable(getattr(client.table("image_embeddings"), "select", None)):
            return 0

        def count(leave_out_chat: bool) -> int:
            query = (
                client.table("image_embeddings").select("id", count="exact")
                .eq("user_id", user_id)
                .eq("video_hash", video_hash)
                .eq("caption_embedding_model", model_name)
            )
            if leave_out_chat:
                query = query.neq("caption_origin", "chat")
            result = query.limit(1).execute()
            return int(result.count) if result.count is not None else len(result.data or [])

        try:
            return count(leave_out_chat=True)
        except Exception as error:
            if "caption_origin" not in str(error):
                raise
            print("[ImageEmbedding] caption_origin is missing (migration 031 not applied); counting every caption")
            return count(leave_out_chat=False)

    @staticmethod
    def _video_image_duration(client, user_id: str, video_hash: str) -> Optional[float]:
        if not user_id:
            raise ValueError("user_id is required for caption indexing")
        table = client.table("image_embeddings")
        if not callable(getattr(table, "select", None)):
            return None
        result = (
            table.select("start_time, end_time")
            .eq("user_id", user_id)
            .eq("video_hash", video_hash)
            .order("end_time", desc=True)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        if not rows:
            return None
        row = rows[0]
        duration = float(row.get("end_time") or row.get("start_time") or 0)
        return duration if duration > 0 else None

    async def caption_video_images(
        self,
        video_hash: str,
        user_id: str,
        segments: Optional[List[Dict]] = None,
        api_key: Optional[str] = None,
        force: bool = False,
        progress_cb: Optional[Callable[[int, int], None]] = None,
        max_frames: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
        require_user_key: bool = False,
        caption_provider: str = "xai",
        duration_seconds: Optional[float] = None,
    ) -> CaptionRun:
        """Claims up to max_frames frames spread across the video, captions and stores each.

        require_user_key: return before claiming anything when api_key is empty, instead of
        falling back to a server key (background runs bill the owner only).
        """
        run = CaptionRun()
        started_at = datetime.now(timezone.utc)
        operation = self._caption_video_images(
            run, video_hash, user_id, segments=segments, api_key=api_key, force=force,
            progress_cb=progress_cb, max_frames=max_frames, timeout_seconds=timeout_seconds,
            require_user_key=require_user_key, caption_provider=caption_provider,
            duration_seconds=duration_seconds,
        )
        try:
            if timeout_seconds is None:
                await operation
            else:
                try:
                    await asyncio.wait_for(operation, timeout=max(0.01, timeout_seconds))
                except asyncio.TimeoutError:
                    pass
        finally:
            if run.key_problem and require_user_key:
                from services.key_status import mark_saved_key_unusable
                await asyncio.to_thread(
                    mark_saved_key_unusable,
                    user_id, _normalized_caption_provider(caption_provider), api_key,
                    run.key_problem, started_at,
                )
        return run

    async def _caption_video_images(
        self,
        run: "CaptionRun",
        video_hash: str,
        user_id: str,
        segments: Optional[List[Dict]] = None,
        api_key: Optional[str] = None,
        force: bool = False,
        progress_cb: Optional[Callable[[int, int], None]] = None,
        max_frames: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
        require_user_key: bool = False,
        caption_provider: str = "xai",
        duration_seconds: Optional[float] = None,
    ) -> None:
        deadline = time.monotonic() + timeout_seconds if timeout_seconds else None
        if not user_id:
            raise ValueError("user_id is required for caption indexing")
        if not settings.ENABLE_VISION_CAPTIONS:
            return
        if require_user_key and not api_key:
            return
        # Checked before claiming: a claim spends one of the frame's attempts.
        provider = new_caption_provider(caption_provider, api_key)
        if not provider or not provider.is_available():
            return

        model_name = settings.TEXT_EMBEDDING_MODEL
        limit = min(max_frames or settings.CAPTION_MAX_FRAMES, settings.CAPTION_MAX_FRAMES, 1000)
        if limit <= 0:
            return
        client = supabase()
        if not force:
            resolved_duration = duration_seconds
            if (resolved_duration is None or resolved_duration <= 0) and segments:
                inferred = max(
                    (float(s.get("end") or s.get("start") or 0) for s in segments),
                    default=0.0,
                )
                resolved_duration = inferred if inferred > 0 else None
            if resolved_duration is None or resolved_duration <= 0:
                try:
                    resolved_duration = await asyncio.to_thread(
                        self._video_image_duration, client, user_id, video_hash
                    )
                except Exception as error:
                    print(f"[ImageEmbedding] Caption duration lookup skipped: {error}")
                    resolved_duration = None
            try:
                already_captioned = await asyncio.to_thread(
                    self._count_captioned_frames, client, user_id, video_hash, model_name
                )
            except Exception as error:
                print(f"[ImageEmbedding] Captioned frame count skipped: {error}")
                already_captioned = 0
            video_cap = self._video_caption_cap(resolved_duration)
            remaining_for_video = max(0, video_cap - already_captioned)
            if remaining_for_video <= 0:
                return
            limit = min(limit, remaining_for_video)
        try:
            response = await asyncio.to_thread(
                lambda: client.rpc("claim_caption_frames", {
                    "p_user_id": user_id,
                    "target_video_hash": video_hash,
                    "target_embedding_model": model_name,
                    "batch_limit": limit,
                    "include_existing": force,
                    "max_attempts": settings.CAPTION_MAX_ATTEMPTS,
                    "lease_seconds": settings.CAPTION_CLAIM_LEASE_SECONDS,
                }).execute()
            )
            rows = response.data or []
        except Exception as error:
            print(f"[ImageEmbedding] Caption discovery unavailable: {error}")
            return
        run.claimed = len(rows)
        if not rows:
            return

        storage = get_media_storage()
        local_paths = {
            str(segment.get("segment_id")): segment.get("local_path")
            for segment in segments or [] if segment.get("local_path")
        }
        semaphore = asyncio.Semaphore(max(1, min(settings.XAI_CAPTION_CONCURRENCY, 8)))
        done = 0
        # Frames that used their claimed attempt; the rest are handed back at the end.
        tried: set = set()
        abort_reason: Optional[str] = None

        async def generate(row) -> Optional[str]:
            nonlocal abort_reason
            if abort_reason or (deadline and time.monotonic() >= deadline):
                return None
            if row.get("caption") and not force:
                tried.add(row["id"])
                return row["caption"]
            path = None
            temporary = False
            try:
                reference = row.get("screenshot_url")
                object_key = storage.parse_screenshot_key(reference)
                if not object_key or not storage.is_owned_screenshot_key(
                    object_key, user_id, video_hash, allow_legacy=False
                ):
                    # Spends the attempt so an unusable frame stops coming back.
                    tried.add(row["id"])
                    return None
                path = local_paths.get(str(row.get("segment_id")))
                if not path or not os.path.exists(path):
                    path = await asyncio.to_thread(
                        storage.materialize_screenshot, object_key, user_id, video_hash, False
                    )
                    temporary = True
                if abort_reason or getattr(provider, "caption_abort_reason", None) or (
                    deadline and time.monotonic() >= deadline
                ):
                    return None
                remaining = max(0.01, deadline - time.monotonic()) if deadline else 100.0
                tried.add(row["id"])
                run.attempted += 1
                caption = await asyncio.wait_for(provider.caption_image(path), timeout=remaining)
                run.key_problem = run.key_problem or getattr(provider, "caption_key_problem", None)
                provider_abort = getattr(provider, "caption_abort_reason", None)
                if provider_abort and not abort_reason:
                    abort_reason = provider_abort
                    print(
                        f"[ImageEmbedding] Stopping caption run early ({abort_reason}); "
                        "releasing remaining frames"
                    )
                return None if _looks_like_refusal(caption) else caption
            except (Exception, asyncio.TimeoutError) as error:
                print(f"[ImageEmbedding] Caption failed for {row.get('id')}: {error}")
                return None
            finally:
                if temporary and path:
                    try:
                        os.unlink(path)
                    except OSError:
                        pass

        async def caption_one(row) -> None:
            nonlocal done
            async with semaphore:
                if abort_reason:
                    return
                try:
                    # Stored per frame, before progress_cb (which can raise JobCancelled),
                    # so a cancel or timeout keeps every frame already paid for.
                    caption = await generate(row)
                    if caption and await self.store_caption(user_id, video_hash, row["id"], caption, client=client):
                        run.stored += 1
                finally:
                    done += 1
                    if progress_cb:
                        progress_cb(done, len(rows))

        tasks = [asyncio.create_task(caption_one(row)) for row in _bisect_order(_chronological_rows(rows))]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            untried: Dict[str, List[str]] = {}
            for row in rows:
                if row["id"] not in tried:
                    untried.setdefault(row.get("claimed_at"), []).append(row["id"])
            for claimed_at, image_ids in untried.items():
                await self._release_caption_claims(client, user_id, video_hash, image_ids, claimed_at)

    async def store_caption(
        self, user_id: str, video_hash: str, image_id: str, caption: str, client=None
    ) -> bool:
        if not user_id:
            return False
        model_name = settings.TEXT_EMBEDDING_MODEL
        try:
            client = client or supabase()
            sentences = _split_caption_sentences(caption)
            texts = [caption] + sentences
            embeddings = await asyncio.to_thread(
                lambda: self.caption_embedding_model.encode(texts, convert_to_numpy=True).tolist()
            )
            sentence_rows = [
                {"sentence": sentence, "embedding": embedding}
                for sentence, embedding in zip(sentences, embeddings[1:])
            ]
            response = await asyncio.to_thread(
                lambda: client.rpc("store_image_caption", {
                    "p_user_id": user_id,
                    "target_video_hash": video_hash,
                    "image_id": image_id,
                    "caption_text": caption,
                    "caption_vector": embeddings[0],
                    "target_embedding_model": model_name,
                    "sentence_rows": sentence_rows,
                }).execute()
            )
            return response.data is True
        except Exception as error:
            print(f"[ImageEmbedding] Caption storage failed for {image_id}: {type(error).__name__}")
            return False

    @staticmethod
    async def _release_caption_claims(
        client, user_id: str, video_hash: str, image_ids: List[str], claimed_at: Optional[str],
        rpc: str = "release_caption_frames",
    ) -> None:
        if not claimed_at:
            return
        try:
            await asyncio.to_thread(
                lambda: client.rpc(rpc, {
                    "p_user_id": user_id,
                    "target_video_hash": video_hash,
                    "image_ids": image_ids,
                    "p_claimed_at": claimed_at,
                }).execute()
            )
        except Exception as error:
            # The 10-minute lease still frees them; they only lose one of their attempts.
            print(f"[ImageEmbedding] Releasing {len(image_ids)} untried caption claims failed: {type(error).__name__}")

    def search_images_by_caption(
        self, video_hash: str, query: str, user_id: str, n_results: int = 6
    ) -> List[Dict]:
        if not user_id:
            raise ValueError("user_id is required for caption search")
        if not settings.ENABLE_VISION_CAPTIONS:
            return []
        from services.transcript_embedding_service import prepare_embedding_query

        try:
            embedding = self.caption_embedding_model.encode(
                [prepare_embedding_query(query)], convert_to_numpy=True
            ).tolist()[0]
            result = supabase().rpc("search_images_by_caption_sentences", {
                "p_user_id": user_id,
                "query_embedding": embedding,
                "target_video_hash": video_hash,
                "target_embedding_model": settings.TEXT_EMBEDDING_MODEL,
                "match_count": n_results,
            }).execute()
            rows = result.data or []
            formatted = self._format_search_results(rows, user_id, video_hash, sign_urls=False)
            captions = {row["id"]: row.get("caption") for row in rows}
            for item in formatted:
                item["caption"] = captions.get(item["metadata"]["image_embedding_id"])
                item["source"] = "caption"
            return formatted
        except Exception as error:
            print(f"[ImageEmbedding] Caption search unavailable: {error}")
            return []

    def search_images_by_caption_within(
        self,
        video_hash: str,
        query: str,
        user_id: str,
        image_embedding_ids: List[str],
        n_results: int = 6,
        timed: StepTimer = _no_timer,
        path: PathRecorder = _no_path,
    ) -> List[Dict]:
        """Caption semantic search restricted to the given image_embeddings ids: ranked in the
        database (migration 032), or, when that fails or exceeds its caps, in Python."""
        import numpy as np
        from services.transcript_embedding_service import prepare_embedding_query

        if not user_id:
            raise ValueError("user_id is required for caption search")
        if not settings.ENABLE_VISION_CAPTIONS or not image_embedding_ids:
            return []

        try:
            started = time.monotonic()
            query_vec = np.asarray(
                self.caption_embedding_model.encode(
                    [prepare_embedding_query(query)], convert_to_numpy=True
                )[0],
                dtype=np.float32,
            )
            query_norm = np.linalg.norm(query_vec)
            timed("encode", started)
            if query_norm == 0:
                return []

            client = supabase()
            ids = list(dict.fromkeys(image_embedding_ids))
            top = self._rank_captions_in_db(
                client, video_hash, user_id, ids, query_vec, n_results, timed, path
            )
            if top is None:
                top = self._rank_captions_by_download(
                    client, video_hash, user_id, ids, query_vec, query_norm, n_results, timed
                )
            formatted = self._format_search_results(top, user_id, video_hash, sign_urls=False)
            captions = {row["id"]: row.get("caption") for row in top}
            for item in formatted:
                item["caption"] = captions.get(item["metadata"]["image_embedding_id"])
                item["source"] = "caption"
            return formatted
        except Exception as error:
            print(f"[ImageEmbedding] Restricted caption search unavailable: {error}")
            return []

    @staticmethod
    def _rank_captions_in_db(
        client, video_hash, user_id, ids, query_vec, n_results, timed, path
    ) -> Optional[List[Dict]]:
        """The top caption rows from rank_image_ids_by_caption, or None to use the download path."""
        if not (0 <= n_results <= DB_RANK_MAX_CAPTION_ROWS and len(ids) <= DB_RANK_MAX_IDS):
            path("python", "caps")
            return None
        started = time.monotonic()
        try:
            rows = client.rpc("rank_image_ids_by_caption", {
                "p_user_id": user_id,
                "target_video_hash": video_hash,
                "image_ids": ids,
                "query_embedding": query_vec.tolist(),
                "target_embedding_model": settings.TEXT_EMBEDDING_MODEL,
                "match_count": n_results,
            }).execute().data or []
        except Exception as error:
            timed("rank", started)
            reason = _db_rank_failure(error)
            print(f"[ImageEmbedding] Caption ranking in the database failed ({reason}); scoring in Python")
            path("python", reason)
            return None
        timed("rank", started)
        path("db", "")
        return rows[:n_results]

    @staticmethod
    def _rank_captions_by_download(
        client, video_hash, user_id, ids, query_vec, query_norm, n_results, timed
    ) -> List[Dict]:
        import json
        import numpy as np

        scored = []
        for i in range(0, len(ids), 100):
            started = time.monotonic()
            rows = (
                client.table("image_embeddings")
                .select(
                    "id, video_hash, segment_id, start_time, end_time, speaker, "
                    "screenshot_url, caption, caption_embedding"
                )
                .eq("user_id", user_id)
                .eq("video_hash", video_hash)
                .eq("caption_embedding_model", settings.TEXT_EMBEDDING_MODEL)
                .in_("id", ids[i:i + 100])
                .execute()
            )
            timed("download", started)
            started = time.monotonic()
            for row in rows.data or []:
                embedding = row.pop("caption_embedding", None)
                if isinstance(embedding, str):
                    embedding = json.loads(embedding)
                if not embedding:
                    continue
                vec = np.asarray(embedding, dtype=np.float32)
                norm = np.linalg.norm(vec)
                if norm == 0:
                    continue
                scored.append((row, vec, norm))
            timed("parse", started)

        started = time.monotonic()
        for row, vec, norm in scored:
            row["similarity"] = float(vec @ query_vec / (norm * query_norm))
        scored = [row for row, _, _ in scored]
        timed("score", started)

        scored.sort(key=lambda r: r["similarity"], reverse=True)
        return scored[:n_results]

    @staticmethod
    def _evenly_sample(rows: List[Dict], limit: int) -> List[Dict]:
        if limit <= 0 or not rows:
            return []
        if len(rows) <= limit:
            return list(rows)
        if limit == 1:
            return [rows[len(rows) // 2]]
        last = len(rows) - 1
        seen_indices = set()
        sampled: List[Dict] = []
        for i in range(limit):
            idx = round(i * last / (limit - 1))
            if idx not in seen_indices:
                seen_indices.add(idx)
                sampled.append(rows[idx])
        return sampled

    def get_images_in_range(
        self,
        video_hash: str,
        user_id: str,
        start: float,
        end: float,
        limit: Optional[int] = None,
        sign_urls: bool = True,
    ) -> List[Dict]:
        """Return indexed frames overlapping [start, end] in chronological order.

        Always scoped to (user_id, video_hash). When `limit` is given and more
        rows match, evenly subsamples across the range before signing URLs.
        """
        import math

        if not user_id:
            raise ValueError("user_id is required for time-range image lookup")
        if not (math.isfinite(start) and math.isfinite(end)) or end < start:
            return []

        try:
            result = (
                supabase()
                .table("image_embeddings")
                .select("id, video_hash, segment_id, start_time, end_time, speaker, screenshot_url, caption")
                .eq("user_id", user_id)
                .eq("video_hash", video_hash)
                .lte("start_time", end)
                .gte("end_time", start)
                .order("start_time", desc=False)
                .limit(200)
                .execute()
            )
            rows = result.data or []
            if not rows:
                return []

            selected = self._evenly_sample(rows, limit) if limit is not None else rows
            if not sign_urls:
                return [
                    {
                        "id": row.get("id"),
                        "segment_id": row.get("segment_id"),
                        "start_time": row.get("start_time"),
                        "end_time": row.get("end_time"),
                        "speaker": row.get("speaker"),
                        "caption": row.get("caption"),
                    }
                    for row in selected
                ]

            for row in selected:
                row["similarity"] = 1.0
            formatted = self._format_search_results(selected, user_id, video_hash)
            captions = {row["id"]: row.get("caption") for row in selected}
            for item in formatted:
                item["caption"] = captions.get(item["metadata"]["image_embedding_id"])
                item["source"] = "time_range"
            return formatted
        except Exception as error:
            print(f"[ImageEmbedding] Time-range image lookup failed: {error}")
            return []

    def face_matches(self, video_hash: str, user_id: str, embedding, threshold: float) -> List[Dict]:
        """Pages until an empty page, not a short one, so a server cap below the page size
        can't end the loop early."""
        if not user_id:
            raise ValueError("user_id is required for face matching")
        client = supabase()
        rows: List[Dict] = []
        for _ in range(FACE_MATCH_MAX_PAGES):
            page = client.rpc(
                "match_faces_by_embedding",
                {
                    "p_user_id": user_id,
                    "target_video_hash": video_hash,
                    "query_embedding": embedding,
                    "similarity_threshold": threshold,
                    "match_limit": _INT4_MAX,
                },
            ).order("similarity", desc=True).order("image_embedding_id").range(
                len(rows), len(rows) + _SUPABASE_MAX_ROWS - 1
            ).execute().data or []
            if not page:
                return rows
            rows.extend(page)
        print(
            f"[ImageEmbedding] WARNING: face matching stopped at {FACE_MATCH_MAX_PAGES} pages "
            f"({len(rows)} faces); the weakest matches beyond them are not used"
        )
        return rows

    def frame_times(self, video_hash: str, user_id: str) -> List[Dict]:
        if not user_id:
            raise ValueError("user_id is required for frame lookup")
        client = supabase()
        frames: List[Dict] = []
        page = 1000
        offset = 0
        while True:
            rows = (
                client.table("image_embeddings")
                .select("id, start_time, end_time")
                .eq("user_id", user_id)
                .eq("video_hash", video_hash)
                .order("id")
                .range(offset, offset + page - 1)
                .execute()
            ).data or []
            frames.extend(rows)
            if len(rows) < page:
                return frames
            offset += page

    def indexed_image_count(self, video_hash: str, user_id: str) -> int:
        try:
            client = supabase()
            result = client.table('image_embeddings').select(
                'id', count='exact'
            ).eq('user_id', user_id).eq('video_hash', video_hash).limit(1).execute()
            return int(result.count or 0)
        except Exception as e:
            raise RuntimeError(f"Image embedding availability check failed: {e}") from e

    def delete_image_embeddings(self, video_hash: str, user_id: str) -> bool:
        """
        Delete all image embeddings for a video

        Args:
            video_hash: Unique hash of the video

        Returns:
            True if successful, False otherwise
        """
        try:
            client = supabase()
            client.table('image_embeddings').delete().eq(
                'user_id', user_id
            ).eq('video_hash', video_hash).execute()
            print(f"[ImageEmbedding] Deleted embeddings for video {video_hash}")
            return True
        except Exception as e:
            raise RuntimeError(f"Image embedding deletion failed: {e}") from e

    def get_indexed_count(self, video_hash: str, user_id: str) -> int:
        """
        Get the count of indexed images for a video

        Args:
            video_hash: Unique hash of the video

        Returns:
            Number of indexed images
        """
        try:
            client = supabase()
            result = client.table('image_embeddings').select(
                'id', count='exact'
            ).eq('user_id', user_id).eq('video_hash', video_hash).execute()
            return result.count if result.count else 0
        except Exception as e:
            raise RuntimeError(f"Image embedding count failed: {e}") from e


# Global instance
image_embedding_service = ImageEmbeddingService()
