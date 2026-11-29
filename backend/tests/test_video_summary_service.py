"""One summary step per request: what is spent, claimed, saved, released or failed.

The repository (Supabase RPCs), the saved-key lookup, the model listing and the
provider are faked; the RLS read path and its real headers are pinned at the end.
"""
import asyncio
from types import SimpleNamespace

import pytest

from config import settings
from services.video_summaries import generator, repository, service
from services.video_summaries.repository import Claim

USER, HASH = "user-a", "a" * 64
TRANSCRIPTION = {"transcription": {"segments": [
    {"start": i * 160.0, "end": i * 160.0 + 5, "text": f"line {i}", "speaker": "SPEAKER_00"} for i in range(3)
]}}


class FakeProvider:
    model = "default-model"

    def __init__(self, error=None, hang=False):
        self.error, self.hang, self.calls = error, hang, 0

    async def generate(self, messages, temperature=0.7, max_tokens=1000):
        self.calls += 1
        if self.hang:
            await asyncio.sleep(60)
        if self.error:
            raise self.error
        return "summary"


@pytest.fixture
def env(monkeypatch):
    state = SimpleNamespace(
        key="sk-user", key_error=None, listing_error=None, claim=Claim("tok-1", "generating", {}),
        provider=FakeProvider(), calls=[], models=[],
    )
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "anon")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", "service")

    async def load_key(user_id, provider):
        state.calls.append(("key", user_id, provider))
        if state.key_error:
            raise state.key_error
        return state.key

    async def cheap(catalog, key, default):
        state.calls.append(("models", catalog))
        if state.listing_error:
            raise state.listing_error
        return "cheap-model"

    def get_provider(name, api_key_override=None, model_override=None, **_kw):
        state.models.append(model_override)
        return state.provider

    def record(name, result):
        def fn(*args):
            state.calls.append((name, *args))
            return result() if callable(result) else result
        return fn

    monkeypatch.setattr(service, "_load_saved_provider_key", load_key)
    monkeypatch.setattr(service, "cheap_model", cheap)
    monkeypatch.setattr(service.llm_manager, "get_provider", get_provider)
    monkeypatch.setattr(repository, "claim", record("claim", lambda: state.claim))
    monkeypatch.setattr(repository, "save_step", record("save", True))
    monkeypatch.setattr(repository, "release", record("release", True))
    monkeypatch.setattr(repository, "fail", record("fail", True))
    return state


def run(provider_name="openai"):
    return asyncio.run(service.run_step(SimpleNamespace(), USER, TRANSCRIPTION, HASH, provider_name))


def names(state):
    return [c[0] for c in state.calls]


def test_no_saved_key_is_skipped_without_a_claim_or_a_call(env):
    env.key = None
    assert run()["status"] == "skipped"
    assert names(env) == ["key"] and env.provider.calls == 0


def test_without_the_anon_key_nothing_is_looked_up(env, monkeypatch):
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "")
    assert run()["status"] == "skipped" and env.calls == []


def test_a_provider_without_saved_keys_is_skipped(env):
    assert run("ollama")["status"] == "skipped" and env.calls == []


def test_a_failed_key_lookup_retries_later_instead_of_skipping(env):
    env.key_error = RuntimeError("supabase down")
    assert run()["status"] == "generating"
    assert names(env) == ["key"]


def test_a_failed_model_listing_does_not_claim(env):
    env.listing_error = RuntimeError("HTTP 503")
    assert run()["status"] == "generating"
    assert "claim" not in names(env) and env.provider.calls == 0


def test_the_claim_carries_the_normalised_provider_the_cheap_model_and_a_key_version(env):
    run("grok")
    claim = next(c for c in env.calls if c[0] == "claim")
    _, user, video, fp, provider, model, key_version = claim
    assert (user, video, provider, model) == (USER, HASH, "xai", "cheap-model")
    assert len(fp) == 64 and "sk-user" not in key_version and len(key_version) == 16
    assert env.models[-1] == "cheap-model"


def test_a_lost_claim_spends_nothing(env):
    env.claim = Claim(None, "generating", {"v": 1, "scenes": [{"text": "x"}, None, None], "acts": [None], "episode": None})
    assert run() == {"status": "generating", "scenes_done": 1, "scenes_total": 3}
    assert env.provider.calls == 0 and "save" not in names(env)


def test_a_ready_row_is_reported_without_calls(env):
    env.claim = Claim(None, "ready", {"scenes": [{"text": "x"}] * 3})
    assert run()["status"] == "ready" and env.provider.calls == 0


def test_progress_is_saved_under_the_lease(env):
    result = run()
    save = next(c for c in env.calls if c[0] == "save")
    assert save[1:4] == (USER, HASH, "tok-1") and save[5] is False
    assert generator.scenes_done(save[4]) == 3
    assert result == {"status": "generating", "scenes_done": 3, "scenes_total": 3}


def test_a_rate_limit_releases_the_lease_without_failing(env):
    env.provider = FakeProvider(error=RuntimeError("HTTP 429: rate limit"))
    assert run()["status"] == "generating"
    assert "release" in names(env) and "fail" not in names(env)


def test_a_bad_key_fails_the_row_with_its_code(env):
    env.provider = FakeProvider(error=RuntimeError("HTTP 401: invalid api key"))
    assert run()["status"] == "failed"
    fail = next(c for c in env.calls if c[0] == "fail")
    assert fail[1:5] == (USER, HASH, "tok-1", "llm_config")


def test_a_cancelled_request_releases_the_lease(env):
    env.provider = FakeProvider(hang=True)

    async def cancel_mid_step():
        task = asyncio.ensure_future(service.run_step(SimpleNamespace(), USER, TRANSCRIPTION, HASH, "openai"))
        while env.provider.calls == 0:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_mid_step())
    assert names(env)[-1] == "release" and "save" not in names(env)


def test_a_save_that_lost_its_lease_reports_generating(env, monkeypatch):
    monkeypatch.setattr(repository, "save_step", lambda *a: False)
    assert run()["status"] == "generating"


# --- RLS read path -----------------------------------------------------------


class FakePostgrest:
    def __init__(self, rows):
        self.rows, self.filters, self.columns, self.table = rows, [], None, None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def from_(self, table):
        self.table = table
        return self

    def select(self, columns):
        self.columns = columns
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def limit(self, _n):
        return self

    def execute(self):
        return SimpleNamespace(data=self.rows)


def test_read_own_runs_as_the_caller_and_never_with_the_service_key(monkeypatch):
    from services.supabase_service import SupabaseService

    seen = {}
    client = FakePostgrest([{"user_id": USER, "video_hash": HASH, "status": "ready", "summary": {}}])

    def user_postgrest(token):
        seen["token"] = token
        return client

    def no_service_client():
        raise AssertionError("summary reads must not use the service-role client")

    monkeypatch.setattr(SupabaseService, "user_postgrest", staticmethod(user_postgrest))
    monkeypatch.setattr(SupabaseService, "get_client", classmethod(lambda cls: no_service_client()))

    row = repository.read_own(USER, HASH, "jwt-of-a")
    assert seen["token"] == "jwt-of-a" and row["status"] == "ready"
    assert client.table == "video_summaries" and "*" not in client.columns
    assert "error" not in client.columns.split(",") and "claim_token" not in client.columns
    assert ("user_id", USER) in client.filters and ("video_hash", HASH) in client.filters


def test_read_own_without_a_token_or_on_an_expired_jwt_is_none(monkeypatch):
    from services.supabase_service import SupabaseService

    class Expired(FakePostgrest):
        def execute(self):
            raise RuntimeError("401 JWT expired")

    monkeypatch.setattr(SupabaseService, "user_postgrest", staticmethod(lambda token: Expired([])))
    assert repository.read_own(USER, HASH, None) is None
    assert repository.read_own(USER, HASH, "old-jwt") is None


def test_read_own_drops_a_row_of_another_user(monkeypatch):
    from services.supabase_service import SupabaseService

    monkeypatch.setattr(SupabaseService, "user_postgrest",
                        staticmethod(lambda token: FakePostgrest([{"user_id": "user-b", "summary": {}}])))
    assert repository.read_own(USER, HASH, "jwt-of-a") is None


def test_the_access_token_is_the_refreshed_one_when_present():
    fresh = SimpleNamespace(state=SimpleNamespace(refreshed_tokens={"access_token": "new"}), cookies={"auth_token": "old"},
                            headers={})
    assert repository.request_access_token(fresh) == "new"
    plain = SimpleNamespace(state=SimpleNamespace(), cookies={"auth_token": "cookie-jwt"}, headers={})
    assert repository.request_access_token(plain) == "cookie-jwt"


def test_the_user_client_sends_the_callers_jwt_and_the_anon_key(monkeypatch):
    from services.supabase_service import SupabaseService

    monkeypatch.setattr(settings, "SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", "service-key")
    with SupabaseService.user_postgrest("jwt-of-a") as client:
        headers = client.session.headers
        assert headers["authorization"] == "Bearer jwt-of-a"
        assert headers["apikey"] == "anon-key"
        assert "service-key" not in str(dict(headers))
        assert str(client.session.base_url).rstrip("/") == "https://project.supabase.co/rest/v1"
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "")
    with pytest.raises(RuntimeError):
        SupabaseService.user_postgrest("jwt-of-a")


def test_a_failing_save_gives_the_lease_back(env, monkeypatch):
    def broken_save(*_args):
        raise RuntimeError("supabase 503")

    monkeypatch.setattr(repository, "save_step", broken_save)
    assert run()["status"] == "generating"
    assert names(env)[-1] == "release"


def test_the_stored_error_is_the_code_and_type_never_the_provider_text(env):
    env.provider = FakeProvider(error=RuntimeError("HTTP 401: Incorrect API key provided: sk-abc...xyz"))
    run()
    fail = next(c for c in env.calls if c[0] == "fail")
    assert fail[4:] == ("llm_config", "RuntimeError")


def test_key_version_does_not_depend_on_server_secrets(monkeypatch):
    first = service.key_version(USER, "sk-user")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", "rotated")
    assert service.key_version(USER, "sk-user") == first
    assert service.key_version(USER, "sk-other") != first
    assert service.key_version("user-b", "sk-user") != first  # not comparable across users


def test_a_cancel_while_saving_releases_the_lease(env, monkeypatch):
    def cancelled_save(*_args):
        raise asyncio.CancelledError()

    monkeypatch.setattr(repository, "save_step", cancelled_save)
    with pytest.raises(asyncio.CancelledError):
        run()
    assert names(env)[-1] == "release"
