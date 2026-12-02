import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from routers import keys
from services import key_status, key_validator
from services.key_validator import KeyCheck
from user_api_keys_fake import KeysTable, install_keys_router


_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _check(monkeypatch, validator, response=None, error=None):
    def handler(request):
        if error:
            raise error
        return response

    monkeypatch.setattr(
        key_validator.httpx,
        "AsyncClient",
        lambda **kw: _REAL_ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kw),
    )
    return asyncio.run(validator("key", httpx.Timeout(5.0)))


def test_anthropic_credit_balance_400_is_a_definitive_invalid_key(monkeypatch):
    check = _check(monkeypatch, key_validator._test_anthropic, httpx.Response(400, json={
        "error": {"message": "Your credit balance is too low to access the Anthropic API."}
    }))

    assert (check.valid, check.definitive) == (False, True)
    assert "out of credits" in check.error


def test_anthropic_other_400_still_means_the_key_authenticated(monkeypatch):
    check = _check(monkeypatch, key_validator._test_anthropic, httpx.Response(400, json={
        "error": {"message": "max_tokens: field required"}
    }))

    assert check.valid is True


def test_openai_insufficient_quota_is_caught_at_save_time(monkeypatch):
    check = _check(monkeypatch, key_validator._test_openai, httpx.Response(429, json={
        "error": {"message": "You exceeded your current quota", "code": "insufficient_quota"}
    }))

    assert (check.valid, check.definitive) == (False, True)


@pytest.mark.parametrize("status,message", [
    (403, "You do not have access to model gpt-5.6-terra"),
    (404, "The model does not exist"),
    (429, "Rate limit reached for requests"),
])
def test_openai_funded_key_without_test_model_access_still_saves(monkeypatch, status, message):
    check = _check(monkeypatch, key_validator._test_openai, httpx.Response(status, json={"error": {"message": message}}))

    assert check.valid is True


def test_xai_non_credit_403_is_a_refusal_and_credit_403_is_out_of_credits(monkeypatch):
    refused = _check(monkeypatch, key_validator._test_xai, httpx.Response(403, json={"error": "Team is blocked"}))
    no_credits = _check(monkeypatch, key_validator._test_xai, httpx.Response(403, json={
        "error": "Your team has used all available credits."
    }))

    assert refused.error.startswith("xAI refused the key")
    assert "out of credits" in no_credits.error


@pytest.mark.parametrize("response,error", [
    (httpx.Response(429, json={"error": {"message": "Rate limit reached for requests"}}), None),
    (httpx.Response(529, json={"error": {"message": "Overloaded"}}), None),
    (None, httpx.ConnectTimeout("slow")),
])
def test_rate_limits_outages_and_timeouts_are_not_definitive(monkeypatch, response, error):
    check = _check(monkeypatch, key_validator._test_groq, response=response, error=error)

    assert (check.valid, check.definitive) == (False, False)


def _row(user_id, validated_at, suffix="1234", provider="xai", **extra):
    return {
        "user_id": user_id, "provider": provider, "key_suffix": suffix, "is_valid": True,
        "validation_error": None, "validated_at": validated_at, **extra,
    }


def _flag(monkeypatch, rows, user_id="alice"):
    table = KeysTable(rows)
    monkeypatch.setattr(key_status.SupabaseService, "get_client", staticmethod(lambda: table))
    observed_at = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    changed = key_status.mark_saved_key_unusable(user_id, "xai", "xai-abcd1234", "Out of credits", observed_at)
    return changed, table


def test_flags_only_the_owners_key_validated_before_the_failure(monkeypatch):
    alice = _row("alice", "2026-12-01T09:00:00+00:00")
    bob = _row("bob", "2026-12-01T09:00:00+00:00")

    changed, _ = _flag(monkeypatch, [alice, bob])

    assert changed is True
    assert (alice["is_valid"], alice["validation_error"]) == (False, "Out of credits")
    assert bob["is_valid"] is True


def test_a_key_re_saved_after_the_failure_keeps_its_fresh_status(monkeypatch):
    re_saved = _row("alice", "2026-12-02T12:00:05+00:00")

    changed, _ = _flag(monkeypatch, [re_saved])

    assert changed is False
    assert re_saved["is_valid"] is True


def test_a_different_key_with_another_suffix_is_left_alone(monkeypatch):
    other = _row("alice", "2026-12-01T09:00:00+00:00", suffix="9999")

    changed, _ = _flag(monkeypatch, [other])

    assert changed is False and other["is_valid"] is True


def test_a_legacy_row_without_validated_at_is_flagged(monkeypatch):
    legacy = _row("alice", None)

    changed, _ = _flag(monkeypatch, [legacy])

    assert changed is True and legacy["is_valid"] is False


def test_already_invalid_rows_and_other_providers_are_left_alone(monkeypatch):
    already = _row("alice", "2026-12-01T09:00:00+00:00", validation_error="Invalid API key")
    already["is_valid"] = False
    openai = _row("alice", "2026-12-01T09:00:00+00:00", provider="openai")

    changed, table = _flag(monkeypatch, [already, openai])

    assert changed is False and table.changed == 0
    assert already["validation_error"] == "Invalid API key"
    assert openai["is_valid"] is True


def test_missing_owner_never_writes(monkeypatch):
    changed, table = _flag(monkeypatch, [_row("None", "2026-12-01T09:00:00+00:00")], user_id=None)

    assert changed is False and table.writes == []


def _retest(monkeypatch, rows, verdict, user_id="alice", provider="xai"):
    table = install_keys_router(monkeypatch, keys, rows, verdict)
    request = SimpleNamespace(state=SimpleNamespace(user={"id": user_id}))
    response = asyncio.run(keys.test_key.__wrapped__(request, provider, None))
    return response, table


def _flagged(user_id="alice", cipher="enc-1"):
    row = _row(user_id, "2026-12-01T09:00:00+00:00", encrypted_key=cipher)
    row.update(is_valid=False, validation_error="Out of credits")
    return row


def test_retest_after_top_up_makes_the_saved_key_usable_again(monkeypatch):
    row = _flagged()

    response, _ = _retest(monkeypatch, [row], KeyCheck(True))

    assert response.valid is True
    assert (row["is_valid"], row["validation_error"]) == (True, None)


@pytest.mark.parametrize("verdict", [
    KeyCheck(False, "xAI rate limit reached", definitive=False),
    KeyCheck(False, "Request timed out", definitive=False),
])
def test_retest_leaves_the_row_alone_on_transient_failures(monkeypatch, verdict):
    row = _row("alice", "2026-12-01T09:00:00+00:00", encrypted_key="enc-1")

    response, table = _retest(monkeypatch, [row], verdict)

    assert response.valid is False
    assert table.writes == [] and row["is_valid"] is True


def test_retest_only_touches_the_callers_own_row(monkeypatch):
    alice = _flagged("alice", "enc-a")
    bob = _flagged("bob", "enc-b")

    _retest(monkeypatch, [alice, bob], KeyCheck(True), user_id="bob")

    assert alice["is_valid"] is False
    assert bob["is_valid"] is True


def test_retest_only_touches_the_tested_provider(monkeypatch):
    xai = _flagged()
    openai = _flagged()
    openai["provider"] = "openai"

    _retest(monkeypatch, [xai, openai], KeyCheck(True), provider="xai")

    assert xai["is_valid"] is True and openai["is_valid"] is False


def test_retest_result_is_not_written_onto_a_key_re_saved_mid_test(monkeypatch):
    row = _flagged(cipher="enc-old")

    async def re_save_then_answer(_provider, _api_key):
        row["encrypted_key"] = "enc-new"
        row["is_valid"] = True
        return KeyCheck(False, "Invalid API key")

    _, table = _retest(monkeypatch, [row], re_save_then_answer)

    assert row["is_valid"] is True and table.changed == 0
