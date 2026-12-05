"""Opening a job re-signs expiring screenshot URLs, and only the owner's open saves them.

GET /api/jobs/{id} saves re-signed screenshot URLs into the stored result_json so
the next open signs nothing. Share tokens stay read-only: a token holder gets the
re-signed URLs in the response, and nothing of the owner's is written. The control
shows the owner's own open does write, so the first test is not passing vacuously.

The fakes and fixtures come from tests/invariants/test_ownership.py, loaded under
its own module name like test_access_boundaries.py does. This file is add-only.
"""

import copy
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import pytest

from config import settings
from services.gcs_service import GCSService

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_screenshot_url_save_scope",
    Path(__file__).parent / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world

BUCKET = "test-bucket"


def _url(path, issued):
    return f"https://storage.googleapis.com/{BUCKET}/{path}?" + urlencode({
        "X-Goog-Date": issued.strftime("%Y%m%dT%H%M%SZ"),
        "X-Goog-Expires": "604800",
        "X-Goog-Signature": "sig",
    })


@pytest.fixture
def expiring_job_a(world, monkeypatch):
    signed = []

    def sign(gcs_path, expiry_seconds=None):
        signed.append(gcs_path)
        return _url(gcs_path, datetime.now(timezone.utc))

    monkeypatch.setattr(GCSService, "generate_download_signed_url", staticmethod(sign))
    monkeypatch.setattr(GCSService, "_get_credentials", classmethod(lambda cls: None))
    monkeypatch.setattr(settings, "GCS_BUCKET_NAME", BUCKET)
    monkeypatch.setattr(settings, "ENABLE_GCS_UPLOADS", True)

    # Like Postgres, a read returns a copy of the stored row.
    real_table = world.db.table

    def copying_table(name):
        query = real_table(name)
        real_execute = query.execute

        def execute():
            result = real_execute()
            result.data = copy.deepcopy(result.data)
            return result
        query.execute = execute
        return query

    monkeypatch.setattr(world.db, "table", copying_table)

    row = next(r for r in world.db.tables["jobs"] if r["id"] == "job-a")
    old = _url("screenshots/user-a/hash-a/1.00.jpg", datetime.now(timezone.utc) - timedelta(days=6))
    row["result_json"]["transcription"]["segments"][0]["screenshot_url"] = old
    return world, row, old, signed


def test_a_share_token_open_re_signs_for_the_response_and_writes_nothing(app, expiring_job_a):
    world, row, old, signed = expiring_job_a

    response = inv.call(app, "GET", "/api/jobs/job-a?token=tok-share-a", cookie="tok-user-b")

    assert response.status_code == 200, response.text
    assert signed == ["screenshots/user-a/hash-a/1.00.jpg"]
    returned = response.json()["result_json"]["transcription"]["segments"][0]["screenshot_url"]
    assert returned != old
    assert world.db.writes == []
    assert row["result_json"]["transcription"]["segments"][0]["screenshot_url"] == old


def test_control_the_owners_open_saves_the_re_signed_url_to_the_owners_row(app, expiring_job_a):
    world, row, old, _signed = expiring_job_a

    response = inv.call(app, "GET", "/api/jobs/job-a", cookie="tok-user-a")

    assert response.status_code == 200, response.text
    writes = [w for w in world.db.writes if w.table == "jobs"]
    assert [[(r["id"], r["user_id"]) for r in w.matched] for w in writes] == [[("job-a", "user-a")]]
    assert row["result_json"]["transcription"]["segments"][0]["screenshot_url"] != old
