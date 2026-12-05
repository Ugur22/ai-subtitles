"""Question-time evidence for chat screenshots (ADR 0006, narrowing ADR 0004).

Per chat turn, a few of the selected frames go to the video's caption model on the owner's
saved key with one question each: does this frame show what the viewer asked for? Yes moves
a frame up, no removes it. When every frame checked comes back a definite no, chat says it
did not find the thing in the frames it checked. Budget left in the turn captions
uncaptioned candidates neutrally, stored and reused like ingest captions.

All calls are claimed first through claim_chat_vision_calls (migration 031), which scopes
the frames to the owner and enforces the per-turn, per-user and per-video budgets in SQL.
Anything that fails (no key, no claim, timeout) leaves the turn unchecked: today's ranking.
"""
import asyncio
import os
import time
from dataclasses import dataclass, field
from typing import Any, Optional

UNCHECKED = "unchecked"
CHECKED = "checked"
NOT_FOUND = "not_found_in_checked"

# The same maxima migration 031 clamps to; the SQL is what enforces them.
TURN_CALLS = 4
_CHECK_MAX_TOKENS = 64
_CAPTION_MAX_TOKENS = 250
_CAPTION_PROMPT = "Caption this frame."


@dataclass
class FrameCheck:
    status: str = UNCHECKED
    reason: Optional[str] = None
    planned: list = field(default_factory=list)
    answers: dict = field(default_factory=dict)
    checks: int = 0
    captions_stored: int = 0
    captions_claimed: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    elapsed_ms: float = 0.0

    def summary(self) -> dict:
        """Counts for the [visual-diag] line and the eval; no ids, URLs or question text."""
        return {
            "status": self.status,
            "reason": self.reason,
            "planned": len(self.planned),
            "yes": sum(1 for a in self.answers.values() if a is True),
            "no": sum(1 for a in self.answers.values() if a is False),
            "unclear": sum(1 for a in self.answers.values() if a is None),
            "checks": self.checks,
            "captions_claimed": self.captions_claimed,
            "captions_stored": self.captions_stored,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "elapsed_ms": round(self.elapsed_ms, 1),
        }


def frame_id(result: dict) -> Optional[str]:
    image_id = (result.get("metadata") or {}).get("image_embedding_id")
    return str(image_id) if image_id else None


def check_prompt(question: str) -> str:
    return (
        f'The viewer asked: "{question.strip()[:300]}"\n'
        "Does this frame show what the viewer asks to see? Answer yes or no."
    )


def verdict(planned: list[str], answers: dict) -> str:
    """not_found only when every planned frame got a definite no; a single unclear answer,
    a call that never happened or fewer than TURN_CALLS planned frames leave it checked."""
    if len(planned) < TURN_CALLS or any(answers.get(i) is not False for i in planned):
        return CHECKED
    return NOT_FOUND


def _caption_provider_name(video_hash: str, user_id: str) -> Optional[str]:
    from services.image_embedding_service import resolve_caption_provider
    from services.transcription_repository import transcription_repository

    job = transcription_repository.get_job(video_hash, user_id)
    if not job:
        # No completed job owned by the caller: no provider, so no key is ever loaded.
        return None
    return resolve_caption_provider(job.get("params"))


def _provider(provider_name: str, api_key: str) -> Any:
    import llm_providers

    factories = {
        "xai": llm_providers.GrokProvider,
        "openai": llm_providers.OpenAIProvider,
        "anthropic": llm_providers.AnthropicProvider,
    }
    # A new instance per turn: the HTTP helpers keep abort flags on it.
    provider = factories[provider_name]()
    provider.api_key = api_key
    return provider


def _claim(user_id: str, video_hash: str, check_ids: list[str], caption_ids: list[str]) -> list[dict]:
    from config import settings
    from services.supabase_service import supabase

    response = supabase().rpc("claim_chat_vision_calls", {
        "p_user_id": user_id,
        "target_video_hash": video_hash,
        "target_embedding_model": settings.TEXT_EMBEDDING_MODEL,
        "check_ids": check_ids,
        "caption_ids": caption_ids,
        "turn_limit": TURN_CALLS,
        "max_attempts": settings.CAPTION_MAX_ATTEMPTS,
        "lease_seconds": settings.CAPTION_CLAIM_LEASE_SECONDS,
    }).execute()
    return list(response.data or [])


def _release(user_id: str, video_hash: str, rows: list[dict]) -> None:
    from services.supabase_service import supabase

    by_claim: dict = {}
    for row in rows:
        by_claim.setdefault(row.get("frame_claimed_at"), []).append(str(row["image_id"]))
    for claimed_at, ids in by_claim.items():
        if not claimed_at:
            continue
        try:
            supabase().rpc("release_chat_caption_frames", {
                "p_user_id": user_id, "target_video_hash": video_hash,
                "image_ids": ids, "p_claimed_at": claimed_at,
            }).execute()
        except Exception as error:
            # The lease frees them after 10 minutes; they only lose one attempt.
            print(f"[frame-check] Releasing {len(ids)} unsent caption frames failed: {type(error).__name__}")


async def _materialize(row: dict, user_id: str, video_hash: str) -> Optional[str]:
    from services.media_storage import get_media_storage

    storage = get_media_storage()
    key = storage.parse_screenshot_key(row.get("frame_url") or "")
    if not key or not storage.is_owned_screenshot_key(key, user_id, video_hash, allow_legacy=False):
        return None
    return await asyncio.to_thread(storage.materialize_screenshot, key, user_id, video_hash, False)


def _unlink(path: Optional[str]) -> None:
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass


async def check_frames(
    video_hash: str,
    user_id: str,
    question: str,
    to_check: list[dict],
    to_caption: list[dict],
    timeout_seconds: float,
) -> FrameCheck:
    """Claims this turn's calls, asks the yes/no question about each frame in to_check and
    captions frames from to_caption with what the turn has left, within timeout_seconds."""
    from config import settings
    from llm_providers import CAPTION_SYSTEM_PROMPT, FRAME_CHECK_SYSTEM_PROMPT, parse_yes_no, vision_reply
    from services.chat.context import _run_in_executor
    from services.chat.providers import _get_saved_provider_key

    started = time.monotonic()
    outcome = FrameCheck(planned=[i for i in (frame_id(r) for r in to_check[:TURN_CALLS]) if i])
    deadline = started + max(0.5, timeout_seconds)

    def done(status: str = UNCHECKED, reason: Optional[str] = None) -> FrameCheck:
        outcome.status, outcome.reason = status, reason
        outcome.elapsed_ms = (time.monotonic() - started) * 1000.0
        return outcome

    if not settings.CHAT_FRAME_CHECK_ENABLED or not settings.ENABLE_VISION_CAPTIONS:
        return done(reason="disabled")
    if not user_id or not outcome.planned:
        return done(reason="nothing_to_check")
    try:
        provider_name = await _run_in_executor(_caption_provider_name, video_hash, user_id)
    except Exception as error:
        return done(reason=f"job_lookup_failed:{type(error).__name__}")
    if not provider_name:
        return done(reason="no_caption_provider")
    api_key = await _get_saved_provider_key(user_id, provider_name)
    if not api_key:
        return done(reason="no_saved_key")
    caption_ids = [i for i in (frame_id(r) for r in to_caption) if i and i not in outcome.planned]
    try:
        claimed = await _run_in_executor(_claim, user_id, video_hash, outcome.planned, caption_ids)
    except Exception as error:
        return done(reason=f"claim_failed:{type(error).__name__}")
    check_rows = [r for r in claimed if r.get("call_kind") == "check"]
    caption_rows = [r for r in claimed if r.get("call_kind") == "caption"]
    outcome.captions_claimed = len(caption_rows)
    sent: set = set()
    tasks: list = []
    try:
        if not check_rows:
            return done(reason="budget_exhausted")
        provider = _provider(provider_name, api_key)
        prompt = check_prompt(question)

        async def call(row: dict, system: str, text: str, max_tokens: int):
            path = None
            try:
                path = await _materialize(row, user_id, video_hash)
                remaining = deadline - time.monotonic()
                if not path or remaining <= 0.5:
                    return None
                sent.add(str(row["image_id"]))
                reply = await vision_reply(
                    provider, provider_name, path, system=system, prompt=text,
                    max_tokens=max_tokens, timeout_seconds=remaining,
                )
                outcome.input_tokens += reply.input_tokens
                outcome.output_tokens += reply.output_tokens
                return reply.text
            except Exception as error:
                print(f"[frame-check] Vision call failed: {type(error).__name__}")
                return None
            finally:
                _unlink(path)

        async def check(row: dict) -> None:
            text = await call(row, FRAME_CHECK_SYSTEM_PROMPT, prompt, _CHECK_MAX_TOKENS)
            outcome.answers[str(row["image_id"])] = parse_yes_no(text)

        async def caption(row: dict) -> None:
            from services.image_embedding_service import _looks_like_refusal, image_embedding_service

            text = await call(row, CAPTION_SYSTEM_PROMPT, _CAPTION_PROMPT, _CAPTION_MAX_TOKENS)
            if text and not _looks_like_refusal(text) and await image_embedding_service.store_caption(
                user_id, video_hash, str(row["image_id"]), text
            ):
                outcome.captions_stored += 1

        tasks = [asyncio.create_task(check(r)) for r in check_rows]
        tasks += [asyncio.create_task(caption(r)) for r in caption_rows]
        await asyncio.wait(tasks, timeout=max(0.0, deadline - time.monotonic()))
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        unsent = [r for r in caption_rows if str(r["image_id"]) not in sent]
        if unsent:
            try:
                await _run_in_executor(_release, user_id, video_hash, unsent)
            except Exception as error:
                print(f"[frame-check] Release failed: {type(error).__name__}")
    outcome.checks = len(check_rows)
    return done(verdict(outcome.planned, outcome.answers), None)
