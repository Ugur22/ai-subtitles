"""Screenshot regeneration only ever works on the caller's own job, checked through main.app.

`POST /regenerate_screenshots/{video_hash}` downloads the job's media, uploads new
screenshots and rewrites the job's result. Here another user's hash, the admin, a
share token and an ownerless job all get exactly the answer of a hash that doesn't
exist: no download, no signed URL, no write. The answer must match a missing hash
exactly, so the route can't confirm that someone else's video exists (an unscoped
lookup would still be stopped later by the media-ownership check, but with a 403
that does confirm it).

The fakes come from tests/invariants/test_ownership.py, loaded under their own
module name as tests/invariants/test_access_boundaries.py does. This file is
add-only, like the rest of invariants/.
"""

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_screenshot_regeneration",
    Path(__file__).parent / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world

A_MEDIA = "processed/user-a/a-secret-filename.mp4"
B_MEDIA = "processed/user-b/b-own.mp4"
B_SHARED_MEDIA = "processed/user-b/shared.mp4"


class _Downloaded(Exception):
    pass


@pytest.fixture
def regen(world, monkeypatch):
    """A's completed jobs on their own hashes; downloads are recorded and stop the route."""
    world.db.tables["jobs"].extend([
        # A's job on A's own media.
        inv._job("job-a-regen", "user-a", "hash-a-regen", "completed", "A-SECRET", "tok-share-a-regen",
                 "a-secret-filename-regen.mp4", A_MEDIA),
        # A's job pointing at media B owns: an unscoped lookup would pass B's media check here.
        inv._job("job-a-regen-b-media", "user-a", "hash-a-regen-b-media", "completed", "A-SECRET",
                 "tok-share-a-regen-b-media", "a-secret-filename-regen-b-media.mp4", B_MEDIA),
    ])
    world.storage.objects.update({"processed/user-a/shared.mp4", B_SHARED_MEDIA})
    world.downloaded = []

    def download_to_temp(key, suffix=""):
        world.downloaded.append(key)
        raise _Downloaded(key)

    monkeypatch.setattr(world.storage, "download_to_temp", download_to_temp, raising=False)
    return world


def _row(world, job_id):
    return next(row for row in world.db.tables["jobs"] if row["id"] == job_id)


def test_precondition_the_fixtures_mean_what_this_file_assumes(regen):
    expected = {
        "job-a-regen": ("user-a", "hash-a-regen", "completed", A_MEDIA),
        "job-a-regen-b-media": ("user-a", "hash-a-regen-b-media", "completed", B_MEDIA),
        "job-b": ("user-b", "hash-b", "completed", B_MEDIA),
        "job-a-shared": ("user-a", "hash-shared", "completed", "processed/user-a/shared.mp4"),
        "job-b-shared": ("user-b", "hash-shared", "completed", B_SHARED_MEDIA),
        "job-orphan": (None, "hash-orphan", "completed", "processed/orphan/orphan.mp4"),
    }
    for job_id, (owner, video_hash, status, media) in expected.items():
        row = _row(regen, job_id)
        assert (row["user_id"], row["video_hash"], row["status"], row["gcs_path"]) == (owner, video_hash, status, media)
        assert row["result_json"]["transcription"]["segments"], job_id
        assert media in regen.storage.objects, media
    assert not any(row["video_hash"] == "hash-missing" for row in regen.db.tables["jobs"])
    assert inv.USERS["tok-admin"] == "admin"
    assert {p["id"] for p in regen.db.tables["user_profiles"] if p["is_admin"]} == {"admin"}


REFUSED = [
    pytest.param("tok-user-b", "hash-a-regen", "", id="b-on-as-job"),
    pytest.param("tok-user-b", "hash-a-regen", "?token=tok-share-a-regen", id="b-with-as-share-token"),
    pytest.param("tok-user-b", "hash-a-regen-b-media", "", id="b-on-as-job-with-b-media"),
    pytest.param("tok-admin", "hash-a-regen", "", id="admin-on-as-job"),
    pytest.param("tok-user-a", "hash-orphan", "", id="a-on-ownerless-job"),
    pytest.param("tok-user-b", "hash-orphan", "", id="b-on-ownerless-job"),
    pytest.param("tok-admin", "hash-orphan", "", id="admin-on-ownerless-job"),
]


@pytest.mark.parametrize("cookie,video_hash,query", REFUSED)
def test_another_users_screenshots_are_never_regenerated(app, regen, cookie, video_hash, query):
    missing = inv.call(app, "POST", f"/regenerate_screenshots/hash-missing{query}", cookie=cookie)
    assert missing.status_code == 404, missing.text

    refused = inv.call(app, "POST", f"/regenerate_screenshots/{video_hash}{query}", cookie=cookie)

    assert (refused.status_code, refused.json()) == (missing.status_code, missing.json())
    assert inv.leaked(refused, inv.A_SECRETS + inv.ORPHAN_SECRETS) == []
    assert regen.downloaded == []
    assert regen.storage.signed == [] and regen.storage.deleted == []
    assert regen.db.writes == [] and regen.db.rpcs == []


@pytest.mark.parametrize("query", ["", "?token=tok-share-a-regen"])
def test_regeneration_without_a_session_is_401(app, regen, query):
    response = inv.call(app, "POST", f"/regenerate_screenshots/hash-a-regen{query}")

    assert response.status_code == 401, response.text
    assert regen.downloaded == []
    assert regen.db.writes == [] and regen.db.rpcs == []


@pytest.mark.parametrize("cookie,video_hash,media", [
    pytest.param("tok-user-a", "hash-a-regen", A_MEDIA, id="a-own-job"),
    pytest.param("tok-user-b", "hash-b", B_MEDIA, id="b-own-job"),
    pytest.param("tok-user-b", "hash-shared", B_SHARED_MEDIA, id="b-own-job-on-a-hash-a-also-has"),
])
def test_control_the_owner_reaches_the_download_of_their_own_media(app, regen, cookie, video_hash, media):
    """The refusals above are the ownership scoping, not a route that fails for that caller."""
    inv.call(app, "POST", f"/regenerate_screenshots/{video_hash}", cookie=cookie)

    assert regen.downloaded == [media]
