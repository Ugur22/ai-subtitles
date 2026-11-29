"""Regenerated screenshots never touch the instance's disk beyond a temp dir, and go to owner storage.

Cloud Run instances share no disk and can be replaced at any time, so
`POST /regenerate_screenshots/{video_hash}` must extract into a temporary directory, upload
through the owner-scoped media storage and leave nothing behind, never write the local
SCREENSHOTS_DIR. Checked through main.app with the in-memory fakes from
tests/invariants/test_ownership.py; who may regenerate is protected in
tests/invariants/test_screenshot_regeneration_access.py.
"""

import importlib.util
import os
import tempfile
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "ownership_invariants_for_screenshot_storage",
    Path(__file__).parent / "invariants" / "test_ownership.py",
)
inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inv)

app = inv.app
world = inv.world

A_MEDIA = "processed/user-a/a-secret-filename.mp4"


@pytest.fixture
def regeneration(world, monkeypatch, tmp_path):
    """Runs the handler from an empty working dir; downloads, extraction and uploads are recorded."""
    from services.video_service import VideoService

    cwd = tmp_path / "instance"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    seen = {"downloads": [], "output_dirs": [], "uploads": []}

    def download_to_temp(key, suffix=""):
        fd, path = tempfile.mkstemp(suffix=suffix)
        os.close(fd)
        seen["downloads"].append((key, path))
        return path

    def extract(source_url, timestamps, output_dir, video_hash, max_workers=4, progress_callback=None):
        seen["output_dirs"].append(output_dir)
        results = {}
        for ts in timestamps:
            path = os.path.join(output_dir, f"{ts:.2f}.jpg")
            Path(path).write_bytes(b"jpeg")
            results[ts] = path
        return results

    def upload_screenshots_batch(screenshot_paths, video_hash, user_id):
        assert all(Path(p).exists() for p in screenshot_paths.values()), "uploaded before the files existed"
        seen["uploads"].append((sorted(screenshot_paths), video_hash, user_id))
        return {ts: f"{inv.SHOTS}{user_id}/{video_hash}/{ts:.2f}.jpg" for ts in screenshot_paths}

    monkeypatch.setattr(world.storage, "download_to_temp", download_to_temp, raising=False)
    monkeypatch.setattr(world.storage, "upload_screenshots_batch", upload_screenshots_batch, raising=False)
    monkeypatch.setattr(VideoService, "extract_screenshots_parallel_from_url", staticmethod(extract))
    return seen


def test_screenshots_are_extracted_to_a_temp_dir_and_uploaded_to_the_owners_storage(app, world, regeneration):
    response = inv.call(app, "POST", "/regenerate_screenshots/hash-a", cookie="tok-user-a")

    assert response.status_code == 200, response.text
    assert response.json()["screenshots_generated"] == 1
    assert [key for key, _ in regeneration["downloads"]] == [A_MEDIA]
    [output_dir] = regeneration["output_dirs"]
    assert Path(output_dir).is_relative_to(tempfile.gettempdir())
    assert regeneration["uploads"] == [([0.0], "hash-a", "user-a")]

    job = next(row for row in world.db.tables["jobs"] if row["id"] == "job-a")
    [segment] = job["result_json"]["transcription"]["segments"]
    assert segment["screenshot_url"] == f"{inv.SHOTS}user-a/hash-a/0.00.jpg"


def test_nothing_is_left_on_the_instance_afterwards(app, world, regeneration):
    assert inv.call(app, "POST", "/regenerate_screenshots/hash-a", cookie="tok-user-a").status_code == 200

    [(_, media_copy)] = regeneration["downloads"]
    [output_dir] = regeneration["output_dirs"]
    assert not Path(media_copy).exists()
    assert not Path(output_dir).exists()
    # SCREENSHOTS_DIR is relative to the working directory: nothing was written under it.
    assert list(Path.cwd().iterdir()) == []


def test_nothing_is_left_when_the_upload_fails(app, world, regeneration, monkeypatch):
    def failing_upload(screenshot_paths, video_hash, user_id):
        raise RuntimeError("storage unavailable")

    monkeypatch.setattr(world.storage, "upload_screenshots_batch", failing_upload, raising=False)

    response = inv.call(app, "POST", "/regenerate_screenshots/hash-a", cookie="tok-user-a")

    assert response.status_code == 500
    [(_, media_copy)] = regeneration["downloads"]
    [output_dir] = regeneration["output_dirs"]
    assert not Path(media_copy).exists() and not Path(output_dir).exists()
    assert list(Path.cwd().iterdir()) == []
