"""Exact, ordered preferences per provider (non-reasoning models first: reasoning models
can spend a small max_tokens budget on thinking and return nothing)."""
from typing import Dict, List, Optional

from services.model_catalog import list_models

LISTING_TIMEOUT_SECONDS = 3.0

CHEAP_MODELS: Dict[str, List[str]] = {
    "openai": ["gpt-4.1-mini", "gpt-4o-mini"],
    "anthropic": ["claude-haiku-5-5", "claude-haiku-4-5", "claude-3-5-haiku"],
    "xai": ["grok-4-fast-non-reasoning", "grok-3-mini"],
    "groq": ["llama-3.1-8b-instant"],
    "deepseek": ["deepseek-chat"],
}


def pick_cheap_model(catalog_provider: Optional[str], listed: List[str], default_model: str) -> str:
    listed_set = set(listed)
    for preferred in CHEAP_MODELS.get(catalog_provider or "", []):
        if preferred in listed_set:
            return preferred
        variants = sorted(m for m in listed if m.startswith(preferred + "-"))
        if variants:
            return variants[-1]
    return default_model


async def cheap_model_or_raise(catalog_provider: Optional[str], api_key: str, default_model: str) -> str:
    if catalog_provider not in CHEAP_MODELS:
        return default_model
    listed = await list_models(catalog_provider, api_key, timeout=LISTING_TIMEOUT_SECONDS)
    return pick_cheap_model(catalog_provider, listed, default_model)
