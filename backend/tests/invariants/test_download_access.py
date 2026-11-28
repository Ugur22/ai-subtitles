"""Downloading a job's SRT/VTT/JSON, checked through the HTTP API of the real app (main.app).

Two routes:
- `GET /api/jobs/{id}/result/{format}`: the owner, with their session and no share token.
  Anyone else (another user, the admin, a share token, an ownerless job) gets exactly
  the answer of a missing job, and nothing of the job's content.
- `GET /api/jobs/{id}/download/{format}`: holders of the job's share link. The token
  is what grants access, whoever presents it.

The fakes and fixtures come from tests/invariants/test_ownership.py, loaded under their
own module name as tests/invariants/test_access_boundaries.py does. This file is
add-only, like the rest of invariants/.
"""

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_download_access",
    Path(__file__).parent / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world

FORMATS = [
    pytest.param("srt", "A-SECRET-SRT", id="srt"),
    pytest.param("vtt", "A-SECRET-VTT", id="vtt"),
    pytest.param("json", "A-SECRET-TEXT", id="json"),
]
SECRETS = inv.A_SECRETS + inv.ORPHAN_SECRETS


def _row(world, job_id):
    return next(row for row in world.db.tables["jobs"] if row["id"] == job_id)


def test_precondition_the_shared_fixtures_mean_what_this_file_assumes(world):
    a = _row(world, "job-a")
    assert (a["user_id"], a["status"], a["access_token"]) == ("user-a", "completed", "tok-share-a")
    assert "A-SECRET-SRT" in a["result_srt"] and "A-SECRET-VTT" in a["result_vtt"]
    assert _row(world, "job-orphan")["user_id"] is None
    assert _row(world, "job-a-running")["status"] == "processing"
    assert not any(row["id"] == "job-missing" for row in world.db.tables["jobs"])
    assert inv.USERS == {"tok-user-a": "user-a", "tok-user-b": "user-b", "tok-admin": "admin"}


# ---------------------------------------------------------------------------
# The owner's route: session only
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("fmt,content", FORMATS)
def test_owner_downloads_their_result_with_the_session_alone(app, world, fmt, content):
    response = inv.call(app, "GET", f"/api/jobs/job-a/result/{fmt}", cookie="tok-user-a")

    assert response.status_code == 200, response.text
    assert content in response.text
    assert response.headers["content-disposition"].startswith("attachment;")
    assert world.db.writes == [] and world.db.rpcs == []


REFUSED = [
    pytest.param("tok-user-b", "job-a", "", id="b-on-as-job"),
    pytest.param("tok-user-b", "job-a", "?token=tok-share-a", id="b-with-as-share-token"),
    pytest.param("tok-admin", "job-a", "", id="admin-on-as-job"),
    pytest.param("tok-user-a", "job-orphan", "", id="a-on-ownerless-job"),
    pytest.param("tok-user-b", "job-orphan", "?token=tok-share-orphan", id="b-with-ownerless-token"),
    pytest.param("tok-admin", "job-orphan", "", id="admin-on-ownerless-job"),
]


@pytest.mark.parametrize("fmt,_content", FORMATS)
@pytest.mark.parametrize("cookie,job_id,query", REFUSED)
def test_anyone_but_the_owner_gets_exactly_a_missing_job(app, world, cookie, job_id, query, fmt, _content):
    missing = inv.call(app, "GET", f"/api/jobs/job-missing/result/{fmt}{query}", cookie=cookie)
    assert missing.status_code == 404, missing.text

    refused = inv.call(app, "GET", f"/api/jobs/{job_id}/result/{fmt}{query}", cookie=cookie)

    assert (refused.status_code, refused.json()) == (missing.status_code, missing.json())
    assert inv.leaked(refused, SECRETS) == []
    assert world.db.writes == [] and world.db.rpcs == []


@pytest.mark.parametrize("query", ["", "?token=tok-share-a"])
def test_the_owner_route_needs_a_session_even_with_a_share_token(app, world, query):
    response = inv.call(app, "GET", f"/api/jobs/job-a/result/srt{query}")

    assert response.status_code == 401, response.text
    assert inv.leaked(response, SECRETS) == []


def test_an_unfinished_job_has_no_result_to_download(app, world):
    response = inv.call(app, "GET", "/api/jobs/job-a-running/result/srt", cookie="tok-user-a")

    assert response.status_code == 400, response.text
    assert inv.leaked(response, ("A-SECRET-SRT",)) == []


def test_an_unknown_format_is_refused(app, world):
    response = inv.call(app, "GET", "/api/jobs/job-a/result/pdf", cookie="tok-user-a")

    assert response.status_code == 400, response.text
    assert inv.leaked(response, SECRETS) == []


# ---------------------------------------------------------------------------
# The share-link route: the token grants access, whoever presents it
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cookie", [
    pytest.param(None, id="anonymous"),
    pytest.param("tok-user-b", id="another-user"),
])
def test_a_share_link_still_downloads_for_whoever_holds_it(app, world, cookie):
    response = inv.call(app, "GET", "/api/jobs/job-a/download/srt?token=tok-share-a", cookie=cookie)

    assert response.status_code == 200, response.text
    assert "A-SECRET-SRT" in response.text


@pytest.mark.parametrize("query", ["", "?token=tok-share-b"])
def test_the_share_link_route_still_needs_this_jobs_token(app, world, query):
    response = inv.call(app, "GET", f"/api/jobs/job-a/download/srt{query}", cookie="tok-user-a")

    assert 400 <= response.status_code < 500, response.text
    assert inv.leaked(response, SECRETS) == []
