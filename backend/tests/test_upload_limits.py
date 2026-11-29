"""The size check and the daily upload limit on POST /api/upload/signed-url and /resumable-url.

Checked through the HTTP API of the real app (main.app). Sessions and the database are the
in-memory fakes from tests/invariants/test_ownership.py, loaded under their own module name as
tests/test_ownership_gaps.py does. The daily limit is the consume_rate_limit RPC, whose SQL is
tested in test_quota_ledger_postgres.py; here it answers what each test needs.
"""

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


class Storage:
    def upload_path(self, user_id, upload_intent_id, filename):
        return f"uploads/{user_id}/{upload_intent_id}/{filename}"

    def create_upload_url(self, filename, user_id, upload_intent_id, content_type, resumable=False):
        path = self.upload_path(user_id, upload_intent_id, filename)
        return f"https://signed.test/{path}", path, "POST" if resumable else "PUT"


@pytest.fixture
def uploads(world, monkeypatch):
    """Records the consume_rate_limit calls; `uploads.allowed` is what the RPC answers."""
    import routers.upload as upload
    from config import settings

    monkeypatch.setattr(settings, "ENABLE_GCS_UPLOADS", True)
    monkeypatch.setattr(upload, "get_media_storage", lambda: Storage())
    state = SimpleNamespace(allowed=True, calls=[], error=None)

    def rpc(name, params=None):
        state.calls.append((name, dict(params or {})))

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
def test_an_upload_within_the_limits_gets_an_owner_scoped_intent(app, world, uploads, path):
    response = request_upload(app, path, 200 * 1024 * 1024)

    assert response.status_code == 200, response.text
    [intent] = intents(world)
    assert intent["user_id"] == "user-a"
    assert intent["gcs_path"].startswith("uploads/user-a/")
    assert response.json()["gcs_path"] == intent["gcs_path"]
    assert [name for name, _ in uploads.calls] == ["consume_rate_limit"]


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("size", [4 * GB + 1, 0, -1], ids=["over-4gb", "empty", "negative"])
def test_a_bad_size_is_refused_before_it_counts_against_the_limit(app, world, uploads, path, size):
    response = request_upload(app, path, size)

    assert response.status_code == 400, response.text
    assert uploads.calls == [] and intents(world) == []


@pytest.mark.parametrize("path", ROUTES)
def test_exactly_4gb_is_allowed(app, world, uploads, path):
    assert request_upload(app, path, 4 * GB).status_code == 200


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
    assert uploads.calls == [] and intents(world) == []


def test_the_limit_is_50_per_user_per_utc_day(world, uploads):
    import asyncio

    assert asyncio.run(check_upload_limit("user-a")) is True

    [(name, params)] = uploads.calls
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    assert name == "consume_rate_limit"
    assert params == {"p_user_id": "user-a", "p_limit_type": "upload_daily", "p_limit": 50,
                      "p_window_start": today.isoformat()}
