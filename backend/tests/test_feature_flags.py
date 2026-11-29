import asyncio
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi import Depends, FastAPI

from config import settings
from services import feature_flags
from services.feature_flags import all_flags, is_enabled, require_feature

# The mechanism is tested with stand-in names; the real ones are captured before the fixture swaps them.
PRODUCTION_FLAGS = feature_flags.KNOWN_FLAGS
TEST_FLAGS = ("alpha", "beta")


class _Flags:
    def __init__(self, enabled):
        self.enabled = enabled

    def is_feature_enabled(self, name):
        return name in self.enabled

    def get_feature_value(self, name):
        return None


class _FakeClient:
    def __init__(self, enabled=(), error=None):
        self.enabled = set(enabled)
        self.error = error

    def get_environment_flags(self):
        if self.error:
            raise self.error
        return _Flags(self.enabled)


@pytest.fixture(autouse=True)
def reset_client(monkeypatch):
    monkeypatch.setattr(settings, "FLAGSMITH_SERVER_KEY", "ser.test")
    monkeypatch.setattr(feature_flags, "KNOWN_FLAGS", TEST_FLAGS)
    feature_flags._reset_for_tests()
    yield
    feature_flags._reset_for_tests()


def _get(app, url):
    async def send():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get(url)
    return asyncio.run(send())


def _guarded_app():
    app = FastAPI()

    @app.get("/guarded", dependencies=[Depends(require_feature("alpha"))])
    def guarded():
        return {"ok": True}

    return app


def test_disabled_flag_returns_404_and_never_runs_handler():
    feature_flags._reset_for_tests(_FakeClient(enabled=()))
    assert _get(_guarded_app(), "/guarded").status_code == 404


def test_enabled_flag_passes_through():
    feature_flags._reset_for_tests(_FakeClient(enabled={"alpha"}))
    response = _get(_guarded_app(), "/guarded")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_missing_key_disables_everything(monkeypatch):
    monkeypatch.setattr(settings, "FLAGSMITH_SERVER_KEY", None)
    assert all_flags() == {name: False for name in TEST_FLAGS}


def test_sdk_error_fails_closed():
    feature_flags._reset_for_tests(_FakeClient(enabled={"alpha"}, error=RuntimeError("down")))
    assert is_enabled("alpha") is False


def test_flags_are_cached_and_failed_refresh_keeps_last_values(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(feature_flags.time, "monotonic", lambda: now[0])

    class Client(_FakeClient):
        calls = 0

        def get_environment_flags(self):
            self.calls += 1
            return super().get_environment_flags()

    client = Client(enabled={"alpha"})
    feature_flags._reset_for_tests(client)
    assert all_flags() == {"beta": False, "alpha": True}
    client.enabled = {"beta"}
    assert all_flags()["alpha"] is True
    assert client.calls == 1

    now[0] += 900
    client.error = RuntimeError("down")
    assert all_flags()["alpha"] is True
    assert client.calls == 2
    now[0] += 299
    assert all_flags()["alpha"] is True
    assert client.calls == 2
    now[0] += 1
    client.error = None
    assert all_flags() == {"beta": True, "alpha": False}
    assert client.calls == 3


def test_concurrent_requests_share_one_fetch():
    import threading

    started = threading.Event()
    release = threading.Event()

    class Client(_FakeClient):
        calls = 0

        def get_environment_flags(self):
            self.calls += 1
            started.set()
            assert release.wait(2)
            return super().get_environment_flags()

    client = Client(enabled={"alpha"})
    feature_flags._reset_for_tests(client)
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(is_enabled, "alpha")
        assert started.wait(2)
        second = executor.submit(is_enabled, "alpha")
        release.set()
        assert first.result() is True
        assert second.result() is True
    assert client.calls == 1


def test_sdk_init_failure_fails_closed(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def broken_import(name, *args, **kwargs):
        if name == "flagsmith":
            raise ImportError("not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", broken_import)
    assert is_enabled("beta") is False


def test_unknown_flag_is_disabled_even_if_flagsmith_enables_it():
    feature_flags._reset_for_tests(_FakeClient(enabled={"secret_admin_thing"}))
    assert is_enabled("secret_admin_thing") is False
    assert set(all_flags()) == set(TEST_FLAGS)


def test_require_feature_rejects_unknown_names_at_import_time():
    with pytest.raises(ValueError):
        require_feature("typo")


def test_failed_init_is_retried_after_the_cooldown(monkeypatch):
    import sys
    import types

    now = [1000.0]
    monkeypatch.setattr(feature_flags.time, "monotonic", lambda: now[0])
    attempts = []

    def flagsmith(**_kwargs):
        attempts.append(now[0])
        if len(attempts) == 1:
            raise RuntimeError("Flagsmith unreachable")
        return _FakeClient(enabled={"alpha"})

    monkeypatch.setitem(sys.modules, "flagsmith", types.SimpleNamespace(Flagsmith=flagsmith))

    assert is_enabled("alpha") is False
    now[0] += feature_flags.INIT_RETRY_COOLDOWN_SECONDS - 1
    assert is_enabled("alpha") is False
    assert len(attempts) == 1

    now[0] += 1
    assert is_enabled("alpha") is True
    assert len(attempts) == 2
    assert is_enabled("alpha") is True
    assert len(attempts) == 2


class _ValuedFlags(_Flags):
    def __init__(self, enabled, values):
        super().__init__(enabled)
        self.values = values

    def get_feature_value(self, name):
        return self.values.get(name)


class _ValuedClient(_FakeClient):
    def __init__(self, enabled=(), values=None, error=None):
        super().__init__(enabled, error)
        self.values = values or {}

    def get_environment_flags(self):
        if self.error:
            raise self.error
        return _ValuedFlags(self.enabled, self.values)


def test_a_flag_value_is_an_allowlist_of_user_ids():
    from services.feature_flags import is_enabled_for

    feature_flags._reset_for_tests(_ValuedClient(enabled={"alpha"}, values={"alpha": " user-a,\nuser-c "}))
    assert is_enabled_for("alpha", "user-a") is True
    assert is_enabled_for("alpha", "user-c") is True
    assert is_enabled_for("alpha", "user-b") is False
    assert is_enabled_for("alpha", None) is False


def test_an_enabled_flag_without_a_value_is_on_for_every_user():
    from services.feature_flags import is_enabled_for

    feature_flags._reset_for_tests(_ValuedClient(enabled={"alpha"}, values={"alpha": ""}))
    assert is_enabled_for("alpha", "user-b") is True
    feature_flags._reset_for_tests(_FakeClient(enabled={"alpha"}))  # SDK without values
    assert is_enabled_for("alpha", "user-b") is True


def test_a_disabled_unknown_or_failing_flag_is_off_for_everyone():
    from services.feature_flags import is_enabled_for

    feature_flags._reset_for_tests(_ValuedClient(enabled=set(), values={"alpha": "user-a"}))
    assert is_enabled_for("alpha", "user-a") is False
    assert is_enabled_for("unknown", "user-a") is False
    feature_flags._reset_for_tests(_ValuedClient(enabled={"alpha"}, values={"alpha": "user-a"}, error=RuntimeError("x")))
    assert is_enabled_for("alpha", "user-a") is False


def test_video_summaries_is_a_known_flag():
    assert "video_summaries" in PRODUCTION_FLAGS
