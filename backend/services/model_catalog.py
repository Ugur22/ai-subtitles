"""Fetch the chat models a provider currently offers, so model IDs are not hardcoded."""

import hashlib
import time
from typing import Dict, List, Literal, Optional, Tuple

import httpx

from config import settings
from services.provider_http import provider_error_detail

CACHE_TTL_SECONDS = 300
FAILURE_TTL_SECONDS = 60

ReasoningEffort = Literal["low", "medium", "high", "xhigh"]
PlannerMode = Literal["auto", "same", "custom"]


def reasoning_effort_options(provider: str, model: str) -> List[ReasoningEffort]:
    # Only advertise documented model capabilities; newer IDs need verification.
    if provider not in {"grok", "xai"}:
        return []
    if model in {"grok-4.6", "grok-4.7"}:
        return ["low", "medium", "high", "xhigh"]
    if model == "grok-4.5":
        return ["low", "medium", "high"]
    return []


def select_fast_planner_model(
    provider: str,
    answer_model: Optional[str],
    available_models: Optional[List[str]] = None,
) -> Tuple[Optional[str], Optional[ReasoningEffort]]:
    """Choose a faster, cheaper sibling model on the same provider for agentic planning.

    Returns ``(model_id, reasoning_effort)``. Falls back to ``(answer_model, None)``
    when the provider is already fast/local or no safer sibling is found.
    """
    normalized = (provider or "").lower()
    if normalized == "grok":
        normalized = "xai"
    models = available_models or []
    lowered_answer = (answer_model or "").lower()

    if normalized == "xai":
        if "fast" not in lowered_answer and "mini" not in lowered_answer:
            # Prefer a non-reasoning fast Grok model if listed, else any fast/mini Grok.
            fast_non_reasoning = sorted(
                (m for m in models if "fast" in m.lower() and "non-reasoning" in m.lower()),
                reverse=True,
            )
            if fast_non_reasoning:
                return fast_non_reasoning[0], None
            fast_models = sorted(
                (m for m in models if "fast" in m.lower() or "mini" in m.lower()),
                reverse=True,
            )
            if fast_models:
                return fast_models[0], None
        if answer_model and reasoning_effort_options("xai", answer_model):
            return answer_model, "low"
        return answer_model, None

    if normalized == "anthropic":
        if "haiku" in lowered_answer:
            return answer_model, None
        haikus = sorted(
            (m for m in models if "haiku" in m.lower()),
            reverse=True,
        )
        if haikus:
            return haikus[0], None
        return answer_model, None

    if normalized == "openai":
        if "mini" in lowered_answer or "nano" in lowered_answer:
            return answer_model, None
        for preferred in ("gpt-4.1-mini", "gpt-4o-mini", "gpt-5-mini"):
            if preferred in models:
                return preferred, None
        minis = sorted(
            (m for m in models if m.lower().startswith("gpt-") and "mini" in m.lower()),
            reverse=True,
        )
        if minis:
            return minis[0], None
        return answer_model, None

    if normalized == "deepseek":
        if "reasoner" in lowered_answer:
            if not models or "deepseek-chat" in models:
                return "deepseek-chat", None
        return answer_model, None

    # Groq and Ollama are already fast/local.
    return answer_model, None

# Key-level errors: another endpoint with the same key cannot succeed.
_KEY_ERROR_STATUSES = (401, 402, 403, 429)

# Tried in order; xAI's language-models endpoint lists only chat models.
_ENDPOINTS = {
    "openai": ["https://api.openai.com/v1/models"],
    "anthropic": ["https://api.anthropic.com/v1/models?limit=100"],
    "xai": ["https://api.x.ai/v1/language-models", "https://api.x.ai/v1/models"],
    "groq": ["https://api.groq.com/openai/v1/models"],
}


def _endpoints(provider: str) -> List[str]:
    # Resolved per call so the DeepSeek URL always comes from settings (env, then backend/.env).
    if provider == "deepseek":
        return [settings.DEEPSEEK_BASE_URL.rstrip("/") + "/models"]
    return _ENDPOINTS.get(provider, [])


class ModelListError(Exception):
    """Upstream refused or failed the listing; the message carries the provider's own reason."""


# Listings mix in embeddings, speech, image and moderation models that cannot chat.
_NON_CHAT_MARKERS = (
    "embed", "whisper", "tts", "transcribe", "dall-e", "image", "moderation",
    "realtime", "audio", "guard", "search-preview", "davinci", "babbage",
)

_cache: Dict[Tuple[str, str], Tuple[float, List[str]]] = {}
_failures: Dict[Tuple[str, str], Tuple[float, str]] = {}


def _headers(provider: str, api_key: str) -> Dict[str, str]:
    if provider == "anthropic":
        return {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {api_key}"}


def filter_chat_models(provider: str, ids: List[str]) -> List[str]:
    out = []
    for model_id in set(ids):
        lowered = model_id.lower()
        if any(marker in lowered for marker in _NON_CHAT_MARKERS):
            continue
        if provider == "openai" and not lowered.startswith(("gpt-", "o1", "o3", "o4", "chatgpt-")):
            continue
        out.append(model_id)
    return sorted(out)


async def list_models(provider: str, api_key: str, timeout: float = 10.0) -> List[str]:
    """Return chat-capable model IDs, cached briefly. Raises on upstream failure."""
    urls = _endpoints(provider)
    if not urls or not api_key:
        raise ValueError(f"No model listing for provider '{provider}'")

    # Hash the key so cached entries are per-account without storing the secret.
    cache_key = (provider, hashlib.sha256(api_key.encode()).hexdigest())
    now = time.monotonic()
    cached = _cache.get(cache_key)
    if cached and now - cached[0] < CACHE_TTL_SECONDS:
        return cached[1]
    failed = _failures.get(cache_key)
    if failed and now - failed[0] < FAILURE_TTL_SECONDS:
        # A key that was just refused (e.g. out of credits) would be refused again.
        raise ModelListError(failed[1])

    message = "Provider returned no models"
    async with httpx.AsyncClient(timeout=timeout) as client:
        for url in urls:
            response = await client.get(url, headers=_headers(provider, api_key))
            if response.is_error:
                message = f"HTTP {response.status_code}: {provider_error_detail(response)}"
                if response.status_code in _KEY_ERROR_STATUSES:
                    break
                continue
            payload = response.json()
            ids = [m["id"] for m in (payload.get("data") or payload.get("models") or []) if m.get("id")]
            if ids:
                models = filter_chat_models(provider, ids)
                # Evict on write so rotated keys cannot accumulate forever.
                for store, ttl in ((_cache, CACHE_TTL_SECONDS), (_failures, FAILURE_TTL_SECONDS)):
                    for key in [k for k, (stamp, _) in store.items() if now - stamp >= ttl]:
                        del store[key]
                _cache[cache_key] = (now, models)
                _failures.pop(cache_key, None)
                return models

    _failures[cache_key] = (now, message)
    raise ModelListError(message)
