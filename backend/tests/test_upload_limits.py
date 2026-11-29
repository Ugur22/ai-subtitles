"""The size check and the daily upload limit on POST /api/upload/signed-url and /resumable-url.

Checked through the HTTP API of the real app (main.app). Sessions and the database are the
in-memory fakes from tests/invariants/test_ownership.py, loaded under their own module name as
tests/test_ownership_gaps.py does. The daily limit is the consume_rate_limit RPC, whose SQL is
tested in test_quota_ledger_postgres.py; here it answers what each test needs.
"""

import asyncio
import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from middleware.rate_limit import check_upload_limit

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_upload_limits",
    Path(__file__).parent / "invariants" / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world

GB = 1024 ** 3
ROUTES = ["/api/upload/signed-url", "/api/upload/resumable-url"]


@pytest.fixture
def uploads(world, monkeypatch):
    """`uploads.allowed` is what consume_rate_limit answers; world.db.rpcs records the calls."""
    from config import settings

    monkeypatch.setattr(settings, "ENABLE_GCS_UPLOADS", True)
    # The real owner-bound upload_path runs; only signing (a GCS call) is stubbed.
    def create_upload_url(filename, user_id, upload_intent_id, content_type, resumable=False):
        path = world.storage.upload_path(user_id, upload_intent_id, filename)
        return f"https://signed.test/{path}", path, "POST" if resumable else "PUT"
    monkeypatch.setattr(world.storage, "create_upload_url", create_upload_url, raising=False)
    state = SimpleNamespace(allowed=True, error=None)

    def rpc(name, params=None):
        world.db.rpcs.append((name, dict(params or {})))

        def execute():
            if state.error:
                raise state.error
            return SimpleNamespace(data=state.allowed)
        return SimpleNamespace(execute=execute)

    monkeypatch.setattr(world.db, "rpc", rpc)
    return state


def request_upload(app, path, size, cookie="tok-user-a"):
    return inv.call(app, "POST", path, cookie=cookie, json={"filename": "talk.mp4", "file_size": size})


def intents(world):
    return world.db.tables.get("upload_intents", [])


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("size", [200 * 1024 * 1024, 4 * GB], ids=["typical", "exactly-4gb"])
def test_an_upload_within_the_limits_gets_an_owner_scoped_intent(app, world, uploads, path, size):
    response = request_upload(app, path, size)

    assert response.status_code == 200, response.text
    [intent] = intents(world)
    assert intent["user_id"] == "user-a"
    assert intent["gcs_path"].startswith("uploads/user-a/")
    assert response.json()["gcs_path"] == intent["gcs_path"]
    assert [name for name, _ in world.db.rpcs] == ["consume_rate_limit"]


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("size", [4 * GB + 1, 0, -1], ids=["over-4gb", "empty", "negative"])
def test_a_bad_size_is_refused_before_it_counts_against_the_limit(app, world, uploads, path, size):
    response = request_upload(app, path, size)

    assert response.status_code == 400, response.text
    assert world.db.rpcs == [] and intents(world) == []


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("answer", [False, None], ids=["refused", "no-answer"])
def test_past_the_daily_limit_no_upload_intent_is_created(app, world, uploads, path, answer):
    uploads.allowed = answer

    response = request_upload(app, path, 1024)

    assert response.status_code == 429, response.text
    assert intents(world) == []


@pytest.mark.parametrize("path", ROUTES)
def test_when_the_limit_cannot_be_checked_the_upload_is_refused(app, world, uploads, path):
    uploads.error = RuntimeError("database unavailable")

    response = request_upload(app, path, 1024)

    assert response.status_code == 503, response.text
    assert intents(world) == []


@pytest.mark.parametrize("path", ROUTES)
def test_an_upload_needs_a_session(app, world, uploads, path):
    response = request_upload(app, path, 1024, cookie=None)

    assert response.status_code == 401, response.text
    assert world.db.rpcs == [] and intents(world) == []


def test_the_limit_is_50_per_user_per_utc_day(world, uploads):
    assert asyncio.run(check_upload_limit("user-a")) is True

    [(name, params)] = world.db.rpcs
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    assert name == "consume_rate_limit"
    assert params == {"p_user_id": "user-a", "p_limit_type": "upload_daily", "p_limit": 50,
                      "p_window_start": today.isoformat()}
