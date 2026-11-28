"""Which image sources face_service will open, and which files it deletes afterwards.

The face-tag routes check screenshot ownership before calling face_service; this is
the second line: face_service only downloads objects from the app's own bucket, never
a path with a `..` segment or an arbitrary URL, and only deletes the temp copy it made.
"""
import os
import sys
import types

import pytest

from config import settings
from services import face_service as face_module
from services.gcs_service import GCSService

BUCKET = settings.GCS_BUCKET_NAME


@pytest.fixture
def downloads(monkeypatch, tmp_path):
    calls = []

    def download_to_temp(gcs_path, suffix=""):
        calls.append((gcs_path, suffix))
        path = tmp_path / f"downloaded{suffix}"
        path.write_bytes(b"image")
        return str(path)

    monkeypatch.setattr(GCSService, "download_to_temp", staticmethod(download_to_temp))
    return calls


@pytest.fixture
def service(monkeypatch):
    def no_model(self):
        raise AssertionError("the face model must not load for this source")

    monkeypatch.setattr(face_module.FaceService, "model", property(no_model))
    # cv2 isn't installed in the test environment; an unreadable image ends detection.
    monkeypatch.setitem(sys.modules, "cv2", types.SimpleNamespace(imread=lambda path: None))
    return face_module.FaceService()


@pytest.mark.parametrize("source", [
    pytest.param("gcs://other-bucket/screenshots/user-a/h/1.jpg", id="other-bucket"),
    pytest.param(f"gcs://{BUCKET}-evil/screenshots/user-a/h/1.jpg", id="lookalike-bucket"),
    pytest.param(f"gcs://{BUCKET}/../secrets/key.json", id="leading-dotdot"),
    pytest.param(f"gcs://{BUCKET}/screenshots/user-a/../user-b/1.jpg", id="inner-dotdot"),
    pytest.param(f"gcs://{BUCKET}/screenshots/..", id="trailing-dotdot"),
    pytest.param(f"gcs://{BUCKET}/", id="empty-path"),
    pytest.param("https://evil.example/face.jpg", id="https"),
    pytest.param("http://169.254.169.254/computeMetadata/v1/", id="http-metadata"),
    pytest.param("/nonexistent/face.jpg", id="missing-local-file"),
])
def test_refused_sources_are_never_downloaded_or_analysed(service, downloads, source):
    assert service._download_image_to_temp(source) is None
    assert service.detect_faces(source) == []
    assert service.get_face_embedding(source, (0.1, 0.1, 0.5, 0.5)) is None
    assert downloads == []


@pytest.mark.parametrize("gcs_path,suffix", [
    ("screenshots/user-a/hash-a/1.00.jpg", ".jpg"),
    ("screenshots/user-a/hash-a/frame..2.png", ".png"),
])
def test_own_bucket_objects_are_downloaded_by_their_key(service, downloads, gcs_path, suffix):
    local = service._download_image_to_temp(f"gcs://{BUCKET}/{gcs_path}")

    assert downloads == [(gcs_path, suffix)]
    assert local and os.path.isfile(local)


@pytest.mark.parametrize("call", [
    pytest.param(lambda s, src: s.detect_faces(src), id="detect"),
    pytest.param(lambda s, src: s.get_face_embedding(src, (0.1, 0.1, 0.5, 0.5)), id="embedding"),
])
def test_the_downloaded_copy_is_deleted_afterwards(service, downloads, monkeypatch, tmp_path, call):
    monkeypatch.setattr(face_module.tempfile, "gettempdir", lambda: str(tmp_path))

    call(service, f"gcs://{BUCKET}/screenshots/user-a/hash-a/1.00.jpg")

    assert len(downloads) == 1
    assert not (tmp_path / "downloaded.jpg").exists()


@pytest.mark.parametrize("call", [
    pytest.param(lambda s, src: s.detect_faces(src), id="detect"),
    pytest.param(lambda s, src: s.get_face_embedding(src, (0.1, 0.1, 0.5, 0.5)), id="embedding"),
])
def test_a_local_file_passed_in_is_used_in_place_and_never_deleted(service, downloads, monkeypatch, tmp_path, call):
    monkeypatch.setattr(face_module.tempfile, "gettempdir", lambda: str(tmp_path))
    screenshot = tmp_path / "local-screenshot.jpg"
    screenshot.write_bytes(b"image")

    assert service._download_image_to_temp(str(screenshot)) == str(screenshot)
    call(service, str(screenshot))

    assert screenshot.exists()
    assert downloads == []
