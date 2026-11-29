from collections import Counter
from pathlib import Path

import pytest
from fastapi.routing import APIRoute


BACKEND = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def app():
    import main
    return main.app


def _contracts(app):
    return [(method, route.path) for route in app.routes if isinstance(route, APIRoute)
            for method in route.methods if method != "HEAD"]


def test_registered_route_contracts_are_unique(app):
    # FastAPI keeps both registrations of a (method, path) and silently serves the first.
    contracts = _contracts(app)
    duplicates = {contract: n for contract, n in Counter(contracts).items() if n > 1}

    assert duplicates == {}
    assert ("GET", "/") in contracts


def test_legacy_transcription_routes_are_gone(app):
    assert [contract for contract in _contracts(app) if contract[1].startswith("/transcribe")] == []


def test_no_public_file_mount_and_only_the_known_middleware_is_installed(app):
    # Media and screenshots are served only through owner-checked routes, never a static mount.
    assert [route.path for route in app.routes if not hasattr(route, "methods")] == []
    # A new middleware (e.g. one buffering upload bodies, as the removed LargeUploadMiddleware did)
    # is a deliberate change to this list.
    assert {m.cls.__name__ for m in app.user_middleware} == {
        "CSRFProtectionMiddleware", "CORSMiddleware", "TokenRefreshMiddleware",
    }


def test_screenshot_regeneration_uses_owner_scoped_media_storage():
    source = (BACKEND / "routers" / "transcription.py").read_text()
    start = source.index("async def regenerate_screenshots_for_video")
    end = source.index("\n\ndef create_silent_segments_for_gaps", start)
    endpoint = source[start:end]

    assert "get_media_storage" in endpoint
    assert "media_storage.download_to_temp" in endpoint
    assert "media_storage.upload_screenshots_batch" in endpoint
    assert "user_id=user_id" in endpoint
    assert "gcs_service" not in endpoint
    assert "tempfile.mkdtemp" in endpoint
    assert "SCREENSHOTS_DIR" not in endpoint


def test_media_urls_never_point_at_a_static_path():
    transcription_source = (BACKEND / "routers" / "transcription.py").read_text()
    chat_source = "\n".join(
        path.read_text()
        for path in [BACKEND / "routers" / "chat.py", *sorted((BACKEND / "services" / "chat").rglob("*.py"))]
    )
    visual_refs_source = (BACKEND / "services" / "chat" / "visual_refs.py").read_text()
    worker_source = (BACKEND / "services" / "background_worker.py").read_text()

    assert "/static" not in transcription_source
    assert "/static" not in chat_source
    assert 'os.path.join("static", "screenshots")' not in worker_source
    assert "tempfile.mkdtemp" in worker_source
    assert "_owner_scoped_screenshot_url" in visual_refs_source
    assert "storage.is_owned_screenshot_key" in visual_refs_source
    assert "_refresh_owned_screenshot_urls" in transcription_source
