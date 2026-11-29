"""POST /api/video_summary/ through the HTTP API of the real app (main.app).

A summary step spends the caller's own provider key on a video, so the route must:
- answer another user's video exactly like a missing one, before any key lookup,
  model listing or summary RPC;
- claim with the authenticated user's id, never one derived from the request, also
  when both users uploaded the same file (same video_hash);
- look nonexistent (404) to an authenticated user the per-user flag leaves out,
  again before anything is looked up or spent.

The fakes come from tests/invariants/test_ownership.py, loaded under their own module
name as tests/test_ownership_gaps.py does. The saved-key lookup, the model listing and
the LLM provider are faked at the summary service's edges; the claim goes through the
real repository into the fake Supabase client, which records every RPC. Add-only.
"""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_video_summaries",
    Path(__file__).parent / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world

ROUTE = "/api/video_summary/"
SUMMARY_RPCS = {"claim_video_summary", "save_video_summary_step", "release_video_summary", "fail_video_summary"}


class _Flags:
    def __init__(self, value):
        self.value = value

    def is_feature_enabled(self, name):
        return name == "video_summaries"

    def get_feature_value(self, name):
        return self.value if name == "video_summaries" else None


class _FlagClient:
    def __init__(self, value):
        self.value = value

    def get_environment_flags(self):
        return _Flags(self.value)


@pytest.fixture
def summaries(world, monkeypatch):
    """Flag on for user-a and user-b (an allowlist), both on a plan with chat."""
    from config import settings
    from routers import chat
    from services import feature_flags
    from services.video_summaries import service

    spent = SimpleNamespace(key_lookups=[], listings=[], generate_calls=0)

    class Provider:
        model = "default-model"

        async def generate(self, *_args, **_kwargs):
            spent.generate_calls += 1
            return "summary"

    async def load_key(user_id, provider):
        spent.key_lookups.append(user_id)
        return f"sk-{user_id}"

    async def cheap(catalog, key, default):
        spent.listings.append(key)
        return "cheap-model"

    for profile in world.db.tables["user_profiles"]:
        profile["subscription_plan"] = "pro"
    monkeypatch.setattr(settings, "FLAGSMITH_SERVER_KEY", "ser.test")
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "anon")
    feature_flags._reset_for_tests(_FlagClient("user-a, user-b"))
    monkeypatch.setattr(chat, "LLM_AVAILABLE", True)
    monkeypatch.setattr(service, "_load_saved_provider_key", load_key)
    monkeypatch.setattr(service, "cheap_model", cheap)
    monkeypatch.setattr(service.llm_manager, "get_provider", lambda *a, **k: Provider())
    yield spent
    feature_flags._reset_for_tests()


def _summary_rpcs(world):
    return [(name, params) for name, params in world.db.rpcs if name in SUMMARY_RPCS]


def _post(app, cookie, video_hash):
    return inv.call(app, "POST", ROUTE, cookie=cookie, json={"video_hash": video_hash, "provider": "openai"})


def test_b_gets_404_for_as_video_before_anything_is_spent(app, world, summaries):
    response = _post(app, "tok-user-b", "hash-a")

    assert response.status_code == 404
    assert inv.leaked(response, inv.A_SECRETS) == []
    assert summaries.key_lookups == [] and summaries.listings == [] and summaries.generate_calls == 0
    assert _summary_rpcs(world) == []


def test_owner_control_a_advances_own_summary_under_own_id(app, world, summaries):
    response = _post(app, "tok-user-a", "hash-a")

    assert response.status_code == 200
    claims = [params for name, params in _summary_rpcs(world) if name == "claim_video_summary"]
    assert [(c["p_user_id"], c["p_video_hash"]) for c in claims] == [("user-a", "hash-a")]
    assert summaries.key_lookups == ["user-a"]


def test_same_file_for_both_users_claims_only_with_the_callers_id(app, world, summaries):
    response = _post(app, "tok-user-b", "hash-shared")

    assert response.status_code == 200
    rpcs = _summary_rpcs(world)
    assert rpcs and all(params["p_user_id"] == "user-b" for _name, params in rpcs)
    assert summaries.key_lookups == ["user-b"]
    assert inv.leaked(response, inv.A_SECRETS) == []


def test_a_user_outside_the_flag_allowlist_gets_404_before_anything_is_spent(app, world, summaries):
    from services import feature_flags

    feature_flags._reset_for_tests(_FlagClient("user-a"))
    response = _post(app, "tok-user-b", "hash-b")

    assert response.status_code == 404
    assert summaries.key_lookups == [] and summaries.listings == []
    assert _summary_rpcs(world) == []


def test_flag_off_answers_404_to_the_owner_too(app, world, summaries):
    from services import feature_flags

    class Off(_FlagClient):
        def get_environment_flags(self):
            flags = _Flags(self.value)
            flags.is_feature_enabled = lambda name: False
            return flags

    feature_flags._reset_for_tests(Off(""))
    assert _post(app, "tok-user-a", "hash-a").status_code == 404
    assert summaries.key_lookups == [] and _summary_rpcs(world) == []


def test_anonymous_caller_gets_401_and_nothing_is_spent(app, world, summaries):
    assert _post(app, None, "hash-a").status_code == 401
    assert summaries.key_lookups == [] and _summary_rpcs(world) == []


def test_an_ownerless_job_is_no_access(app, world, summaries):
    assert _post(app, "tok-user-a", "hash-orphan").status_code == 404
    assert summaries.key_lookups == [] and _summary_rpcs(world) == []
