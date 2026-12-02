import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from routers import keys
from services import key_status, key_validator


_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _validator_client(monkeypatch, response=None, error=None):
    real_client = _REAL_ASYNC_CLIENT

    def handler(request):
        if error:
            raise error
        return response

    monkeypatch.setattr(
        key_validator.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
    )


def _check(monkeypatch, validator, response=None, error=None):
    _validator_client(monkeypatch, response=response, error=error)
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


def test_key_check_still_unpacks_as_a_pair():
    is_valid, error = key_validator.KeyCheck(False, "Invalid API key")

    assert (is_valid, error) == (False, "Invalid API key")


# --- mark_saved_key_unusable ------------------------------------------------


class _Query:
    def __init__(self, table):
        self.table, self.filters, self.before, self.pending = table, {}, None, None

    def select(self, _columns):
        return self

    def update(self, fields):
        self.pending = fields
        return self

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def or_(self, expression):
        # Mirrors 'validated_at.is.null,validated_at.lt."<iso>"'.
        self.before = ("validated_at", expression.split('lt."', 1)[1].rstrip('"'))
        return self

    def single(self):
        return self

    def execute(self):
        matches = [
            row for row in self.table.rows
            if all(row.get(k) == v for k, v in self.filters.items())
            and (not self.before or row[self.before[0]] is None or row[self.before[0]] < self.before[1])
        ]
        if self.pending is None:
            return SimpleNamespace(data=matches[0] if matches else None)
        for row in matches:
            row.update(self.pending)
        self.table.updates += len(matches)
        return SimpleNamespace(data=matches)


class _Table:
    def __init__(self, rows):
        self.rows, self.updates = rows, 0

    def table(self, name):
        assert name == "user_api_keys"
        return _Query(self)


def _row(user_id, validated_at, suffix="1234", provider="xai", **extra):
    return {
        "user_id": user_id, "provider": provider, "key_suffix": suffix, "is_valid": True,
        "validation_error": None, "validated_at": validated_at, **extra,
    }


def _flag(monkeypatch, rows, user_id="alice", observed_at=None, api_key="xai-abcd1234"):
    table = _Table(rows)
    monkeypatch.setattr(key_status.SupabaseService, "get_client", staticmethod(lambda: table))
    observed_at = observed_at or datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    return key_status.mark_saved_key_unusable(user_id, "xai", api_key, "Out of credits", observed_at), table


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

    assert changed is False and table.updates == 0
    assert already["validation_error"] == "Invalid API key"
    assert openai["is_valid"] is True


def test_missing_owner_never_writes(monkeypatch):
    changed, table = _flag(monkeypatch, [_row("None", "2026-12-01T09:00:00+00:00")], user_id=None)

    assert changed is False and table.updates == 0


# --- POST /api/keys/{provider}/test write-back --------------------------------


def _retest(monkeypatch, rows, verdict, user_id="alice", provider="xai"):
    table = _Table(rows)
    monkeypatch.setattr(keys.SupabaseService, "get_client", staticmethod(lambda: table))

    async def fake_encryption_key():
        return b"k" * 32

    async def fake_test(_provider, _api_key):
        return verdict

    monkeypatch.setattr(keys, "get_encryption_key", fake_encryption_key)
    monkeypatch.setattr(keys, "test_provider_key", fake_test)
    monkeypatch.setattr("services.encryption.decrypt_api_key", lambda cipher, _k: f"plain:{cipher}")
    request = SimpleNamespace(state=SimpleNamespace(user={"id": user_id}))
    response = asyncio.run(keys.test_key.__wrapped__(request, provider, None))
    return response, table


def _flagged(user_id="alice", cipher="enc-1"):
    row = _row(user_id, "2026-12-01T09:00:00+00:00", encrypted_key=cipher)
    row.update(is_valid=False, validation_error="Out of credits")
    return row


def test_retest_after_top_up_makes_the_saved_key_usable_again(monkeypatch):
    row = _flagged()

    response, _ = _retest(monkeypatch, [row], key_validator.KeyCheck(True))

    assert response.valid is True
    assert (row["is_valid"], row["validation_error"]) == (True, None)


@pytest.mark.parametrize("verdict", [
    key_validator.KeyCheck(False, "xAI rate limit reached", definitive=False),
    key_validator.KeyCheck(False, "Request timed out", definitive=False),
])
def test_retest_leaves_the_row_alone_on_transient_failures(monkeypatch, verdict):
    row = _row("alice", "2026-12-01T09:00:00+00:00", encrypted_key="enc-1")

    response, table = _retest(monkeypatch, [row], verdict)

    assert response.valid is False
    assert table.updates == 0 and row["is_valid"] is True


def test_retest_only_touches_the_callers_own_row(monkeypatch):
    alice = _flagged("alice", "enc-a")
    bob = _flagged("bob", "enc-b")

    _retest(monkeypatch, [alice, bob], key_validator.KeyCheck(True), user_id="bob")

    assert alice["is_valid"] is False
    assert bob["is_valid"] is True


def test_retest_only_touches_the_tested_provider(monkeypatch):
    xai = _flagged()
    openai = _flagged()
    openai["provider"] = "openai"

    _retest(monkeypatch, [xai, openai], key_validator.KeyCheck(True), provider="xai")

    assert xai["is_valid"] is True and openai["is_valid"] is False


def test_retest_result_is_not_written_onto_a_key_re_saved_mid_test(monkeypatch):
    row = _flagged(cipher="enc-old")
    table = _Table([row])

    async def re_save_then_answer(_provider, _api_key):
        row["encrypted_key"] = "enc-new"
        row["is_valid"] = True
        return key_validator.KeyCheck(False, "Invalid API key")

    monkeypatch.setattr(keys.SupabaseService, "get_client", staticmethod(lambda: table))

    async def fake_encryption_key():
        return b"k" * 32

    monkeypatch.setattr(keys, "get_encryption_key", fake_encryption_key)
    monkeypatch.setattr(keys, "test_provider_key", re_save_then_answer)
    monkeypatch.setattr("services.encryption.decrypt_api_key", lambda cipher, _k: "plain")
    request = SimpleNamespace(state=SimpleNamespace(user={"id": "alice"}))
    asyncio.run(keys.test_key.__wrapped__(request, "xai", None))

    assert row["is_valid"] is True and table.updates == 0
