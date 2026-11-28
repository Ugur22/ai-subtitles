"""Access boundaries checked through the HTTP API of the real app (main.app).

These protections were guarded only by source-text tests, which keep passing when
the check is still spelled out but no longer enforced. Here the outcome is checked:
- the existence oracle: a job the caller can't access answers exactly like a missing one;
- a job can't be submitted for another user's upload;
- screenshots are never regenerated from media the caller doesn't own;
- a share token reads a job; it never cancels, deletes, retries or re-shares it;
- the CSRF middleware is active on main.app, not only on a test app;
- the diagnostics routes stay admin-only, named by path so a downgraded decorator
  can't drop them out of an admin-route discovery.

The fakes and fixtures come from tests/invariants/test_ownership.py, loaded under its
own module name like tests/test_ownership_gaps.py does; the first test pins the facts
of those fixtures this file relies on. Exact status codes are pinned only where the
contract is 404 for a job the caller does not own, and for 401/403/415 answered by
auth or the CSRF middleware. This file is add-only, like the rest of invariants/.
"""

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_access_boundaries",
    Path(__file__).parent / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world


def _row(world, job_id):
    return next(row for row in world.db.tables["jobs"] if row["id"] == job_id)


def test_precondition_the_shared_fixtures_mean_what_this_file_assumes(world):
    assert inv.USERS == {"tok-user-a": "user-a", "tok-user-b": "user-b", "tok-admin": "admin"}
    expected = {
        "job-a": ("user-a", "completed", "tok-share-a"),
        "job-a-running": ("user-a", "processing", "tok-share-a-running"),
        "job-a-failed": ("user-a", "failed", "tok-share-a-failed"),
        "job-b": ("user-b", "completed", "tok-share-b"),
    }
    for job_id, (owner, status, token) in expected.items():
        row = _row(world, job_id)
        assert (row["user_id"], row["status"], row["access_token"]) == (owner, status, token)
    admins = {p["id"] for p in world.db.tables["user_profiles"] if p["is_admin"]}
    assert admins == {"admin"}
    assert "processed/user-b/b-own.mp4" in world.storage.objects


# ---------------------------------------------------------------------------
# Existence oracle: no access looks exactly like no job
# ---------------------------------------------------------------------------

SHOT = f"gcs_path={inv.A_SHOT}"
DENIED_READS = [
    pytest.param("/api/jobs/job-a", "tok-user-b", id="get"),
    pytest.param("/api/jobs/job-a?token=tok-share-b", "tok-user-b", id="get-with-b-token"),
    pytest.param("/api/jobs/job-a/video_url", "tok-user-b", id="video-url"),
    pytest.param("/api/jobs/job-a/video_url", None, id="video-url-anonymous"),
    pytest.param("/api/jobs/job-a/video_url?token=tok-share-b", "tok-user-b", id="video-url-with-b-token"),
    pytest.param("/api/jobs/job-a/video_url?token=tok-share-b", None, id="video-url-with-b-token-anonymous"),
    pytest.param(f"/api/jobs/job-a/screenshot_url?{SHOT}", "tok-user-b", id="screenshot-url"),
    pytest.param(f"/api/jobs/job-a/screenshot_url?{SHOT}", None, id="screenshot-url-anonymous"),
    pytest.param(f"/api/jobs/job-a/screenshot_url?{SHOT}&token=tok-share-b", None,
                 id="screenshot-url-with-b-token-anonymous"),
]


@pytest.mark.parametrize("path,cookie", DENIED_READS)
def test_a_job_the_caller_cannot_access_answers_exactly_like_a_missing_job(app, world, path, cookie):
    denied = inv.call(app, "GET", path, cookie=cookie)
    missing = inv.call(app, "GET", path.replace("/api/jobs/job-a", "/api/jobs/job-missing", 1), cookie=cookie)

    assert missing.status_code == 404, missing.text
    assert (denied.status_code, denied.json()) == (missing.status_code, missing.json())
    assert inv.leaked(denied, inv.A_SECRETS) == []
    assert world.storage.signed == []


# ---------------------------------------------------------------------------
# Submitting a job for someone else's upload
# ---------------------------------------------------------------------------

def _submission(gcs_path):
    return {"filename": "x.mp4", "gcs_path": gcs_path, "file_size_bytes": 1234, "video_hash": "hash-new"}


@pytest.fixture
def uploads(world, monkeypatch):
    """Uploads that exist with the size the client reports, so only ownership can refuse them."""
    world.storage.objects.update({"uploads/user-a/upload.mp4", "uploads/user-b/upload.mp4"})
    monkeypatch.setattr(world.storage, "get_file_size", lambda key: 1234, raising=False)
    return world


def test_b_cannot_submit_a_job_for_as_upload(app, uploads):
    response = inv.call(app, "POST", "/api/jobs/submit", cookie="tok-user-b",
                        json=_submission("uploads/user-a/upload.mp4"))

    assert 400 <= response.status_code < 500, response.text
    assert uploads.db.writes == [] and uploads.db.rpcs == []
    assert uploads.storage.signed == []


def test_submission_without_a_session_is_401(app, uploads):
    response = inv.call(app, "POST", "/api/jobs/submit", json=_submission("uploads/user-a/upload.mp4"))

    assert response.status_code == 401, response.text
    assert uploads.db.writes == [] and uploads.db.rpcs == []


def test_control_b_submitting_a_missing_upload_of_their_own_gets_past_quota_and_ownership(app, uploads):
    """B reaches the storage check with their own path, so B's refusal above is the ownership check."""
    response = inv.call(app, "POST", "/api/jobs/submit", cookie="tok-user-b",
                        json=_submission("uploads/user-b/missing.mp4"))

    assert response.status_code == 400, response.text


# ---------------------------------------------------------------------------
# Regenerating screenshots from media the caller doesn't own
# ---------------------------------------------------------------------------

class _Downloaded(Exception):
    pass


@pytest.fixture
def regeneration(world, monkeypatch):
    """Two completed jobs of A: one pointing at A's own media, one at B's. Downloads are recorded and stop the route."""
    world.db.tables["jobs"].extend([
        inv._job("job-a-own-media", "user-a", "hash-a-own-media", "completed", "A-SECRET", "tok-share-a-own",
                 "a-secret-filename-own.mp4", "processed/user-a/a-secret-filename.mp4"),
        inv._job("job-a-foreign-media", "user-a", "hash-a-foreign-media", "completed", "A-SECRET",
                 "tok-share-a-foreign", "a-secret-filename-foreign.mp4", "processed/user-b/b-own.mp4"),
    ])
    world.downloaded = []

    def download_to_temp(key, suffix=""):
        world.downloaded.append(key)
        raise _Downloaded(key)

    monkeypatch.setattr(world.storage, "download_to_temp", download_to_temp, raising=False)
    return world


def test_screenshots_are_never_regenerated_from_another_users_media(app, regeneration):
    response = inv.call(app, "POST", "/regenerate_screenshots/hash-a-foreign-media", cookie="tok-user-a")

    assert 400 <= response.status_code < 500, response.text
    assert regeneration.downloaded == []
    assert regeneration.storage.signed == []
    assert regeneration.db.writes == []


def test_control_screenshots_of_own_media_reach_the_download(app, regeneration):
    """The refusal above isn't a job lookup that found nothing: the same route downloads A's own media."""
    inv.call(app, "POST", "/regenerate_screenshots/hash-a-own-media", cookie="tok-user-a")

    assert regeneration.downloaded == ["processed/user-a/a-secret-filename.mp4"]


# ---------------------------------------------------------------------------
# A share token reads a job; it never changes it
# ---------------------------------------------------------------------------

TOKEN_MUTATIONS = [
    pytest.param("DELETE", "/api/jobs/job-a-running?token=tok-share-a-running", id="cancel"),
    pytest.param("DELETE", "/api/jobs/job-a/permanent?token=tok-share-a", id="delete-permanent"),
    pytest.param("POST", "/api/jobs/job-a-failed/retry?token=tok-share-a-failed", id="retry"),
    pytest.param("GET", "/api/jobs/job-a/share?token=tok-share-a", id="share"),
]


@pytest.mark.parametrize("method,path", TOKEN_MUTATIONS)
def test_b_holding_as_share_token_cannot_change_or_reshare_the_job(app, world, method, path):
    response = inv.call(app, method, path, cookie="tok-user-b")

    assert response.status_code == 404, response.text
    assert inv.leaked(response, inv.A_SECRETS) == []
    assert world.db.writes == [] and world.db.rpcs == []
    inv.assert_nothing_of_theirs_touched(world, "user-b")


@pytest.mark.parametrize("method,path", TOKEN_MUTATIONS)
def test_a_share_token_without_a_session_changes_nothing(app, world, method, path):
    response = inv.call(app, method, path)

    assert response.status_code == 401, response.text
    assert world.db.writes == [] and world.db.rpcs == []


# ---------------------------------------------------------------------------
# CSRF protection is installed on main.app
# ---------------------------------------------------------------------------

def test_a_cross_site_request_with_as_cookie_is_refused_before_the_route(app, world):
    response = inv.call(app, "DELETE", "/api/jobs/job-a-running", cookie="tok-user-a",
                        headers={"Origin": "https://evil.example"})

    assert response.status_code == 403, response.text
    assert world.db.writes == [] and world.db.rpcs == []


def test_a_body_without_content_type_is_refused_before_the_route(app, world):
    response = inv.call(app, "DELETE", "/api/jobs/job-a-running", cookie="tok-user-a", content=b"{}")

    assert response.status_code == 415, response.text
    assert world.db.writes == [] and world.db.rpcs == []


def test_control_a_same_origin_request_reaches_the_route(app, world):
    """The refusals above come from the middleware, not from a route that refuses everything."""
    inv.call(app, "DELETE", "/api/jobs/job-a-running", cookie="tok-user-a",
             headers={"Origin": "http://testserver"})

    assert world.db.writes or world.db.rpcs


# ---------------------------------------------------------------------------
# Diagnostics stay admin-only
# ---------------------------------------------------------------------------

DIAGNOSTICS = ["/api/diagnostics/diarization", "/api/diagnostics/audio-analysis", "/api/diagnostics/status"]


@pytest.mark.parametrize("path", DIAGNOSTICS)
@pytest.mark.parametrize("cookie,headers,expected", [
    pytest.param("tok-user-b", {}, 403, id="user"),
    pytest.param(None, {}, 401, id="anonymous"),
    pytest.param(None, {"X-Internal-Key": "guessed-key"}, 401, id="guessed-internal-key"),
])
def test_diagnostics_are_admin_only(app, world, path, cookie, headers, expected):
    assert inv.call(app, "GET", path, cookie=cookie, headers=headers).status_code == expected


@pytest.mark.parametrize("path", DIAGNOSTICS)
def test_control_an_admin_reads_diagnostics(app, world, path):
    assert inv.call(app, "GET", path, cookie="tok-admin").status_code == 200
