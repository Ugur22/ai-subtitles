"""Screenshot URLs are re-signed in parallel, saved on the owner's read, and the
daily refresh cron finishes within its deadline.

Runs through the real app (main.app) with the FakeSupabase world from
tests/invariants/test_ownership.py and a fake signer: no GCS or IAM calls.
"""

import copy
import importlib.util
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import pytest

from config import settings
from services.gcs_service import GCSService, SCREENSHOT_SIGN_CONCURRENCY

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_screenshot_url_save",
    Path(__file__).parent / "invariants" / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world

BUCKET = "test-bucket"
ADMIN = {"X-Internal-Key": inv.INTERNAL_KEY}


def gurl(path, issued, expires=604800):
    return f"https://storage.googleapis.com/{BUCKET}/{path}?" + urlencode({
        "X-Goog-Date": issued.strftime("%Y%m%dT%H%M%SZ"),
        "X-Goog-Expires": str(expires),
        "X-Goog-Signature": "sig",
    })


def now():
    return datetime.now(timezone.utc)


def expiring(path):
    return gurl(path, now() - timedelta(days=6))


def fresh(path):
    return gurl(path, now())


def is_fresh(url):
    return GCSService.screenshot_path_needing_refresh(url, now() + timedelta(days=2)) is None


class Signer:
    def __init__(self, delay=0.0):
        self.calls = []
        self.delay = delay
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()

    def __call__(self, gcs_path, expiry_seconds=None):
        with self._lock:
            self.calls.append(gcs_path)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                time.sleep(self.delay)
            return fresh(gcs_path)
        finally:
            with self._lock:
                self.active -= 1


@pytest.fixture
def signer(monkeypatch):
    fake = Signer()
    monkeypatch.setattr(GCSService, "generate_download_signed_url", staticmethod(fake))
    monkeypatch.setattr(GCSService, "_get_credentials", classmethod(lambda cls: None))
    monkeypatch.setattr(settings, "GCS_BUCKET_NAME", BUCKET)
    return fake


@pytest.fixture
def gcs_world(world, signer, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_GCS_UPLOADS", True)
    stamp = (now() - timedelta(days=1)).isoformat()
    for row in world.db.tables["jobs"]:
        row["completed_at"] = stamp if row["status"] == "completed" else None
    world.db.tables.setdefault("image_embeddings", [])
    # Like Postgres, a read returns a copy: changing it must not change the stored row.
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
    return world


def job_row(world, job_id):
    return next(row for row in world.db.tables["jobs"] if row["id"] == job_id)


def set_segments(world, job_id, urls):
    row = job_row(world, job_id)
    row["result_json"]["transcription"]["segments"] = [
        {"start": float(i), "end": float(i + 1), "text": f"line {i}", "screenshot_url": url}
        for i, url in enumerate(urls)
    ]


def segment_urls(result_json):
    return [seg.get("screenshot_url") for seg in result_json["transcription"]["segments"]]


def writes_to(world, table):
    return [w for w in world.db.writes if w.table == table and w.op == "update"]


def a_paths(n, video="hash-a"):
    return [f"screenshots/user-a/{video}/{i}.00.jpg" for i in range(n)]


# ---------------------------------------------------------------------------
# Save on read
# ---------------------------------------------------------------------------

def test_owner_open_signs_expiring_urls_once_and_saves_them(app, gcs_world, signer):
    paths = a_paths(3)
    set_segments(gcs_world, "job-a", [expiring(p) for p in paths] + [fresh("screenshots/user-a/hash-a/9.jpg")])

    first = inv.call(app, "GET", "/api/jobs/job-a", cookie="tok-user-a")

    assert first.status_code == 200, first.text
    assert sorted(signer.calls) == sorted(paths)
    assert all(is_fresh(u) for u in segment_urls(first.json()["result_json"]))
    writes = writes_to(gcs_world, "jobs")
    assert len(writes) == 1
    assert [(r["id"], r["user_id"]) for r in writes[0].matched] == [("job-a", "user-a")]
    assert segment_urls(job_row(gcs_world, "job-a")["result_json"]) == segment_urls(first.json()["result_json"])

    second = inv.call(app, "GET", "/api/jobs/job-a", cookie="tok-user-a")

    assert second.status_code == 200, second.text
    assert len(signer.calls) == 3, "the second open must make no signing calls"
    assert len(writes_to(gcs_world, "jobs")) == 1, "nothing changed, nothing written"


def test_open_with_fresh_urls_signs_and_writes_nothing(app, gcs_world, signer):
    set_segments(gcs_world, "job-a", [fresh(p) for p in a_paths(3)])

    assert inv.call(app, "GET", "/api/jobs/job-a", cookie="tok-user-a").status_code == 200

    assert signer.calls == []
    assert gcs_world.db.writes == []


def test_share_token_reader_gets_fresh_urls_but_writes_nothing(app, gcs_world, signer):
    """Share tokens are read-only: B's read of A's job re-signs for the response only."""
    set_segments(gcs_world, "job-a", [expiring(p) for p in a_paths(2)])
    stored = segment_urls(job_row(gcs_world, "job-a")["result_json"])

    response = inv.call(app, "GET", "/api/jobs/job-a?token=tok-share-a", cookie="tok-user-b")

    assert response.status_code == 200, response.text
    assert all(is_fresh(u) for u in segment_urls(response.json()["result_json"]))
    assert gcs_world.db.writes == []
    assert segment_urls(job_row(gcs_world, "job-a")["result_json"]) == stored


def test_read_refresh_stops_at_its_deadline_and_saves_what_it_signed(app, gcs_world, signer, monkeypatch):
    import routers.jobs as jobs

    monkeypatch.setattr(jobs, "READ_REFRESH_SECONDS", 0.15)
    signer.delay = 0.1
    paths = a_paths(40)
    set_segments(gcs_world, "job-a", [expiring(p) for p in paths])

    response = inv.call(app, "GET", "/api/jobs/job-a", cookie="tok-user-a")

    assert response.status_code == 200, response.text
    assert len(signer.calls) < len(paths)
    returned = segment_urls(response.json()["result_json"])
    stored = segment_urls(job_row(gcs_world, "job-a")["result_json"])
    assert 0 < sum(is_fresh(u) for u in stored) < len(paths)
    assert stored == returned, "what was signed before the deadline is saved; the rest waits"


# ---------------------------------------------------------------------------
# The merge-save helper
# ---------------------------------------------------------------------------

def test_save_replaces_only_urls_still_unchanged_and_keeps_concurrent_edits(gcs_world):
    from routers.jobs import save_screenshot_url_changes

    old = [expiring(p) for p in a_paths(2)]
    set_segments(gcs_world, "job-a", old)
    changes = {u: fresh(p) for u, p in zip(old, a_paths(2))}
    # A concurrent writer renamed a speaker and regenerated the second screenshot.
    stored = job_row(gcs_world, "job-a")["result_json"]["transcription"]["segments"]
    stored[0]["speaker"] = "Renamed"
    stored[1]["screenshot_url"] = "https://storage.googleapis.com/test-bucket/regenerated.jpg"

    assert save_screenshot_url_changes(gcs_world.db, "job-a", "user-a", changes) is True

    segments = job_row(gcs_world, "job-a")["result_json"]["transcription"]["segments"]
    assert segments[0]["speaker"] == "Renamed"
    assert segments[0]["screenshot_url"] == changes[old[0]]
    assert segments[1]["screenshot_url"].endswith("/regenerated.jpg")


@pytest.mark.parametrize("job_id,owner", [
    pytest.param("job-a", "user-b", id="other-users-id"),
    pytest.param("job-orphan", None, id="ownerless"),
    pytest.param("job-orphan", "user-a", id="ownerless-claimed-by-a"),
])
def test_save_never_writes_a_job_the_owner_id_does_not_own(gcs_world, job_id, owner):
    from routers.jobs import save_screenshot_url_changes

    old = expiring(a_paths(1)[0])
    set_segments(gcs_world, job_id, [old])

    assert save_screenshot_url_changes(gcs_world.db, job_id, owner, {old: fresh("x.jpg")}) is False
    assert gcs_world.db.writes == []


# ---------------------------------------------------------------------------
# Parallel signing
# ---------------------------------------------------------------------------

def test_signing_runs_concurrently_but_at_most_the_limit_at_a_time(signer):
    signer.delay = 0.05
    paths = [f"screenshots/u/v/{i}.jpg" for i in range(40)]

    batch = GCSService.sign_screenshot_paths(paths + paths[:5])

    assert sorted(batch.signed) == sorted(paths)
    assert len(signer.calls) == len(paths), "each distinct path is signed once"
    assert 1 < signer.max_active <= SCREENSHOT_SIGN_CONCURRENCY
    assert batch.failed == 0 and not batch.stopped


def test_signing_after_the_deadline_starts_nothing(signer):
    batch = GCSService.sign_screenshot_paths(["screenshots/u/v/1.jpg"], deadline=time.monotonic() - 1)

    assert signer.calls == []
    assert batch.stopped and batch.signed == {}


def test_signing_failures_are_counted_and_keep_the_old_url(monkeypatch, signer):
    def broken(gcs_path, expiry_seconds=None):
        raise OSError("iam down")

    monkeypatch.setattr(GCSService, "generate_download_signed_url", staticmethod(broken))
    old = expiring("screenshots/u/v/1.jpg")
    segments = [{"screenshot_url": old}]

    assert GCSService.refresh_screenshot_urls_in_segments(segments) == {}
    assert segments[0]["screenshot_url"] == old


# ---------------------------------------------------------------------------
# list_jobs stays refresh-free
# ---------------------------------------------------------------------------

def test_list_jobs_makes_no_signing_calls(app, gcs_world, signer):
    set_segments(gcs_world, "job-a", [expiring(p) for p in a_paths(3)])

    response = inv.call(app, "GET", "/api/jobs", cookie="tok-user-a")

    assert response.status_code == 200, response.text
    assert signer.calls == []
    assert gcs_world.db.writes == []


# ---------------------------------------------------------------------------
# The refresh cron
# ---------------------------------------------------------------------------

def run_cron(app):
    response = inv.call(app, "POST", "/api/jobs/refresh-screenshot-urls", headers=ADMIN)
    assert response.status_code == 200, response.text
    return response.json()


def add_images(world, user_id, video_hash, urls):
    rows = world.db.tables["image_embeddings"]
    start = len(rows)
    for i, url in enumerate(urls):
        rows.append({"id": f"img-{start + i}", "user_id": user_id, "video_hash": video_hash,
                     "screenshot_url": url})
    return rows[start:]


def test_cron_writes_nothing_when_every_url_is_fresh(app, gcs_world, signer):
    set_segments(gcs_world, "job-a", [fresh(p) for p in a_paths(3)])
    add_images(gcs_world, "user-a", "hash-a", [fresh(p) for p in a_paths(3)])

    summary = run_cron(app)

    assert signer.calls == []
    assert gcs_world.db.writes == []
    assert summary["refreshed_jobs"] == 0 and summary["refreshed_image_rows"] == 0
    assert summary["failed"] == 0 and summary["stopped_early"] is False


def test_cron_skips_fresh_image_rows_and_signs_each_frame_once(app, gcs_world, signer):
    paths = a_paths(4)
    set_segments(gcs_world, "job-a", [expiring(p) for p in paths[:2]] + [fresh(p) for p in paths[2:]])
    images = add_images(gcs_world, "user-a", "hash-a",
                        [expiring(paths[0]), expiring(paths[3]), fresh(paths[1])])
    fresh_image_url = images[2]["screenshot_url"]

    summary = run_cron(app)

    assert sorted(signer.calls) == sorted([paths[0], paths[1], paths[3]])
    assert summary["refreshed_jobs"] == 1 and summary["refreshed_image_rows"] == 2
    assert summary["stopped_early"] is False
    assert all(is_fresh(u) for u in segment_urls(job_row(gcs_world, "job-a")["result_json"]))
    assert all(is_fresh(row["screenshot_url"]) for row in images)
    assert images[2]["screenshot_url"] == fresh_image_url
    for write in writes_to(gcs_world, "image_embeddings"):
        assert [r["user_id"] for r in write.matched] == ["user-a"]
    for write in writes_to(gcs_world, "jobs"):
        assert [(r["id"], r["user_id"]) for r in write.matched] == [("job-a", "user-a")]


def test_cron_stops_at_the_deadline_inside_the_image_rows(app, gcs_world, signer, monkeypatch):
    import routers.jobs as jobs

    monkeypatch.setattr(jobs, "CRON_REFRESH_SECONDS", 0.5)
    images = add_images(gcs_world, "user-a", "hash-a", [expiring(p) for p in a_paths(20)])
    real_table = gcs_world.db.table

    def slow_image_updates(name):
        query = real_table(name)
        if name == "image_embeddings":
            real_execute = query.execute

            def execute():
                if query.op == "update":
                    time.sleep(0.1)
                return real_execute()
            query.execute = execute
        return query

    monkeypatch.setattr(gcs_world.db, "table", slow_image_updates)
    started = time.monotonic()

    summary = run_cron(app)

    assert time.monotonic() - started < 2.0
    assert summary["stopped_early"] is True
    assert 0 < summary["refreshed_image_rows"] < len(images)


def test_cron_reaches_a_newer_job_past_a_full_page_of_older_ones(app, gcs_world, signer, monkeypatch):
    monkeypatch.setattr(settings, "URL_REFRESH_BATCH_SIZE", 2)
    older = (now() - timedelta(days=3)).isoformat()
    for row in gcs_world.db.tables["jobs"]:
        if row["completed_at"]:
            row["completed_at"] = older
    completed = [r for r in gcs_world.db.tables["jobs"] if r["completed_at"] and r["user_id"]]
    assert len(completed) > 2, "the older jobs must fill more than one page"
    new_paths = [f"screenshots/user-a/hash-new/{i}.jpg" for i in range(2)]
    gcs_world.db.tables["jobs"].append({
        **inv._job("job-new", "user-a", "hash-new", "completed", "A-SECRET", "tok-share-new",
                   "new.mp4", "processed/user-a/new.mp4"),
        "completed_at": now().isoformat(),
    })
    set_segments(gcs_world, "job-new", [expiring(p) for p in new_paths])

    summary = run_cron(app)

    assert sorted(signer.calls) == sorted(new_paths)
    assert summary["refreshed_jobs"] == 1 and summary["stopped_early"] is False
    assert all(is_fresh(u) for u in segment_urls(job_row(gcs_world, "job-new")["result_json"]))
