"""
Job queue service for managing background transcription jobs in Supabase
"""
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from services.db_retry import with_db_retry
from services.supabase_service import supabase
from utils.structured_log import log_event
from utils.time_utils import parse_db_timestamp


# Configuration constants
GLOBAL_CONCURRENT_LIMIT = 3
STALE_THRESHOLD_SECONDS = 90
# A job left in 'pending' longer than this never had a worker pick it up — the
# dispatch failed or the worker crashed before claiming it. There is no other
# poller for pending jobs, so the stale-check recovers these too. Must be
# comfortably above worker cold-start + provisioning (~2-3 min observed).
PENDING_STALE_SECONDS = 600
MAX_RETRIES = 3
WORKER_TIMEOUT_ERROR_CODE = "worker_timeout"
# Set in SQL, not here; named so the job_failed events match the stored error_code.
MAX_CONTINUATIONS_ERROR_CODE = "max_continuations_reached"
FINALIZATION_EXHAUSTED_ERROR_CODE = "finalization_retries_exhausted"
WORKER_TIMEOUT_MESSAGE = (
    "Processing stopped because the worker ran out of time. "
    "Progress was saved; retrying continues from where it stopped."
)
# How many failed-by-timeout jobs one check-stale run looks at. More than one
# so a job deferred by its owner's concurrency limit does not block the rest.
TIMEOUT_RETRY_CANDIDATES = 5
WAITING_FOR_GPU_STAGE = "waiting_for_gpu"
CLAIM_OUTCOMES = ("claimed", "at_capacity", "not_pending")


class JobQueueError(Exception):
    """Expected queue rejection that can be mapped to a stable API response."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class JobQueueService:
    """Service for managing transcription jobs in Supabase queue"""

    @staticmethod
    def create_job(
        filename: str,
        gcs_path: str,
        file_size_bytes: int,
        video_hash: str,
        user_id: str = None,
        duration_seconds: int = None,
        monthly_limit_seconds: int = None,
        user_concurrent_limit: int = None,
        **params
    ) -> Dict:
        """
        Create a new transcription job.

        Checks:
        1. Global concurrent job limit (max 3 processing jobs)
        2. Deduplication by video hash (if video was already processed)

        Args:
            filename: Original filename
            gcs_path: Path in GCS bucket
            file_size_bytes: Size of the file in bytes
            video_hash: Hash of the video content for deduplication
            user_id: Optional user ID for job ownership (from authenticated user)
            **params: Additional parameters (num_speakers, min_speakers, max_speakers, language, force_language)

        Returns:
            Job record with job_id and access_token

        Raises:
            Exception: If concurrent limit reached or other errors
        """
        client = supabase()

        job_id = str(uuid.uuid4())
        access_token = str(uuid.uuid4())
        estimated_duration_seconds = JobQueueService.get_estimated_duration(file_size_bytes)

        try:
            response = client.rpc("create_job_secure", {
                "p_job_id": job_id,
                "p_access_token": access_token,
                "p_user_id": user_id,
                "p_filename": filename,
                "p_gcs_path": gcs_path,
                "p_file_size_bytes": file_size_bytes,
                "p_video_hash": video_hash,
                "p_duration_seconds": duration_seconds,
                "p_params": params,
                "p_estimated_duration_seconds": estimated_duration_seconds,
                "p_monthly_limit_seconds": monthly_limit_seconds,
                "p_user_concurrent_limit": user_concurrent_limit,
                "p_global_processing_limit": GLOBAL_CONCURRENT_LIMIT,
            }).execute()
        except Exception as exc:
            message = str(exc)
            for code in (
                "invalid_or_expired_upload_intent", "upload_intent_mismatch",
                "global_processing_limit_reached", "user_concurrent_limit_reached",
                "monthly_quota_exceeded", "invalid job identity",
            ):
                if code in message:
                    raise JobQueueError(code) from exc
            raise

        if not response.data or len(response.data) == 0:
            raise Exception("Failed to create job in database")

        result = response.data[0]
        result["cached"] = result.get("id") != job_id
        print(f"[JobQueue] Created job {job_id} for {filename} ({file_size_bytes / (1024*1024):.1f} MB)")
        return result

    @staticmethod
    def get_job_for_user(job_id: str, user_id: str) -> Optional[Dict]:
        client = supabase()
        response = client.table("jobs").select("*").eq("id", job_id).eq(
            "user_id", user_id
        ).limit(1).execute()
        return response.data[0] if response.data else None

    @staticmethod
    def claim_permanent_deletion(job_id: str, user_id: str) -> Optional[Dict]:
        """Atomically delete owned metadata and claim exclusive media cleanup."""
        response = supabase().rpc(
            "delete_job_permanent_secure",
            {"p_job_id": job_id, "p_user_id": user_id},
        ).execute()
        rows = response.data or []
        result = rows[0] if isinstance(rows, list) and rows else rows
        if not isinstance(result, dict):
            return None
        return result

    @staticmethod
    def process_media_delete_outbox(
        *,
        limit: int = 10,
        outbox_id: Optional[str] = None,
        storage=None,
    ) -> Dict[str, int]:
        """Process a bounded, idempotent batch of durable media deletions."""
        client = supabase()
        response = client.rpc(
            "claim_media_deletes",
            {"p_limit": max(1, min(limit, 100)), "p_outbox_id": outbox_id},
        ).execute()
        rows = response.data or []
        if storage is None:
            from services.media_storage import get_media_storage

            storage = get_media_storage()

        completed = 0
        pending = 0
        for row in rows:
            error = None
            try:
                if row["media_key"].endswith("/"):
                    error = JobQueueService._delete_screenshot_folder(
                        client, storage, row["media_key"]
                    )
                elif storage.delete_file(row["media_key"]) is not True:
                    error = "delete_file returned False"
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"

            client.rpc(
                "finish_media_delete",
                {"p_outbox_id": row["id"], "p_error": error},
            ).execute()
            if error is None:
                completed += 1
            else:
                pending += 1
                print(f"[JobQueue] Media cleanup remains pending for {row['id']}: {error}")

        return {"claimed": len(rows), "completed": completed, "pending": pending}

    @staticmethod
    def _delete_screenshot_folder(client, storage, media_key: str) -> Optional[str]:
        """Delete screenshots/{user_id}/{video_hash}/; return an error message or None."""
        parts = media_key.rstrip("/").split("/")
        if len(parts) != 3 or parts[0] != "screenshots":
            return f"not a screenshot folder: {media_key}"
        _, user_id, video_hash = parts
        # The user may have uploaded the same file again after the delete was
        # queued; that job now owns this folder.
        live = client.table("jobs").select("id").eq("user_id", user_id).eq(
            "video_hash", video_hash
        ).limit(1).execute()
        if live.data:
            print(f"[JobQueue] Kept {media_key}: a newer job uses the same file")
            return None
        if storage.delete_screenshots(user_id, video_hash) is not True:
            return "screenshots remain after delete"
        return None

    @staticmethod
    def drain_media_deletions_best_effort(
        *,
        storage=None,
        limit: int = 10,
        outbox_id: Optional[str] = None,
    ) -> Dict[str, int]:
        """Drain a bounded batch without making worker or app startup fail."""
        try:
            return JobQueueService.process_media_delete_outbox(
                limit=limit,
                outbox_id=outbox_id,
                storage=storage,
            )
        except Exception as exc:
            print(f"[JobQueue] Best-effort media cleanup deferred: {exc}")
            return {"claimed": 0, "completed": 0, "pending": 0}

    @staticmethod
    def get_job(job_id: str) -> Optional[Dict]:
        """
        Get a job by ID.

        Args:
            job_id: Job ID

        Returns:
            Job record or None if not found
        """
        client = supabase()
        response = client.table("jobs").select("*").eq("id", job_id).execute()

        if response.data and len(response.data) > 0:
            return response.data[0]
        return None

    @staticmethod
    def get_jobs_by_tokens(tokens: List[str], page: int = 1, per_page: int = 10) -> Dict:
        """
        Get jobs for given access tokens with pagination.

        Args:
            tokens: List of access tokens
            page: Page number (1-indexed)
            per_page: Number of jobs per page

        Returns:
            Dict with 'jobs', 'total', 'page', 'per_page', 'total_pages'
        """
        client = supabase()

        # Calculate offset
        offset = (page - 1) * per_page

        # Get total count
        count_response = client.table("jobs").select("id", count="exact").in_("access_token", tokens).execute()
        total = count_response.count if hasattr(count_response, 'count') else 0

        # Get paginated jobs
        response = (
            client.table("jobs")
            .select("*")
            .in_("access_token", tokens)
            .order("created_at", desc=True)
            .range(offset, offset + per_page - 1)
            .execute()
        )

        jobs = response.data if response.data else []
        total_pages = (total + per_page - 1) // per_page if total > 0 else 0

        return {
            "jobs": jobs,
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }

    @staticmethod
    def get_jobs_for_user_or_tokens(user_id: str, tokens: List[str] = None, page: int = 1, per_page: int = 10) -> Dict:
        """
        Get jobs matching a user_id OR any of the provided access tokens.

        Uses an OR filter so jobs are found regardless of whether user_id
        was set correctly at creation time.

        Args:
            user_id: User ID to filter by
            tokens: Optional list of access tokens
            page: Page number (1-indexed)
            per_page: Number of jobs per page

        Returns:
            Dict with 'jobs', 'total', 'page', 'per_page', 'total_pages'
        """
        client = supabase()
        offset = (page - 1) * per_page

        if tokens:
            # Build OR filter: user_id match OR access_token in list
            token_csv = ",".join(tokens)
            or_filter = f"user_id.eq.{user_id},access_token.in.({token_csv})"

            count_response = client.table("jobs").select("id", count="exact").or_(or_filter).execute()
            total = count_response.count if hasattr(count_response, 'count') else 0

            response = (
                client.table("jobs")
                .select("*")
                .or_(or_filter)
                .order("created_at", desc=True)
                .range(offset, offset + per_page - 1)
                .execute()
            )
        else:
            # Fallback to user_id only when no tokens provided
            count_response = client.table("jobs").select("id", count="exact").eq("user_id", user_id).execute()
            total = count_response.count if hasattr(count_response, 'count') else 0

            response = (
                client.table("jobs")
                .select("*")
                .eq("user_id", user_id)
                .order("created_at", desc=True)
                .range(offset, offset + per_page - 1)
                .execute()
            )

        jobs = response.data if response.data else []
        total_pages = (total + per_page - 1) // per_page if total > 0 else 0

        return {
            "jobs": jobs,
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }

    @staticmethod
    def get_jobs_for_user(user_id: str, page: int = 1, per_page: int = 10) -> Dict:
        """
        Get jobs belonging to a specific user with pagination.

        Args:
            user_id: User ID to filter by
            page: Page number (1-indexed)
            per_page: Number of jobs per page

        Returns:
            Dict with 'jobs', 'total', 'page', 'per_page', 'total_pages'
        """
        client = supabase()

        # Calculate offset
        offset = (page - 1) * per_page

        # Get total count for this user
        count_response = client.table("jobs").select("id", count="exact").eq("user_id", user_id).execute()
        total = count_response.count if hasattr(count_response, 'count') else 0

        # Get paginated jobs
        response = (
            client.table("jobs")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .range(offset, offset + per_page - 1)
            .execute()
        )

        jobs = response.data if response.data else []
        total_pages = (total + per_page - 1) // per_page if total > 0 else 0

        return {
            "jobs": jobs,
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }

    @staticmethod
    def verify_access(job_id: str, token: str) -> bool:
        """
        Verify that a token has access to a job.

        Args:
            job_id: Job ID
            token: Access token

        Returns:
            True if token is valid for this job. A job without an owner is no
            access for every caller, so its token is never valid.
        """
        client = supabase()
        response = (
            client.table("jobs").select("id")
            .eq("id", job_id).eq("access_token", token)
            .not_.is_("user_id", "null")
            .execute()
        )

        return response.data and len(response.data) > 0

    @staticmethod
    def update_heartbeat(job_id: str) -> bool:
        """
        Update the last_seen timestamp for a job (heartbeat).

        Args:
            job_id: Job ID

        Returns:
            True if successful
        """
        client = supabase()

        try:
            response = client.table("jobs").update({
                "last_seen": datetime.utcnow().isoformat(),
                "updated_at": datetime.utcnow().isoformat(),
            }).eq("id", job_id).execute()

            return response.data and len(response.data) > 0
        except Exception as e:
            print(f"[JobQueue] Failed to update heartbeat for {job_id}: {e}")
            return False

    @staticmethod
    def update_progress(job_id: str, progress: int, stage: str, message: str = "") -> bool:
        """
        Update job progress.

        Args:
            job_id: Job ID
            progress: Progress percentage (0-100)
            stage: Current stage name
            message: Optional status message

        Returns:
            True if successful
        """
        client = supabase()

        try:
            response = client.table("jobs").update({
                "progress": progress,
                "stage": stage,
                "message": message,
                "updated_at": datetime.utcnow().isoformat(),
                "last_seen": datetime.utcnow().isoformat(),
            }).eq("id", job_id).execute()

            return response.data and len(response.data) > 0
        except Exception as e:
            print(f"[JobQueue] Failed to update progress for {job_id}: {e}")
            return False

    @staticmethod
    def claim_for_processing(job_id: str) -> str:
        """
        Move a pending job to processing.

        Returns 'claimed', 'at_capacity' (every GPU slot is taken; the job is
        still pending) or 'not_pending'.
        """
        response = supabase().rpc("claim_job_with_outcome", {
            "p_job_id": job_id,
            "p_global_processing_limit": GLOBAL_CONCURRENT_LIMIT,
        }).execute()
        outcome = response.data if response.data in CLAIM_OUTCOMES else "not_pending"
        if outcome == "claimed":
            print(f"[JobQueue] Marked job {job_id} as processing")
        return outcome

    @staticmethod
    def dispatch_waiting_for_gpu_job() -> Optional[str]:
        response = supabase().rpc("claim_waiting_for_gpu_job", {
            "p_global_processing_limit": GLOBAL_CONCURRENT_LIMIT,
        }).execute()
        job_id = response.data
        if not job_id:
            return None
        try:
            if JobQueueService.trigger_worker_job(job_id):
                print(f"[JobQueue] Dispatched job {job_id} to a free GPU slot")
        except Exception as dispatch_error:
            print(f"[JobQueue] Dispatch of waiting job {job_id} failed: {dispatch_error}")
        return job_id

    @staticmethod
    def mark_completed(
        job_id: str,
        video_hash: str,
        result_json: Dict,
        result_srt: str,
        result_vtt: str,
        video_duration_seconds: Optional[int] = None,
        gpu_seconds: Optional[float] = None,
        gcs_path: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> bool:
        """
        Mark a job as completed with results.

        Args:
            job_id: Job ID
            video_hash: Final video hash
            result_json: Full transcription result as JSON
            result_srt: SRT format subtitles
            result_vtt: VTT format subtitles
            video_duration_seconds: Length of the source media (for quota)
            gpu_seconds: Wall-clock processing time on the GPU instance (for cost accounting)
            gcs_path: Final GCS path of the video (e.g. processed/...) so the
                jobs.gcs_path column matches result_json after a move_to_processed.

        Returns:
            True if successful
        """
        client = supabase()

        if not user_id:
            return False
        try:
            response = client.rpc("settle_completed_job", {
                "p_job_id": job_id, "p_user_id": user_id,
                "p_video_hash": video_hash, "p_result_json": result_json,
                "p_result_srt": result_srt, "p_result_vtt": result_vtt,
                "p_video_duration_seconds": video_duration_seconds,
                "p_gpu_seconds": gpu_seconds, "p_gcs_path": gcs_path,
            }).execute()
            success = response.data is True
            if success:
                print(f"[JobQueue] Marked job {job_id} as completed")
            return success
        except Exception as e:
            print(f"[JobQueue] Failed to mark job {job_id} as completed: {e}")
            return False

    @staticmethod
    def begin_finalization(
        job_id: str,
        user_id: str,
        video_hash: str,
        result_json: Dict,
        result_srt: str,
        result_vtt: str,
        video_duration_seconds: int,
        gpu_seconds: float,
        final_media_key: str,
    ) -> bool:
        # Safe to repeat: the SQL returns TRUE when the job is already
        # 'finalizing' with this media key and hash.
        response = with_db_retry(lambda: supabase().rpc("begin_job_finalization", {
            "p_job_id": job_id,
            "p_user_id": user_id,
            "p_video_hash": video_hash,
            "p_result_json": result_json,
            "p_result_srt": result_srt,
            "p_result_vtt": result_vtt,
            "p_video_duration_seconds": video_duration_seconds,
            "p_gpu_seconds": gpu_seconds,
            "p_final_media_key": final_media_key,
        }).execute(), label="begin_job_finalization")
        return response.data is True

    @staticmethod
    def settle_finalization(job_id: str, user_id: str) -> bool:
        # Safe to repeat: the SQL returns TRUE when the job is already 'completed'.
        response = with_db_retry(lambda: supabase().rpc("settle_finalizing_job", {
            "p_job_id": job_id,
            "p_user_id": user_id,
        }).execute(), label="settle_finalizing_job")
        return response.data is True

    @staticmethod
    def _user_tier(job_id: str) -> str:
        """Plan of the job's owner for failure metrics: 'admin', the subscription plan, or 'unknown'."""
        try:
            client = supabase()
            job = client.table("jobs").select("user_id").eq("id", job_id).limit(1).execute().data
            user_id = job[0].get("user_id") if job else None
            if not user_id:
                return "unknown"
            profile = (
                client.table("user_profiles")
                .select("is_admin,subscription_plan")
                .eq("id", user_id).limit(1).execute()
            ).data
            if not profile:
                return "unknown"
            if profile[0].get("is_admin"):
                return "admin"
            return profile[0].get("subscription_plan") or "free"
        except Exception:
            return "unknown"

    @staticmethod
    def _emit_job_failed(job_id: str, error_code: Optional[str]) -> None:
        """One JSON line per job that ends as failed; the job_failed log metric and alert count these."""
        try:
            log_event(
                "job_failed",
                severity="WARNING",
                job_id=job_id,
                error_code=error_code or "unknown",
                user_tier=JobQueueService._user_tier(job_id),
            )
        except Exception as error:
            # A metrics line must never turn a recorded failure into a crash.
            print(f"[JobQueue] Could not log job_failed for {job_id}: {error}")

    @staticmethod
    def mark_failed(job_id: str, error_message: str, error_code: str = "processing_error") -> bool:
        """
        Mark a job as failed with error details.

        Args:
            job_id: Job ID
            error_message: User-friendly error message
            error_code: Error code for categorization

        Returns:
            True if successful
        """
        client = supabase()

        try:
            response = client.rpc("fail_job_secure", {
                "p_job_id": job_id,
                "p_error_message": error_message,
                "p_error_code": error_code,
            }).execute()
            success = response.data is True
            if success:
                print(f"[JobQueue] Marked job {job_id} as failed: {error_message}")
                JobQueueService._emit_job_failed(job_id, error_code)
            return success
        except Exception as e:
            print(f"[JobQueue] Failed to mark job {job_id} as failed: {e}")
            return False

    @staticmethod
    def mark_worker_timeout(job_id: str) -> bool:
        """
        Fail a job that is still processing with error_code 'worker_timeout'.

        Returns False (and changes nothing) when the job is no longer
        'processing': cancelled by the user, already handed over to a
        continuation, or finished.
        """
        try:
            response = supabase().rpc("timeout_job_secure", {
                "p_job_id": job_id,
                "p_error_message": WORKER_TIMEOUT_MESSAGE,
            }).execute()
            marked = response.data is True
            if marked:
                print(f"[JobQueue] Marked job {job_id} as failed: worker_timeout")
                JobQueueService._emit_job_failed(job_id, WORKER_TIMEOUT_ERROR_CODE)
            return marked
        except Exception as e:
            print(f"[JobQueue] Failed to mark job {job_id} as timed out: {e}")
            return False

    @staticmethod
    def auto_retry_worker_timeout() -> Optional[str]:
        """
        Give one job that failed with 'worker_timeout' its single automatic retry.

        The claim is an atomic compare-and-set in auto_retry_timed_out_job, so
        concurrent check-stale runs cannot both dispatch the same job. The
        retried execution resumes from the per-chunk cache.

        Returns the job ID that was re-dispatched, or None.
        """
        from middleware.quota import _get_plan_limits

        client = supabase()
        candidates = (
            client.table("jobs")
            .select("id,user_id")
            .eq("status", "failed")
            .eq("error_code", WORKER_TIMEOUT_ERROR_CODE)
            .lt("timeout_auto_retries", 1)
            .lt("retry_count", MAX_RETRIES)
            .order("failed_at", desc=False)
            .limit(TIMEOUT_RETRY_CANDIDATES)
            .execute()
        ).data or []

        for candidate in candidates:
            job_id, user_id = candidate["id"], candidate.get("user_id")
            if not user_id:
                continue
            profile = (
                client.table("user_profiles")
                .select("id,is_admin,subscription_plan")
                .eq("id", user_id).limit(1).execute()
            ).data
            if not profile:
                continue
            claimed = client.rpc("auto_retry_timed_out_job", {
                "p_job_id": job_id,
                "p_user_id": user_id,
                "p_max_retries": MAX_RETRIES,
                "p_user_concurrent_limit": _get_plan_limits(profile[0])["max_concurrent_jobs"],
            }).execute().data is True
            if not claimed:
                continue

            try:
                JobQueueService.trigger_worker_job(job_id)
            except Exception as dispatch_error:
                JobQueueService.mark_failed(job_id, "Failed to dispatch worker job", "dispatch_error")
                print(f"[JobQueue] Timeout retry dispatch failed for {job_id}: {dispatch_error}")
            else:
                print(f"[JobQueue] Auto-retried timed-out job {job_id} (resumes from checkpoints)")
            return job_id
        return None

    @staticmethod
    def request_continuation(job_id: str, gpu_seconds: float, max_continuations: int) -> str:
        """
        Hand a checkpointed job back to the queue for the next worker execution.

        Returns 'continue' (job is pending again, dispatch it), 'exhausted' (the
        continuation cap was hit and the job is now failed), or 'not_processing'
        (the job was cancelled or finished elsewhere; nothing to do).
        """
        calls = 0

        def requeue():
            nonlocal calls
            calls += 1
            return supabase().rpc("requeue_job_for_continuation", {
                "p_job_id": job_id,
                "p_max_continuations": max_continuations,
                "p_gpu_seconds": gpu_seconds,
            }).execute()

        response = with_db_retry(requeue, label="requeue_job_for_continuation")
        outcome = response.data if isinstance(response.data, str) else "not_processing"
        if outcome == "not_processing" and calls > 1:
            # The first attempt may have requeued the job before its connection
            # dropped; the repeat then finds it no longer 'processing'.
            job = JobQueueService.get_job(job_id)
            if job and job.get("status") == "pending" and job.get("stage") == "continuing":
                outcome = "continue"
        print(f"[JobQueue] Continuation request for job {job_id}: {outcome}")
        if outcome == "exhausted":
            # requeue_job_for_continuation failed the job in SQL (migration 018).
            JobQueueService._emit_job_failed(job_id, MAX_CONTINUATIONS_ERROR_CODE)
        return outcome

    @staticmethod
    def cancel_job(job_id: str, user_id: Optional[str] = None) -> bool:
        """
        Cancel a pending or processing job.

        Args:
            job_id: Job ID

        Returns:
            True if successful

        Raises:
            Exception: If job is not in a cancellable state
        """
        client = supabase()

        # Verify job is in a cancellable state
        job = JobQueueService.get_job_for_user(job_id, user_id) if user_id else JobQueueService.get_job(job_id)
        if not job:
            raise Exception(f"Job {job_id} not found")

        if job["status"] not in ("pending", "processing"):
            raise Exception(f"Can only cancel pending or processing jobs. Job {job_id} status: {job['status']}")

        owner_id = user_id or job.get("user_id")
        if not owner_id:
            return False
        response = client.rpc("cancel_job_secure", {
            "p_job_id": job_id,
            "p_user_id": owner_id,
        }).execute()
        success = response.data is True
        if success:
            print(f"[JobQueue] Cancelled job {job_id}")
        return success

    @staticmethod
    def retry_job(job_id: str, user_id: str) -> Dict:
        """
        Retry a failed job with the same settings.

        Creates a new job with the same parameters and increments retry count.

        Args:
            job_id: ID of the failed job to retry

        Returns:
            New job record

        Raises:
            Exception: If job is not in failed state or max retries reached
        """
        client = supabase()
        profile_response = client.table("user_profiles").select(
            "id,is_admin,subscription_plan"
        ).eq("id", user_id).single().execute()
        if not profile_response.data:
            raise JobQueueError("owner_profile_unavailable")

        from middleware.quota import _get_plan_limits
        limits = _get_plan_limits(profile_response.data)
        try:
            response = client.rpc("retry_job_secure", {
                "p_job_id": job_id,
                "p_user_id": user_id,
                "p_max_retries": MAX_RETRIES,
                "p_user_concurrent_limit": limits["max_concurrent_jobs"],
            }).execute()
        except Exception as exc:
            message = str(exc)
            for code in (
                "job_not_found", "job_not_retryable", "max_retries_reached",
                "user_concurrent_limit_reached", "retry_compare_and_set_failed",
                "finalization_cleanup_pending",
            ):
                if code in message:
                    raise JobQueueError(code) from exc
            raise
        if not response.data:
            raise JobQueueError("retry_compare_and_set_failed")
        retried_job = response.data[0]
        print(f"[JobQueue] Retried job {job_id}")
        return retried_job

    @staticmethod
    def check_and_recover_stale_jobs() -> Optional[str]:
        """
        Find and recover ONE stuck job, then re-dispatch it (or fail it if retries
        are exhausted). Rate-limited to one job per call.

        Checked in this order:
          1. status='finalizing' with no heartbeat for STALE_THRESHOLD_SECONDS.
          2. status='failed' with error_code 'worker_timeout' that has not had
             its one automatic retry yet (the worker hit the task timeout).
          3. status='processing' with no heartbeat for STALE_THRESHOLD_SECONDS —
             the worker crashed mid-job.
          4. status='pending', stage WAITING_FOR_GPU_STAGE, once a GPU slot is
             free. retry_count is not touched.
          5. Any other status='pending' older than PENDING_STALE_SECONDS — the
             worker never started (dispatch failed, or the container crashed
             before claiming the job). There is no other poller for pending
             jobs, so without this they would sit stranded forever.

        Recovery re-dispatches the worker (recovery used to only flip the status
        back to 'pending', which left the job stranded since nothing re-triggers
        pending jobs). After MAX_RETRIES the job is marked failed so the user sees
        an error and a Retry option instead of an eternal spinner.

        Returns:
            Job ID of the job acted on, or None if nothing was stuck
        """
        client = supabase()
        now = datetime.utcnow()

        # Finalization recovery is claimed atomically so concurrent scheduler
        # calls cannot double-dispatch or increment retries twice.
        finalizing_threshold = now - timedelta(seconds=STALE_THRESHOLD_SECONDS)
        finalizing_response = client.rpc("claim_stale_finalizing_job", {
            "p_cutoff": finalizing_threshold.isoformat(),
            "p_max_retries": MAX_RETRIES,
        }).execute()
        finalizing_rows = finalizing_response.data or []
        if finalizing_rows:
            recovery = finalizing_rows[0]
            job_id = recovery["job_id"]
            if recovery.get("action") == "redispatch":
                try:
                    JobQueueService.trigger_worker_job(job_id)
                except Exception as dispatch_error:
                    print(
                        f"[JobQueue] Finalization redispatch failed for {job_id}: "
                        f"{dispatch_error}"
                    )
                else:
                    print(f"[JobQueue] Re-dispatched stale finalizing job {job_id}")
            else:
                print(
                    f"[JobQueue] Finalization retries exhausted for {job_id}; "
                    "job is available for manual retry"
                )
                # claim_stale_finalizing_job failed the job in SQL (migration 008).
                JobQueueService._emit_job_failed(job_id, FINALIZATION_EXHAUSTED_ERROR_CODE)
            return job_id

        # A worker that hit the task timeout marked its job failed/worker_timeout.
        timed_out_job_id = JobQueueService.auto_retry_worker_timeout()
        if timed_out_job_id:
            return timed_out_job_id

        # 1. Stale processing jobs (crashed mid-job)
        proc_threshold = now - timedelta(seconds=STALE_THRESHOLD_SECONDS)
        response = (
            client.table("jobs")
            .select("*")
            .eq("status", "processing")
            .lt("last_seen", proc_threshold.isoformat())
            .order("last_seen", desc=False)  # Oldest first
            .limit(1)
            .execute()
        )
        stuck_job = response.data[0] if response.data else None
        reason = "stale processing"

        # 2. Otherwise, pending jobs a worker never picked up
        if not stuck_job:
            waiting_job_id = JobQueueService.dispatch_waiting_for_gpu_job()
            if waiting_job_id:
                return waiting_job_id
            pending_threshold = now - timedelta(seconds=PENDING_STALE_SECONDS)
            response = (
                client.table("jobs")
                .select("*")
                .eq("status", "pending")
                .or_(f"stage.is.null,stage.neq.{WAITING_FOR_GPU_STAGE}")
                .lt("last_seen", pending_threshold.isoformat())
                .order("last_seen", desc=False)  # Oldest first
                .limit(1)
                .execute()
            )
            stuck_job = response.data[0] if response.data else None
            reason = "stuck pending"

        if not stuck_job:
            return None

        job_id = stuck_job["id"]
        retry_count = stuck_job.get("retry_count", 0) or 0

        # Give up after MAX_RETRIES so a permanently-broken worker can't crash-loop.
        if retry_count >= MAX_RETRIES:
            JobQueueService.mark_failed(
                job_id,
                f"Worker failed to start after {MAX_RETRIES} attempts. Please retry.",
                "startup_error",
            )
            print(f"[JobQueue] Job {job_id} exhausted retries ({reason}); marked failed")
            return job_id

        # Reset to pending, bump the retry counter, refresh the heartbeat so we
        # don't re-trigger before the worker has a chance to boot, then re-dispatch.
        # Conditional on the state that was read, so a concurrent check-stale run
        # (or a job that finished meanwhile) cannot lead to a second dispatch.
        recovery_values = {
            "status": "pending",
            "message": f"Recovered ({reason}) - retrying (attempt {retry_count + 1}/{MAX_RETRIES})",
            "retry_count": retry_count + 1,
            "updated_at": now.isoformat(),
            "last_seen": now.isoformat(),
        }
        if stuck_job["status"] != "pending":
            recovery_values["stage"] = "queued"
        recovery = client.table("jobs").update(recovery_values).eq(
            "id", job_id
        ).eq("status", stuck_job["status"])
        raw_retry_count = stuck_job.get("retry_count")
        recovery = (
            recovery.is_("retry_count", "null") if raw_retry_count is None
            else recovery.eq("retry_count", raw_retry_count)
        )
        if not recovery.execute().data:
            print(f"[JobQueue] {reason} job {job_id} changed before recovery; skipping dispatch")
            return None

        try:
            JobQueueService.trigger_worker_job(job_id)
        except Exception as dispatch_error:
            JobQueueService.mark_failed(job_id, "Failed to dispatch worker job", "dispatch_error")
            print(
                f"[JobQueue] Re-dispatch failed for {reason} job {job_id}; "
                f"marked failed: {dispatch_error}"
            )
        else:
            print(
                f"[JobQueue] Recovered {reason} job {job_id} "
                f"(attempt {retry_count + 1}/{MAX_RETRIES}, re-dispatched; "
                f"last seen: {stuck_job['last_seen']})"
            )
        return job_id

    @staticmethod
    def get_estimated_duration(file_size_bytes: int) -> int:
        """
        Estimate processing duration based on file size and historical data.

        Uses historical job data to calculate average processing time per MB,
        then applies that to the current file size.

        Args:
            file_size_bytes: File size in bytes

        Returns:
            Estimated duration in seconds
        """
        client = supabase()

        try:
            # Get completed jobs from the last 30 days with processing time
            thirty_days_ago = (datetime.utcnow() - timedelta(days=30)).isoformat()

            response = (
                client.table("jobs")
                .select("file_size_bytes, started_at, completed_at")
                .eq("status", "completed")
                .gte("completed_at", thirty_days_ago)
                .not_.is_("started_at", "null")
                .not_.is_("completed_at", "null")
                .execute()
            )

            if response.data and len(response.data) > 0:
                # Calculate average processing time per MB
                total_seconds = 0
                total_mb = 0

                for job in response.data:
                    try:
                        started = parse_db_timestamp(job["started_at"])
                        completed = parse_db_timestamp(job["completed_at"])
                        duration = (completed - started).total_seconds()

                        file_mb = job["file_size_bytes"] / (1024 * 1024)

                        if duration > 0 and file_mb > 0:
                            total_seconds += duration
                            total_mb += file_mb
                    except Exception as e:
                        print(f"[JobQueue] Error parsing job times: {e}")
                        continue

                if total_mb > 0:
                    # Calculate seconds per MB
                    seconds_per_mb = total_seconds / total_mb
                    current_mb = file_size_bytes / (1024 * 1024)
                    estimated = int(seconds_per_mb * current_mb)

                    print(f"[JobQueue] Estimated duration: {estimated}s ({seconds_per_mb:.1f}s/MB * {current_mb:.1f}MB)")
                    return estimated

        except Exception as e:
            print(f"[JobQueue] Error calculating estimated duration: {e}")

        # Fallback: Use a conservative estimate (60 seconds per MB)
        file_mb = file_size_bytes / (1024 * 1024)
        estimated = int(file_mb * 60)
        print(f"[JobQueue] Using fallback estimate: {estimated}s (60s/MB * {file_mb:.1f}MB)")
        return estimated

    @staticmethod
    def trigger_worker_job(job_id: str) -> bool:
        """
        Dispatch via the backend selected by explicit runtime mode.

        Returns False without dispatching when every GPU slot is taken: the job
        is then parked as WAITING_FOR_GPU_STAGE for check-stale.
        """
        from services.job_dispatcher import get_job_dispatcher

        try:
            parked = supabase().rpc("park_job_if_no_gpu_slot", {
                "p_job_id": job_id,
                "p_global_processing_limit": GLOBAL_CONCURRENT_LIMIT,
            }).execute().data is True
        except Exception as error:
            # The worker's claim enforces the limit too, so dispatching is safe.
            print(f"[JobQueue] GPU slot check failed for {job_id}, dispatching anyway: {error}")
            parked = False
        if parked:
            print(f"[JobQueue] No free GPU slot for {job_id}; parked without starting a worker")
            return False
        get_job_dispatcher().dispatch(job_id)
        return True

    @staticmethod
    def cleanup_old_jobs() -> int:
        """
        Delete jobs older than 7 days.

        This helps maintain database size and remove stale data.
        Only deletes jobs that are completed, failed, or cancelled.

        Returns:
            Number of jobs deleted
        """
        client = supabase()

        try:
            # Calculate cutoff date (7 days ago)
            cutoff = (datetime.utcnow() - timedelta(days=7)).isoformat()

            # Delete old jobs (only completed/failed/cancelled)
            response = (
                client.table("jobs")
                .delete()
                .in_("status", ["completed", "failed", "cancelled"])
                .lt("created_at", cutoff)
                .execute()
            )

            deleted_count = len(response.data) if response.data else 0
            if deleted_count > 0:
                print(f"[JobQueue] Cleaned up {deleted_count} old jobs")

            return deleted_count

        except Exception as e:
            print(f"[JobQueue] Error cleaning up old jobs: {e}")
            return 0
