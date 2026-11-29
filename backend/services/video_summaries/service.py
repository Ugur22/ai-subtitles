"""One request = at most one bounded summary step, paid with the user's own key.

The chat panel calls POST /api/video_summary/ when it opens and re-calls with backoff
while the status is "generating". Nothing runs outside the request (Cloud Run scales
to zero): each step takes a short lease, saves what finished and releases it.

Statuses:
  skipped     nothing to do and nothing spent (no saved key, provider without keys,
              or user-scoped reads unavailable); the panel stops polling.
  generating  more steps needed, a step is running in another tab, or a transient
              problem (rate limit, listing failure); poll again.
  ready       the tree is complete.
  failed      the claim's retry rules hold the row back for now.
"""
import asyncio
import hashlib
import hmac
import time
from typing import Any, Dict, Optional

from fastapi import Request

from config import settings
from services.chat.providers import (
    _classify_provider_error,
    _load_saved_provider_key,
    _stored_key_provider_name,
    llm_manager,
)
from services.video_summaries import generator, repository
from services.video_summaries.models import LISTING_TIMEOUT_SECONDS, cheap_model
from services.video_summaries.windows import build_scenes, fingerprint

# Under Netlify's proxy timeout (~26 s), counted from the handler's start; auth and the
# pre-checks run before that, so this leaves them a few seconds.
REQUEST_BUDGET_SECONDS = 18.0
# Fixed salt: key_version must not change when a server secret is rotated (that would
# look like every user changing their key and lift every retry limit at once).
_KEY_VERSION_SALT = b"ai-subs/video-summaries/key-version/v1"
# Errors where retrying soon may work: release the lease, don't count a failure.
TRANSIENT_ERRORS = {"llm_rate_limited", "llm_unavailable"}


def _status(status: str, tree: Optional[Dict[str, Any]] = None, scene_total: int = 0) -> Dict[str, Any]:
    tree = tree or {}
    return {
        "status": status,
        "scenes_done": generator.scenes_done(tree),
        "scenes_total": len(tree.get("scenes") or []) or scene_total,
    }


def key_version(user_id: str, api_key: str) -> str:
    """A stable id for "this user's saved key changed", not reversible to the key and not
    comparable across users."""
    message = f"{user_id}\0{api_key}".encode()
    return hmac.new(_KEY_VERSION_SALT, message, hashlib.sha256).hexdigest()[:16]


def _segments(transcription: Dict[str, Any]) -> list:
    return (transcription or {}).get("transcription", {}).get("segments", []) or []


async def run_step(
    request: Request,
    user_id: str,
    transcription: Dict[str, Any],
    video_hash: str,
    provider_name: Optional[str],
    *,
    started: Optional[float] = None,
) -> Dict[str, Any]:
    deadline = (started or time.monotonic()) + REQUEST_BUDGET_SECONDS
    if not settings.SUPABASE_ANON_KEY:
        return _status("skipped")

    provider_name = provider_name or llm_manager.default_provider
    catalog_provider = _stored_key_provider_name(provider_name)
    if not catalog_provider:
        return _status("skipped")
    try:
        api_key = await _load_saved_provider_key(user_id, provider_name)
    except Exception as e:
        print(f"[VideoSummaries] saved-key lookup failed: {type(e).__name__}")
        return _status("generating")
    if not api_key:
        return _status("skipped")

    segments = _segments(transcription)
    scenes = build_scenes(segments)
    try:
        default_model = llm_manager.get_provider(provider_name, api_key_override=api_key).model
        model = await asyncio.wait_for(
            cheap_model(catalog_provider, api_key, default_model),
            timeout=LISTING_TIMEOUT_SECONDS + 1,
        )
        provider = llm_manager.get_provider(provider_name, api_key_override=api_key, model_override=model)
    except Exception as e:
        # Claiming under a fallback model would look like a config change and reset the retry limits.
        print(f"[VideoSummaries] model selection failed, retry later: {type(e).__name__}")
        return _status("generating", scene_total=len(scenes))

    lease = await asyncio.to_thread(
        repository.claim,
        user_id, video_hash, fingerprint(segments), catalog_provider, model, key_version(user_id, api_key),
    )
    if not lease.token:
        return _status(lease.status or "generating", lease.summary, len(scenes))

    tree = generator.ensure_tree(lease.summary, len(scenes))
    try:
        result = await generator.run_step(provider, scenes, tree, deadline)
    except BaseException:
        # Cancelled (client went away) or a bug: give the lease back now, synchronously,
        # so the next poll can continue instead of waiting out the 90 s lease.
        try:
            repository.release(user_id, video_hash, lease.token)
        except Exception as release_error:
            print(f"[VideoSummaries] release after interruption failed: {type(release_error).__name__}")
        raise

    try:
        return await _finish_step(user_id, video_hash, lease.token, result, len(scenes))
    except Exception as e:
        # A failed save/fail RPC must not keep the lease for 90 s; the next poll retries.
        print(f"[VideoSummaries] finishing the step failed: {type(e).__name__}")
        await _release_quietly(user_id, video_hash, lease.token)
        return _status("generating", result.tree, len(scenes))
    except BaseException:
        # Cancelled while saving: awaiting again would re-raise, so release synchronously.
        try:
            repository.release(user_id, video_hash, lease.token)
        except Exception as release_error:
            print(f"[VideoSummaries] release after interruption failed: {type(release_error).__name__}")
        raise


async def _release_quietly(user_id: str, video_hash: str, token: str) -> None:
    try:
        await asyncio.to_thread(repository.release, user_id, video_hash, token)
    except Exception as e:
        print(f"[VideoSummaries] release failed: {type(e).__name__}")


async def _finish_step(user_id: str, video_hash: str, token: str, result, scene_total: int) -> Dict[str, Any]:
    tree = result.tree
    if result.progressed:
        saved = await asyncio.to_thread(repository.save_step, user_id, video_hash, token, tree, result.done)
        if not saved:
            return _status("generating", tree, scene_total)
        return _status("ready" if result.done else "generating", tree, scene_total)

    if result.errors:
        error = result.errors[0]
        code = _classify_provider_error(error)
        if code not in TRANSIENT_ERRORS:
            print(f"[VideoSummaries] step failed: {code} ({type(error).__name__})")
            # Code and type only: provider error text can echo part of the key.
            await asyncio.to_thread(repository.fail, user_id, video_hash, token, code, type(error).__name__)
            return _status("failed", tree, scene_total)

    # No progress, or only transient errors: give the lease back for the next poll.
    await asyncio.to_thread(repository.release, user_id, video_hash, token)
    return _status("generating", tree, scene_total)
