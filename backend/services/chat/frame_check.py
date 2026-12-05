import asyncio
import os
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from services.chat.visual_diagnostics import _frame_id as frame_id

UNCHECKED = "unchecked"
CHECKED = "checked"
NOT_FOUND = "not_found_in_checked"
FAILED = "failed"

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
    calls_without_usage: int = 0
    usage_keys: set = field(default_factory=set)
    download_ms_max: float = 0.0
    vision_ms_max: float = 0.0
    elapsed_ms: float = 0.0
    calls: list = field(default_factory=list)

    def summary(self) -> dict:
        labels = Counter(label(a) for a in self.answers.values())
        return {
            "status": self.status,
            "reason": self.reason,
            "planned": len(self.planned),
            "yes": labels["yes"],
            "no": labels["no"],
            "unclear": labels["unclear"],
            "failed": self.checks - len(self.answers),
            "checks": self.checks,
            "calls_without_usage": self.calls_without_usage,
            "usage_keys": sorted(self.usage_keys),
            "download_ms_max": round(self.download_ms_max, 1),
            "vision_ms_max": round(self.vision_ms_max, 1),
            "captions_claimed": self.captions_claimed,
            "captions_stored": self.captions_stored,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "elapsed_ms": round(self.elapsed_ms, 1),
        }


def label(answer: Optional[bool]) -> str:
    return "yes" if answer is True else "no" if answer is False else "unclear"


def check_prompt(question: str) -> str:
    return (
        f'The viewer asked: "{question.strip()[:300]}"\n'
        "Does this frame show what the viewer asks to see? Answer yes or no."
    )


def verdict(planned: list[str], answers: dict) -> str:
    if len(planned) < TURN_CALLS or any(answers.get(i) is not False for i in planned):
        return CHECKED
    return NOT_FOUND


def _video_caption_settings(video_hash: str, user_id: str) -> tuple[Optional[str], bool]:
    from services.image_embedding_service import resolve_caption_provider
    from services.transcription_repository import transcription_repository

    params = transcription_repository.get_job_params(video_hash, user_id)
    if params is None:
        return None, False
    return resolve_caption_provider(params), params.get("caption_frames", True) is not False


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


async def _release(user_id: str, video_hash: str, rows: list[dict]) -> None:
    from services.image_embedding_service import ImageEmbeddingService
    from services.supabase_service import supabase

    try:
        client = supabase()
    except Exception as error:
        print(f"[frame-check] Release skipped: {type(error).__name__}")
        return
    by_claim: dict = {}
    for row in rows:
        by_claim.setdefault(row.get("frame_claimed_at"), []).append(str(row["image_id"]))
    for claimed_at, ids in by_claim.items():
        await ImageEmbeddingService._release_caption_claims(
            client, user_id, video_hash, ids, claimed_at, rpc="release_chat_caption_frames"
        )


async def _materialize(row: dict, user_id: str, video_hash: str) -> Optional[str]:
    from services.media_storage import get_media_storage

    storage = get_media_storage()
    key = storage.parse_screenshot_key(row.get("frame_url") or "")
    if not key or not storage.is_owned_screenshot_key(key, user_id, video_hash, allow_legacy=False):
        return None
    return await asyncio.to_thread(storage.materialize_screenshot, key, user_id, video_hash, False)


def _image_size(path: str) -> tuple:
    from PIL import Image

    try:
        with Image.open(path) as image:
            return image.size
    except Exception:
        return ()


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
    from config import settings
    import llm_providers
    from llm_providers import CAPTION_SYSTEM_PROMPT, parse_yes_no, vision_reply
    from services.chat.context import _run_in_executor
    from services.chat.providers import _get_saved_provider_key

    started = time.monotonic()
    outcome = FrameCheck(planned=[i for i in (frame_id(r) for r in to_check[:TURN_CALLS]) if i])
    starts = {frame_id(r): (r.get("metadata") or {}).get("start") for r in [*to_check, *to_caption]}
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
        provider_name, captions_on = await _run_in_executor(_video_caption_settings, video_hash, user_id)
    except Exception as error:
        return done(reason=f"job_lookup_failed:{type(error).__name__}")
    if not provider_name:
        return done(reason="no_caption_provider")
    api_key = await _get_saved_provider_key(user_id, provider_name)
    if not api_key:
        return done(reason="no_saved_key")
    caption_ids = [
        i for i in (frame_id(r) for r in to_caption) if i and i not in outcome.planned
    ] if captions_on else []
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
        from services.image_embedding_service import new_caption_provider

        provider = new_caption_provider(provider_name, api_key)
        prompt = check_prompt(question)

        async def call(row: dict, system: str, text: str, max_tokens: int):
            path = None
            record = {
                "image_id": str(row["image_id"]), "kind": row.get("call_kind"),
                "start": starts.get(str(row["image_id"])), "reference": row.get("frame_url"),
                "system": system, "prompt": text,
            }
            outcome.calls.append(record)
            try:
                step = time.monotonic()
                path = await _materialize(row, user_id, video_hash)
                record["download_ms"] = round((time.monotonic() - step) * 1000.0, 1)
                outcome.download_ms_max = max(outcome.download_ms_max, record["download_ms"])
                remaining = deadline - time.monotonic()
                if not path or remaining <= 0.5:
                    return None
                record["source_size"] = _image_size(path)
                sent.add(str(row["image_id"]))
                step = time.monotonic()
                reply = await vision_reply(
                    provider, provider_name, path, system=system, prompt=text,
                    max_tokens=max_tokens, timeout_seconds=remaining,
                )
                record.update(
                    vision_ms=round((time.monotonic() - step) * 1000.0, 1), reply=reply.text,
                    sent_size=reply.sent_size, sent_bytes=reply.sent_bytes,
                    input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
                )
                outcome.vision_ms_max = max(outcome.vision_ms_max, record["vision_ms"])
                outcome.input_tokens += reply.input_tokens
                outcome.output_tokens += reply.output_tokens
                outcome.usage_keys.update(reply.usage_keys)
                if reply.text is not None and not reply.input_tokens:
                    outcome.calls_without_usage += 1
                return reply.text
            except Exception as error:
                print(f"[frame-check] Vision call failed: {type(error).__name__}")
                return None
            finally:
                _unlink(path)

        async def check(row: dict) -> None:
            text = await call(row, llm_providers.FRAME_CHECK_SYSTEM_PROMPT, prompt, _CHECK_MAX_TOKENS)
            if text is not None:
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
        await asyncio.gather(*tasks, return_exceptions=True)
        unsent = [r for r in caption_rows if str(r["image_id"]) not in sent]
        if unsent:
            await _release(user_id, video_hash, unsent)
    outcome.checks = len(check_rows)
    if not outcome.answers:
        return done(FAILED, "no_answers")
    return done(verdict(outcome.planned, outcome.answers))
