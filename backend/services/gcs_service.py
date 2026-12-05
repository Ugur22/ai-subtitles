"""
GCS (Google Cloud Storage) service for handling large file uploads.

This service enables direct-to-GCS uploads which bypass Cloud Run's 32MB request limit.
"""
import concurrent.futures
import logging
import os
import re
import tempfile
import time
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple, Dict
from urllib.parse import parse_qs, urlsplit
from google.cloud import storage
from google.api_core.exceptions import NotFound
from google.auth import default
from google.auth.transport import requests as auth_requests
from requests.adapters import HTTPAdapter

from config import settings

logger = logging.getLogger(__name__)

GCS_SCREENSHOT_WORKERS = 16
# requests' default pool of 10 discards the extra connections ("Connection pool is full")
# and reopens TLS each time.
GCS_HTTP_POOL_SIZE = 2 * GCS_SCREENSHOT_WORKERS
# At most this many screenshot URLs are signed at once by sign_screenshot_paths.
SCREENSHOT_SIGN_CONCURRENCY = 8
# Signed URLs with more than this left are reused as they are.
SCREENSHOT_URL_REFRESH_MARGIN = timedelta(days=2)
# Workers of the shared sign executor. Larger than the batch concurrency so a few
# abandoned hung calls, or two batches at once, don't leave signs waiting in the
# queue: the per-attempt timeout also counts the time spent queued.
GCS_SIGN_EXECUTOR_WORKERS = 2 * SCREENSHOT_SIGN_CONCURRENCY


class SignBatch:
    """Result of GCSService.sign_screenshot_paths."""

    def __init__(self):
        self.signed: Dict[str, str] = {}
        self.failed = 0
        self.stopped = False


class GCSService:

    _client: Optional[storage.Client] = None
    _bucket: Optional[storage.Bucket] = None
    _credentials = None
    _service_account_email: Optional[str] = None

    @staticmethod
    def _upload_path(user_id: str, upload_intent_id: str, filename: str) -> str:
        """Build an object path that is bound to both its owner and upload intent."""
        if not user_id or not upload_intent_id:
            raise ValueError("user_id and upload_intent_id are required")
        safe_filename = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(filename)).strip("._")
        if not safe_filename:
            safe_filename = "upload.bin"
        return f"{settings.GCS_UPLOAD_PREFIX}{user_id}/{upload_intent_id}/{safe_filename}"

    @staticmethod
    def is_user_upload_path(gcs_path: str, user_id: str) -> bool:
        return bool(gcs_path and user_id and gcs_path.startswith(
            f"{settings.GCS_UPLOAD_PREFIX}{user_id}/"
        ))

    @classmethod
    def _get_credentials(cls):
        """Get credentials and service account email for IAM signing."""
        if cls._credentials is None:
            cls._credentials, project = default()

            # Get service account email - always fetch from metadata server on Cloud Run
            # because compute_engine.Credentials.service_account_email returns "default"
            cls._service_account_email = None

            # First try metadata server (works on Cloud Run)
            try:
                import requests
                response = requests.get(
                    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email",
                    headers={"Metadata-Flavor": "Google"},
                    timeout=5
                )
                if response.status_code == 200 and "@" in response.text:
                    cls._service_account_email = response.text.strip()
                    print(f"[GCS] Got service account email from metadata: {cls._service_account_email}")
            except Exception as e:
                print(f"[GCS] Metadata server not available: {e}")

            # Fall back to credentials attribute (works with service account key files)
            if cls._service_account_email is None:
                if hasattr(cls._credentials, 'service_account_email'):
                    email = cls._credentials.service_account_email
                    if email and "@" in email:
                        cls._service_account_email = email
                        print(f"[GCS] Got service account email from credentials: {email}")

            if cls._service_account_email is None:
                print("[GCS] WARNING: Could not determine service account email!")

        # Refresh credentials if needed
        if not cls._credentials.valid:
            cls._credentials.refresh(auth_requests.Request())

        return cls._credentials

    @classmethod
    def _get_client(cls) -> storage.Client:
        if cls._client is None:
            credentials = cls._get_credentials()
            session = auth_requests.AuthorizedSession(credentials)
            session.mount(
                "https://",
                HTTPAdapter(pool_connections=GCS_HTTP_POOL_SIZE, pool_maxsize=GCS_HTTP_POOL_SIZE),
            )
            cls._client = storage.Client(credentials=credentials, _http=session)
        return cls._client

    @classmethod
    def _get_bucket(cls) -> storage.Bucket:
        """Get or create a bucket reference (singleton)."""
        if cls._bucket is None:
            client = cls._get_client()
            cls._bucket = client.bucket(settings.GCS_BUCKET_NAME)
        return cls._bucket

    @classmethod
    def generate_upload_signed_url(
        cls,
        filename: str,
        user_id: str,
        upload_intent_id: str,
        content_type: str = "video/mp4",
        expiry_seconds: Optional[int] = None
    ) -> Tuple[str, str]:
        """
        Generate a signed URL for direct upload to GCS.

        Use this for files < 100MB. For larger files, use resumable upload.
        Uses IAM signBlob API for Cloud Run compatibility (no private key needed).

        Args:
            filename: Original filename (will be sanitized)
            content_type: MIME type of the file
            expiry_seconds: URL expiry time (default from settings)

        Returns:
            Tuple of (signed_url, gcs_path)
        """
        # Get credentials for IAM signing
        credentials = cls._get_credentials()
        bucket = cls._get_bucket()
        expiry = expiry_seconds or settings.GCS_SIGNED_URL_EXPIRY

        gcs_path = cls._upload_path(user_id, upload_intent_id, filename)

        blob = bucket.blob(gcs_path)

        # Generate signed URL using IAM signBlob (works on Cloud Run)
        signed_url = blob.generate_signed_url(
            version="v4",
            expiration=timedelta(seconds=expiry),
            method="PUT",
            content_type=content_type,
            service_account_email=cls._service_account_email,
            access_token=credentials.token,
        )

        print(f"[GCS] Generated signed URL for upload: {gcs_path}")
        return signed_url, gcs_path

    @classmethod
    def generate_resumable_upload_url(
        cls,
        filename: str,
        user_id: str,
        upload_intent_id: str,
        content_type: str = "video/mp4",
        expiry_seconds: Optional[int] = None
    ) -> Tuple[str, str]:
        """
        Generate a resumable upload URL for large files (>100MB).

        Resumable uploads support:
        - Pause and resume
        - Automatic retry on network failures
        - Progress tracking
        Uses IAM signBlob API for Cloud Run compatibility.

        Args:
            filename: Original filename
            content_type: MIME type of the file
            expiry_seconds: Session expiry time

        Returns:
            Tuple of (resumable_upload_url, gcs_path)
        """
        # Get credentials for IAM signing
        credentials = cls._get_credentials()
        bucket = cls._get_bucket()
        expiry = expiry_seconds or settings.GCS_SIGNED_URL_EXPIRY

        gcs_path = cls._upload_path(user_id, upload_intent_id, filename)

        blob = bucket.blob(gcs_path)

        # Generate signed URL that initiates a resumable upload (using IAM signing)
        signed_url = blob.generate_signed_url(
            version="v4",
            expiration=timedelta(seconds=expiry),
            method="POST",
            headers={"x-goog-resumable": "start"},
            content_type=content_type,
            service_account_email=cls._service_account_email,
            access_token=credentials.token,
        )

        print(f"[GCS] Generated resumable upload URL for: {gcs_path}")
        return signed_url, gcs_path

    @classmethod
    def file_exists(cls, gcs_path: str) -> bool:
        """Check if a file exists in GCS."""
        bucket = cls._get_bucket()
        blob = bucket.blob(gcs_path)
        return blob.exists()

    @classmethod
    def get_file_size(cls, gcs_path: str) -> int:
        """Get the size of a file in GCS (bytes)."""
        bucket = cls._get_bucket()
        blob = bucket.blob(gcs_path)
        blob.reload()
        return blob.size or 0

    @classmethod
    def download_to_temp(cls, gcs_path: str, suffix: str = "") -> str:
        """
        Download a file from GCS to a temporary local file.

        Args:
            gcs_path: Path in GCS (e.g., "uploads/uuid_video.mp4")
            suffix: File suffix for temp file (e.g., ".mp4")

        Returns:
            Path to the downloaded temporary file
        """
        bucket = cls._get_bucket()
        blob = bucket.blob(gcs_path)

        # Create temp file with proper suffix
        if not suffix and "." in gcs_path:
            suffix = "." + gcs_path.rsplit(".", 1)[-1]

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            temp_path = tmp.name

        print(f"[GCS] Downloading {gcs_path} to {temp_path}...")
        blob.download_to_filename(temp_path)

        file_size = os.path.getsize(temp_path)
        print(f"[GCS] Downloaded {file_size / (1024*1024):.1f} MB")

        return temp_path

    @classmethod
    def processed_key(cls, gcs_path: str) -> str:
        if gcs_path.startswith(settings.GCS_PROCESSED_PREFIX):
            return gcs_path
        if not gcs_path.startswith(settings.GCS_UPLOAD_PREFIX):
            raise ValueError("only uploaded media can be copied to processed storage")
        relative_path = gcs_path[len(settings.GCS_UPLOAD_PREFIX):]
        if not relative_path or relative_path.startswith("/") or ".." in relative_path.split("/"):
            raise ValueError("invalid upload path")
        return f"{settings.GCS_PROCESSED_PREFIX}{relative_path}"

    @classmethod
    def copy_to_processed(cls, gcs_path: str) -> str:
        """Copy media without deleting its source; safe to retry after a crash."""
        destination = cls.processed_key(gcs_path)
        if destination == gcs_path:
            return destination
        bucket = cls._get_bucket()
        source = bucket.blob(gcs_path)
        destination_blob = bucket.blob(destination)
        try:
            source.reload()
        except NotFound:
            if destination_blob.exists():
                return destination
            raise
        if destination_blob.exists():
            destination_blob.reload()
            if destination_blob.size == source.size:
                return destination
        bucket.copy_blob(source, bucket, destination)
        destination_blob.reload()
        if destination_blob.size != source.size:
            raise RuntimeError("processed media copy size mismatch")
        return destination

    @classmethod
    def move_to_processed(cls, gcs_path: str) -> str:
        """
        Move a file from uploads/ to processed/ folder.

        This is called after successful transcription to:
        1. Keep the file for video playback
        2. Apply different lifecycle rules (7 days instead of 1 day)

        Args:
            gcs_path: Current path in GCS

        Returns:
            New path in processed/ folder
        """
        bucket = cls._get_bucket()
        new_path = cls.processed_key(gcs_path)
        if new_path == gcs_path:
            raise ValueError("media is already in processed storage")

        # Copy to new location
        source_blob = bucket.blob(gcs_path)
        bucket.copy_blob(source_blob, bucket, new_path)

        # Verify the copy actually landed before deleting the source, so a failed
        # copy never results in the video being lost entirely.
        new_blob = bucket.blob(new_path)
        if not new_blob.exists():
            raise RuntimeError(
                f"copy to {new_path} did not produce an object; leaving source intact"
            )

        # Delete original only after the copy is confirmed
        source_blob.delete()

        print(f"[GCS] Moved {gcs_path} -> {new_path}")
        return new_path

    @classmethod
    def generate_download_signed_url(
        cls,
        gcs_path: str,
        expiry_seconds: Optional[int] = None
    ) -> str:
        """
        Generate a signed URL for downloading/streaming a file.

        Use this for video playback - URLs are valid for 24 hours by default.
        Uses IAM signBlob API for Cloud Run compatibility.

        Args:
            gcs_path: Path in GCS
            expiry_seconds: URL expiry time (default 24 hours)

        Returns:
            Signed URL for GET request
        """
        # Get credentials for IAM signing
        credentials = cls._get_credentials()
        bucket = cls._get_bucket()
        blob = bucket.blob(gcs_path)
        expiry = expiry_seconds or settings.GCS_DOWNLOAD_URL_EXPIRY
        # GCS IAM-signed URLs (access token method) max out at 7 days
        expiry = min(expiry, 604800)

        signed_url = blob.generate_signed_url(
            version="v4",
            expiration=timedelta(seconds=expiry),
            method="GET",
            service_account_email=cls._service_account_email,
            access_token=credentials.token,
        )

        return signed_url

    # Shared executor used to time-bound the IAM signBlob call. The storage library's
    # signing path has a fixed ~120s retry budget that isn't configurable, and it opens
    # a fresh TLS connection per call; under a transient SSL/network error a single hung
    # call can otherwise consume an entire Cloud Scheduler invocation (see the
    # refresh-screenshot-urls cron). Submitting to a shared pool lets us abandon a stuck
    # call after a short timeout without blocking the caller.
    _sign_executor: Optional["concurrent.futures.ThreadPoolExecutor"] = None

    @classmethod
    def _get_sign_executor(cls) -> "concurrent.futures.ThreadPoolExecutor":
        if cls._sign_executor is None:
            cls._sign_executor = concurrent.futures.ThreadPoolExecutor(
                max_workers=GCS_SIGN_EXECUTOR_WORKERS, thread_name_prefix="gcs-sign"
            )
        return cls._sign_executor

    @classmethod
    def generate_download_signed_url_resilient(
        cls,
        gcs_path: str,
        expiry_seconds: Optional[int] = None,
        attempts: int = 3,
        per_attempt_timeout: float = 20.0,
        deadline: Optional[float] = None,
    ) -> str:
        """Signed URL with bounded per-attempt timeout and fast retries.

        Wraps generate_download_signed_url so a transient SSL/timeout talking to
        iamcredentials.googleapis.com retries quickly instead of stalling for the
        library's full ~120s budget. Intended for batch callers (the URL-refresh
        cron) that re-sign many URLs under Cloud Scheduler's 300s deadline.

        ``deadline`` is a ``time.monotonic()`` value: no attempt starts after it,
        and each attempt waits at most until it.
        """
        last_err: Optional[Exception] = None
        for attempt in range(1, attempts + 1):
            timeout = per_attempt_timeout
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise last_err if last_err else TimeoutError("signing deadline passed")
                timeout = min(timeout, remaining)
            fut = cls._get_sign_executor().submit(
                cls.generate_download_signed_url, gcs_path, expiry_seconds
            )
            try:
                return fut.result(timeout=timeout)
            except Exception as e:  # TimeoutError or signing/network error
                last_err = e
                # Don't wait on a hung future; let it drain in the background pool.
                fut.cancel()
                logger.warning(
                    "[GCS] sign attempt %d/%d failed for %s: %s",
                    attempt, attempts, gcs_path, e,
                )
        raise last_err if last_err else RuntimeError("signing failed")

    @classmethod
    def upload_screenshot(
        cls,
        local_path: str,
        video_hash: str,
        timestamp: float
    ) -> str:
        """
        Upload a single screenshot to GCS and return signed URL.

        Args:
            local_path: Path to the local screenshot file
            video_hash: Video hash for organizing screenshots
            timestamp: Timestamp of the screenshot

        Returns:
            Signed URL for the uploaded screenshot
        """
        bucket = cls._get_bucket()

        # Generate GCS path: screenshots/{video_hash}/{timestamp}.jpg
        filename = f"{timestamp:.2f}.jpg"
        gcs_path = f"{settings.GCS_SCREENSHOTS_PREFIX}{video_hash}/{filename}"

        # Upload the file
        blob = bucket.blob(gcs_path)
        blob.upload_from_filename(local_path)

        print(f"[GCS] Uploaded screenshot: {gcs_path}")

        # Generate signed URL for viewing
        signed_url = cls.generate_download_signed_url(
            gcs_path,
            expiry_seconds=settings.GCS_SCREENSHOT_URL_EXPIRY
        )

        return signed_url

    @classmethod
    def upload_screenshots_batch(
        cls,
        screenshot_paths: Dict[float, str],
        video_hash: str,
        max_workers: int = GCS_SCREENSHOT_WORKERS
    ) -> Dict[float, str]:
        """
        Batch upload screenshots to GCS in parallel and return signed URLs.

        Uses a bounded ThreadPoolExecutor to cap in-flight uploads, which
        keeps peak memory low and avoids the OOM SIGKILL we hit when uploading
        hundreds of screenshots sequentially on Cloud Run.

        Args:
            screenshot_paths: Dict mapping timestamp -> local file path
            video_hash: Video hash for organizing screenshots
            max_workers: Concurrent upload threads (default 16; I/O-bound work)

        Returns:
            Dict mapping timestamp -> signed URL (or None if upload failed)
        """
        bucket = cls._get_bucket()
        # Pre-warm credentials so worker threads don't race on lazy init
        cls._get_credentials()

        result: Dict[float, Optional[str]] = {}
        total = len(screenshot_paths)
        if total == 0:
            print("[GCS] Batch upload called with 0 screenshots")
            return result

        def upload_single(timestamp: float, local_path: str) -> Tuple[float, Optional[str]]:
            try:
                if not local_path or not os.path.exists(local_path):
                    return (timestamp, None)

                filename = f"{timestamp:.2f}.jpg"
                gcs_path = f"{settings.GCS_SCREENSHOTS_PREFIX}{video_hash}/{filename}"

                blob = bucket.blob(gcs_path)
                blob.upload_from_filename(local_path)

                signed_url = cls.generate_download_signed_url(
                    gcs_path,
                    expiry_seconds=settings.GCS_SCREENSHOT_URL_EXPIRY
                )
                return (timestamp, signed_url)
            except Exception as e:
                print(f"[GCS] Failed to upload screenshot at {timestamp}s: {e}")
                return (timestamp, None)

        start = time.monotonic()
        completed = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(upload_single, ts, path): ts
                for ts, path in screenshot_paths.items()
            }
            for future in concurrent.futures.as_completed(futures):
                ts, url = future.result()
                result[ts] = url
                completed += 1
                if completed % 50 == 0 or completed == total:
                    print(f"[GCS] Upload progress: {completed}/{total}", flush=True)

        elapsed = time.monotonic() - start
        uploaded_count = sum(1 for v in result.values() if v is not None)
        print(f"[GCS] Batch uploaded {uploaded_count}/{total} screenshots in {elapsed:.1f}s")

        return result

    @classmethod
    def upload_local_file(cls, local_path: str, gcs_path: str) -> bool:
        """
        Upload a local file to GCS.

        Args:
            local_path: Absolute path to the local file
            gcs_path: Destination path in GCS (e.g., "processed/abc123.mp4")

        Returns:
            True if uploaded successfully, False on error
        """
        try:
            bucket = cls._get_bucket()
            blob = bucket.blob(gcs_path)
            blob.upload_from_filename(local_path)
            size_mb = os.path.getsize(local_path) / (1024 * 1024)
            print(f"[GCS] Uploaded {local_path} -> {gcs_path} ({size_mb:.1f} MB)")
            return True
        except Exception as e:
            print(f"[GCS] Failed to upload {local_path} to {gcs_path}: {e}")
            return False

    @classmethod
    def extract_gcs_path_from_signed_url(cls, url: str) -> Optional[str]:
        """
        Extract the GCS object path from a signed URL.

        Example input:  https://storage.googleapis.com/ai-subs-uploads/screenshots/abc/1.23.jpg?X-Goog-...
        Example output: screenshots/abc/1.23.jpg
        """
        try:
            if 'storage.googleapis.com' not in url:
                return None
            base = url.split('?')[0]
            marker = f'/{settings.GCS_BUCKET_NAME}/'
            idx = base.find(marker)
            if idx >= 0:
                return base[idx + len(marker):]
            return None
        except Exception:
            return None

    @classmethod
    def screenshot_path_needing_refresh(cls, url, refresh_before: datetime) -> Optional[str]:
        """The GCS path of a signed screenshot URL that expires before ``refresh_before``.

        Returns None for URLs that aren't GCS URLs and for valid links that stay
        valid past ``refresh_before``. A GCS URL whose expiry can't be read is
        treated as expiring.
        """
        if not isinstance(url, str) or not url.startswith('https://storage.googleapis.com'):
            return None
        gcs_path = cls.extract_gcs_path_from_signed_url(url)
        if not gcs_path:
            return None
        try:
            query = parse_qs(urlsplit(url).query)
            issued = datetime.strptime(query['X-Goog-Date'][0], '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
            expires = issued + timedelta(seconds=min(int(query['X-Goog-Expires'][0]), 604800))
            if expires > refresh_before:
                return None
        except (KeyError, ValueError, OverflowError):
            pass
        return gcs_path

    @classmethod
    def sign_screenshot_paths(
        cls,
        paths,
        deadline: Optional[float] = None,
    ) -> "SignBatch":
        """Sign screenshot paths, at most SCREENSHOT_SIGN_CONCURRENCY at a time.

        Each distinct path is signed once. ``deadline`` is a ``time.monotonic()``
        value: signs not started by then are skipped and the batch is marked
        stopped. Failed paths are counted, never raised.
        """
        unique = list(dict.fromkeys(p for p in paths if p))
        batch = SignBatch()
        if not unique:
            return batch
        try:
            # Refresh the access token once instead of in every worker at the same time.
            cls._get_credentials()
        except Exception as e:
            logger.warning("[GCS] credential refresh before signing failed: %s", type(e).__name__)

        def sign(path):
            if deadline is not None and time.monotonic() >= deadline:
                return path, None, True
            try:
                return path, cls.generate_download_signed_url_resilient(
                    path,
                    expiry_seconds=settings.GCS_SCREENSHOT_URL_EXPIRY,
                    deadline=deadline,
                ), False
            except Exception as e:
                if deadline is not None and time.monotonic() >= deadline:
                    return path, None, True
                logger.warning("[GCS] Failed to sign screenshot %s: %s", path, type(e).__name__)
                return path, None, False

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(SCREENSHOT_SIGN_CONCURRENCY, len(unique)),
            thread_name_prefix="gcs-sign-batch",
        ) as pool:
            for path, url, skipped in pool.map(sign, unique):
                if url:
                    batch.signed[path] = url
                elif skipped:
                    batch.stopped = True
                else:
                    batch.failed += 1
        return batch

    @classmethod
    def refresh_screenshot_urls_in_segments(
        cls,
        segments: list,
        deadline: Optional[float] = None,
    ) -> Dict[str, str]:
        """
        Refresh screenshot URLs that expire within two days, in place.

        The two-day margin lets the daily refresh cron renew links before they
        expire, while reads reuse valid links without making IAM signing calls.
        URLs are signed in parallel (see sign_screenshot_paths); a URL whose
        sign failed or didn't start before ``deadline`` is left as it was.

        Returns:
            The changes as {old_url: new_url}; empty when nothing changed.
        """
        refresh_before = datetime.now(timezone.utc) + SCREENSHOT_URL_REFRESH_MARGIN
        stale = {}
        for seg in segments:
            if not isinstance(seg, dict):
                continue
            url = seg.get('screenshot_url')
            path = cls.screenshot_path_needing_refresh(url, refresh_before)
            if path:
                stale[url] = path
        if not stale:
            return {}
        batch = cls.sign_screenshot_paths(stale.values(), deadline=deadline)
        changes = {old: batch.signed[path] for old, path in stale.items() if path in batch.signed}
        for seg in segments:
            if isinstance(seg, dict) and seg.get('screenshot_url') in changes:
                seg['screenshot_url'] = changes[seg['screenshot_url']]
        return changes

    @classmethod
    def delete_file(cls, gcs_path: str) -> bool:
        """
        Delete a single file from GCS.

        Args:
            gcs_path: Path to the file in GCS (e.g., "uploads/uuid_filename.mp4")

        Returns:
            True if deleted successfully or the object is already absent.
        """
        try:
            bucket = cls._get_bucket()
            blob = bucket.blob(gcs_path)
            blob.delete()
            print(f"[GCS] Deleted {gcs_path}")
            return True
        except NotFound:
            print(f"[GCS] {gcs_path} was already deleted")
            return True
        except Exception:
            logger.exception("[GCS] Failed to delete %s", gcs_path)
            raise

    @classmethod
    def delete_folder(cls, prefix: str) -> int:
        """
        Delete all files with a given prefix (folder).

        Args:
            prefix: Path prefix to delete (e.g., "screenshots/abc123/")

        Returns:
            Count of files deleted
        """
        try:
            bucket = cls._get_bucket()
            deleted_count = 0

            # List all blobs with the prefix
            blobs = bucket.list_blobs(prefix=prefix)

            # Delete each blob
            for blob in blobs:
                try:
                    blob.delete()
                    deleted_count += 1
                except Exception as e:
                    print(f"[GCS] Failed to delete {blob.name}: {e}")

            if deleted_count > 0:
                print(f"[GCS] Deleted folder '{prefix}': {deleted_count} files removed")
            else:
                print(f"[GCS] No files found with prefix '{prefix}'")

            return deleted_count

        except Exception as e:
            print(f"[GCS] Failed to delete folder '{prefix}': {e}")
            return 0

    @classmethod
    def cleanup_old_uploads(cls, max_age_hours: int = 24) -> int:
        """
        Clean up old uploads that weren't processed.

        This is a backup to the lifecycle policy - called on app startup.

        Args:
            max_age_hours: Delete files older than this

        Returns:
            Number of files deleted
        """
        from datetime import datetime, timezone

        bucket = cls._get_bucket()
        deleted_count = 0
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)

        # List files in uploads/ prefix
        blobs = bucket.list_blobs(prefix=settings.GCS_UPLOAD_PREFIX)

        for blob in blobs:
            if blob.time_created and blob.time_created < cutoff_time:
                try:
                    blob.delete()
                    deleted_count += 1
                    print(f"[GCS] Cleaned up old upload: {blob.name}")
                except Exception as e:
                    print(f"[GCS] Failed to clean up {blob.name}: {e}")

        if deleted_count > 0:
            print(f"[GCS] Cleanup complete: deleted {deleted_count} old files")

        return deleted_count


# Singleton instance for easy import
gcs_service = GCSService


def maybe_refresh_segment_urls(
    result_json: Optional[dict],
    deadline: Optional[float] = None,
) -> Dict[str, str]:
    """Refresh GCS screenshot URLs in result_json.transcription.segments, in place.

    IAM-signed URLs cap at 7 days, so any cached URL older than that 403s. Call this
    on endpoints returning segments to repair expired or soon-expiring links;
    links with more than two days remaining are reused without signing.
    No-ops when GCS is disabled or there are no segments.

    Returns the changes as {old_url: new_url}; empty when nothing changed.
    """
    if not result_json or not settings.ENABLE_GCS_UPLOADS:
        return {}
    try:
        segments = (result_json.get('transcription') or {}).get('segments') or []
        if segments:
            return gcs_service.refresh_screenshot_urls_in_segments(segments, deadline=deadline)
    except Exception as e:
        logger.warning("[GCS] maybe_refresh_segment_urls failed: %s", type(e).__name__)
    return {}
