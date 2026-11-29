import asyncio
import hashlib
import time
from typing import Any, Dict, Optional

from fastapi import Request

from config import settings
from services.chat.providers import (
    _classify_provider_error,
    _load_saved_provider_key_or_raise,
    _stored_key_provider_name,
    llm_manager,
)
from services.video_summaries import generator, repository
from services.video_summaries.models import LISTING_TIMEOUT_SECONDS, cheap_model_or_raise
from services.video_summaries.windows import build_scenes, fingerprint

# Under Netlify's proxy timeout (~26 s)
REQUEST_BUDGET_SECONDS = 18.0
_KEY_VERSION_DOMAIN = b"ai-subs/video-summaries/key-version/v1"
TRANSIENT_ERRORS = {"llm_rate_limited", "llm_unavailable"}


def _status(status: str, tree: Optional[Dict[str, Any]] = None, scene_total: int = 0) -> Dict[str, Any]:
    tree = tree or {}
    return {
        "status": status,
        "scenes_done": generator.scenes_done(tree),
        "scenes_total": len(tree.get("scenes") or []) or scene_total,
    }


def key_version(user_id: str, api_key: str) -> str:
    message = b"\0".join((_KEY_VERSION_DOMAIN, user_id.encode(), api_key.encode()))
    return hashlib.sha256(message).hexdigest()[:16]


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
    monotonic_deadline = (started or time.monotonic()) + REQUEST_BUDGET_SECONDS
    if not settings.SUPABASE_ANON_KEY:
        return _status("skipped")

    provider_name = provider_name or llm_manager.default_provider
    catalog_provider = _stored_key_provider_name(provider_name)
    if not catalog_provider:
        return _status("skipped")
    try:
        api_key = await _load_saved_provider_key_or_raise(user_id, provider_name)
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
            cheap_model_or_raise(catalog_provider, api_key, default_model),
            timeout=LISTING_TIMEOUT_SECONDS + 1,
        )
        provider = llm_manager.get_provider(provider_name, api_key_override=api_key, model_override=model)
    except Exception as e:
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
        result = await generator.run_step(provider, scenes, tree, monotonic_deadline)
    except BaseException:
        _release_without_awaiting(user_id, video_hash, lease.token)
        raise

    try:
        return await _finish_step(user_id, video_hash, lease.token, result, len(scenes))
    except Exception as e:
        print(f"[VideoSummaries] finishing the step failed: {type(e).__name__}")
        await _release_quietly(user_id, video_hash, lease.token)
        return _status("generating", result.tree, len(scenes))
    except BaseException:
        _release_without_awaiting(user_id, video_hash, lease.token)
        raise


def _release_without_awaiting(user_id: str, video_hash: str, token: str) -> None:
    # Awaiting after a cancellation re-raises under anyio's level-triggered cancel scopes.
    future = asyncio.get_running_loop().run_in_executor(None, repository.release, user_id, video_hash, token)
    future.add_done_callback(_log_release_failure)


def _log_release_failure(future) -> None:
    if not future.cancelled() and future.exception() is not None:
        print(f"[VideoSummaries] release after interruption failed: {type(future.exception()).__name__}")


async def _release_quietly(user_id: str, video_hash: str, token: str) -> None:
    try:
        await asyncio.to_thread(repository.release, user_id, video_hash, token)
    except Exception as e:
        print(f"[VideoSummaries] release failed: {type(e).__name__}")


async def _finish_step(user_id: str, video_hash: str, token: str, result, scene_total: int) -> Dict[str, Any]:
    tree = result.tree
    if result.needs_save:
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

    await asyncio.to_thread(repository.release, user_id, video_hash, token)
    return _status("generating", tree, scene_total)
