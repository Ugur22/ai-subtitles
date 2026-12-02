import os
from datetime import datetime, timedelta, timezone
from typing import Optional
import httpx
from services.supabase_service import SupabaseService
from services.provider_http import is_credit_exhausted, provider_error_detail


PENDING_KEY_STALE_SECONDS = 600


class KeyCheck(tuple):
    """(is_valid, error) that also says whether the answer is safe to store.

    A rate limit, outage or timeout is not evidence about the key, so a stored
    is_valid must only change on a definitive result.
    """

    definitive: bool

    def __new__(cls, valid: bool, error: Optional[str] = None, definitive: bool = True):
        check = super().__new__(cls, (valid, error))
        check.definitive = definitive
        return check

    @property
    def valid(self) -> bool:
        return self[0]

    @property
    def error(self) -> Optional[str]:
        return self[1]


def _transient(error: str) -> KeyCheck:
    return KeyCheck(False, error, definitive=False)


def _out_of_credits(response: httpx.Response) -> bool:
    if response.status_code == 402:
        return True
    if response.status_code not in (400, 403, 429):
        return False
    detail = provider_error_detail(response)
    # OpenAI's message ("exceeded your current quota") has no credit marker; its code does.
    return (
        is_credit_exhausted(detail)
        or is_credit_exhausted(response.text[:300])
        or "current quota" in detail.lower()
    )


def _from_status(response: httpx.Response, name: str) -> KeyCheck:
    """Shared reading of a non-200 provider answer."""
    status = response.status_code
    if _out_of_credits(response):
        return KeyCheck(False, f"{name} account is out of credits or over its billing quota")
    if status == 401:
        return KeyCheck(False, "Invalid API key")
    if status == 403:
        return KeyCheck(False, "API key does not have required permissions")
    if status == 429:
        return _transient(f"{name} rate limit reached, try again shortly")
    return _transient(f"{name} returned status {status}")


def _from_exception(error: Exception, name: str) -> KeyCheck:
    if isinstance(error, httpx.TimeoutException):
        return _transient("Request timed out")
    if isinstance(error, httpx.ConnectError):
        return _transient(f"Could not connect to {name} API")
    return _transient(f"Test error: {error}")


def sweep_stuck_pending_keys() -> int:
    try:
        client = SupabaseService.get_client()
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=PENDING_KEY_STALE_SECONDS)).isoformat()

        response = (
            client.table("user_api_keys")
            .update({
                "is_valid": False,
                "validation_error": "Validation did not complete (timed out)",
                "validated_at": datetime.utcnow().isoformat(),
                "updated_at": datetime.utcnow().isoformat(),
            })
            .is_("is_valid", "null")
            .lt("created_at", cutoff)
            .execute()
        )

        count = len(response.data) if response.data else 0
        if count:
            print(f"[KeyValidator] Swept {count} stuck pending key(s) to is_valid=false")
        return count

    except Exception as e:
        print(f"[KeyValidator] Failed to sweep stuck pending keys: {e}")
        return 0


async def test_provider_key(provider: str, api_key: str) -> KeyCheck:
    """
    Test if API key is valid by making a minimal API call.

    Args:
        provider: Provider name (groq, xai, openai, anthropic, deepseek)
        api_key: Plain text API key to test

    Returns:
        KeyCheck: unpacks as (is_valid, error_message); .definitive is False for
        rate limits, outages and timeouts
    """
    try:
        # Set a reasonable timeout for validation requests
        timeout = httpx.Timeout(30.0, connect=10.0)

        if provider == "groq":
            return await _test_groq(api_key, timeout)
        elif provider == "xai":
            return await _test_xai(api_key, timeout)
        elif provider == "openai":
            return await _test_openai(api_key, timeout)
        elif provider == "anthropic":
            return await _test_anthropic(api_key, timeout)
        elif provider == "deepseek":
            return await _test_deepseek(api_key, timeout)
        else:
            return KeyCheck(False, f"Unknown provider: {provider}")

    except Exception as e:
        return _transient(f"Test failed: {str(e)}")


async def _test_groq(api_key: str, timeout: httpx.Timeout) -> KeyCheck:
    """Test Groq API key by listing models."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {api_key}"}
            )
        return KeyCheck(True) if response.status_code == 200 else _from_status(response, "Groq")
    except Exception as e:
        return _from_exception(e, "Groq")


async def _test_xai(api_key: str, timeout: httpx.Timeout) -> KeyCheck:
    """Test xAI (Grok) API key by making a minimal generation request.

    xAI also refuses model listing when the team is out of credits, so a one-token
    completion is the check that chat can actually run.
    """
    try:
        model = os.getenv("XAI_MODEL", "grok-beta")
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                "https://api.x.ai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": "Reply with OK."}],
                    "max_tokens": 1,
                    "temperature": 0,
                },
            )

        if response.status_code == 200:
            return KeyCheck(True)
        # xAI answers 403 for exhausted credits too, so only a non-credit 403 is a refusal.
        if response.status_code == 403 and not _out_of_credits(response):
            return KeyCheck(False, f"xAI refused the key: {provider_error_detail(response)}")
        return _from_status(response, "xAI")
    except Exception as e:
        return _from_exception(e, "xAI")


async def _test_openai(api_key: str, timeout: httpx.Timeout) -> KeyCheck:
    """Test OpenAI API key with a tiny generation.

    Listing models answers 200 for an account with no balance; only a generation
    surfaces insufficient_quota.
    """
    try:
        model = os.getenv("OPENAI_MODEL", "gpt-5.6-terra")
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": "Reply with OK."}],
                    "max_completion_tokens": 16,
                },
            )

        if response.status_code == 200:
            return KeyCheck(True)
        # Anything short of 401 or a quota error means the key authenticated: a refused
        # parameter (400), no access to this test model (403/404) or a rate limit (429)
        # must not block saving a funded key that chat or captions can still use.
        if response.status_code in (400, 403, 404, 429) and not _out_of_credits(response):
            return KeyCheck(True)
        return _from_status(response, "OpenAI")
    except Exception as e:
        return _from_exception(e, "OpenAI")


async def _test_anthropic(api_key: str, timeout: httpx.Timeout) -> KeyCheck:
    """Test Anthropic API key with a one-token message.

    A 400 or 429 still proves the key authenticated, unless it is the credit-balance error.
    """
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json"
                },
                json={
                    "model": "claude-haiku-5-5",
                    "max_tokens": 1,
                    "messages": [{"role": "user", "content": "test"}]
                }
            )

        if response.status_code == 200:
            return KeyCheck(True)
        if response.status_code in (400, 429) and not _out_of_credits(response):
            return KeyCheck(True)
        return _from_status(response, "Anthropic")
    except Exception as e:
        return _from_exception(e, "Anthropic")


async def _test_deepseek(api_key: str, timeout: httpx.Timeout) -> KeyCheck:
    """Test DeepSeek API key by listing models through its OpenAI-compatible API."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(
                "https://api.deepseek.com/models",
                headers={"Authorization": f"Bearer {api_key}"}
            )
        return KeyCheck(True) if response.status_code == 200 else _from_status(response, "DeepSeek")
    except Exception as e:
        return _from_exception(e, "DeepSeek")
