"""A job without an owner is no access for every caller, share-token holders included.

The share-link routes accept a job's random access token in place of a session. A job whose
owner is null (legacy rows, or a deleted owner) must not be readable through its token:
- `GET /api/jobs/{id}/download/{format}` and `GET /api/jobs/{id}/video` check the token
  before any lookup, so an ownerless job's token answers 403, exactly like a wrong token.
- `GET /api/jobs/{id}/video_url`, `/screenshot_url` and `GET /api/jobs/{id}` answer 404,
  exactly like a missing job.
Either way nothing of the job is returned and no URL is signed. The controls show that an
owned job's share token still works on the same routes, so the refusals can't come from a
broken fake or an unmatched route.

The fakes and fixtures come from tests/invariants/test_ownership.py, loaded under their own
module name as tests/invariants/test_access_boundaries.py does. This file is add-only, like
the rest of invariants/.
"""

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_ownerless_share_token",
    Path(__file__).parent / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world

SHOT = f"gcs_path={inv.ORPHAN_SHOT}"
A_SHOT = f"gcs_path={inv.A_SHOT}"


def _row(world, job_id):
    return next(row for row in world.db.tables["jobs"] if row["id"] == job_id)


def test_precondition_the_shared_fixtures_mean_what_this_file_assumes(world):
    orphan = _row(world, "job-orphan")
    assert (orphan["user_id"], orphan["status"], orphan["access_token"]) == (None, "completed", "tok-share-orphan")
    assert world.storage.file_exists(orphan["gcs_path"])
    a = _row(world, "job-a")
    assert (a["user_id"], a["status"], a["access_token"]) == ("user-a", "completed", "tok-share-a")
    assert world.storage.file_exists(a["gcs_path"])
    assert world.storage.signed == []


REFUSED = [
    pytest.param("/api/jobs/job-orphan/download/srt?token=tok-share-orphan", 403, id="download"),
    pytest.param("/api/jobs/job-orphan/video?token=tok-share-orphan", 403, id="video"),
    pytest.param("/api/jobs/job-orphan/video_url?token=tok-share-orphan", 404, id="video-url"),
    pytest.param(f"/api/jobs/job-orphan/screenshot_url?{SHOT}&token=tok-share-orphan", 404,
                 id="screenshot-url"),
]


@pytest.mark.parametrize("cookie", [pytest.param(None, id="no-session"), pytest.param("tok-user-b", id="b-session")])
@pytest.mark.parametrize("path,expected", REFUSED)
def test_an_ownerless_jobs_share_token_grants_nothing(app, world, path, expected, cookie):
    response = inv.call(app, "GET", path, cookie=cookie)

    assert response.status_code == expected, response.text
    assert inv.leaked(response, inv.ORPHAN_SECRETS) == []
    assert world.storage.signed == []


def test_an_ownerless_job_is_missing_for_a_session_with_its_token(app, world):
    response = inv.call(app, "GET", "/api/jobs/job-orphan?token=tok-share-orphan", cookie="tok-user-b")

    assert response.status_code == 404, response.text
    assert inv.leaked(response, inv.ORPHAN_SECRETS) == []


def test_control_an_owned_jobs_share_token_downloads(app, world):
    response = inv.call(app, "GET", "/api/jobs/job-a/download/srt?token=tok-share-a")

    assert response.status_code == 200, response.text
    assert "A-SECRET-SRT" in response.text


@pytest.mark.parametrize("path,expected", [
    pytest.param("/api/jobs/job-a/video?token=tok-share-a", 302, id="video"),
    pytest.param("/api/jobs/job-a/video_url?token=tok-share-a", 200, id="video-url"),
    pytest.param(f"/api/jobs/job-a/screenshot_url?{A_SHOT}&token=tok-share-a", 200, id="screenshot-url"),
])
def test_control_an_owned_jobs_share_token_signs_its_media(app, world, path, expected):
    response = inv.call(app, "GET", path)

    assert response.status_code == expected, response.text
    assert world.storage.signed != []
