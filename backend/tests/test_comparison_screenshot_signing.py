import asyncio
import json
import re
from types import SimpleNamespace

import pytest

import services.image_embedding_service as image_embedding_module
import services.media_storage as media_storage_module
import services.supabase_service as supabase_module
from config import settings
from services.chat.comparison import appearances as appearances_module
from services.chat.comparison import handler
from services.chat.comparison.intent import ComparisonIntent
from services.chat.context import _chat_user_id

USER, OTHER, HASH = "alice", "mallory", "video-hash"
REFERENCE = [1.0, 0.0]
SIGNED = "https://signed.example/"


def _key(owner, seconds):
    return f"screenshots/{owner}/{HASH}/{seconds:.2f}.jpg"


def _alice_faces():
    faces = [
        {"id": f"img-{i:04d}", "start_time": 600.0 + i * 3.0, "similarity": round(0.95 - i * 0.0003, 6),
         "screenshot_url": _key(USER, 600.0 + i * 3.0)}
        for i in range(1200)
    ]
    faces.append({"id": "img-stolen", "start_time": 300.0, "similarity": 0.99,
                  "screenshot_url": _key(OTHER, 300.0)})
    return faces


class _CountingStorage:
    def __init__(self, fail=False):
        self.signed, self.fail = [], fail

    def parse_screenshot_key(self, reference):
        return reference.split("?", 1)[0] if reference and reference.startswith("screenshots/") else None

    def is_owned_screenshot_key(self, object_key, user_id, video_hash, allow_legacy=False):
        return object_key.startswith(f"screenshots/{user_id}/{video_hash}/")

    def generate_download_url(self, object_key, expiry_seconds=None):
        self.signed.append(object_key)
        if self.fail:
            raise FileNotFoundError(object_key)
        return f"{SIGNED}{object_key}?sig=1"


class _Supabase:
    def __init__(self, faces, tags):
        self.faces, self.tags = faces, tags

    def rpc(self, name, params):
        assert name == "match_faces_by_embedding" and params["p_user_id"] == USER
        rows = sorted(
            ({"image_embedding_id": f["id"], "start_time": f["start_time"], "end_time": f["start_time"] + 1.0,
              "similarity": f["similarity"]} for f in self.faces if f["similarity"] >= params["similarity_threshold"]),
            key=lambda r: (-r["similarity"], r["image_embedding_id"]),
        )
        return _Rows(rows)

    def table(self, name):
        return _Query(self, name)


class _Rows:
    def __init__(self, rows):
        self.rows, self.window = rows, None

    def order(self, *args, **kwargs):
        return self

    def range(self, start, end):
        self.window = (start, end)
        return self

    def execute(self):
        start, end = self.window
        return SimpleNamespace(data=self.rows[start:end + 1][:1000])


class _Query:
    def __init__(self, client, name):
        self.client, self.name, self.filters = client, name, {}

    def select(self, columns):
        return self

    def eq(self, column, value):
        self.filters[column] = {value}
        return self

    def in_(self, column, values):
        self.filters[column] = set(values)
        return self

    def execute(self):
        assert self.filters.get("user_id") == {USER}
        if self.name == "face_tags":
            return SimpleNamespace(data=self.client.tags)
        rows = []
        for face in self.client.faces:
            if self.name == "image_embeddings":
                row = {"id": face["id"], "start_time": face["start_time"], "end_time": face["start_time"] + 1.0,
                       "speaker": None, "screenshot_url": face["screenshot_url"], "embedding": [0.5, 0.5]}
                wanted = self.filters.get("id")
            else:
                row = {"image_embedding_id": face["id"], "face_embedding": None, "bbox": {"x": 0.1},
                       "start_time": face["start_time"], "end_time": face["start_time"] + 1.0}
                wanted = self.filters.get("image_embedding_id")
            if wanted is None or face["id"] in wanted:
                rows.append(row)
        return SimpleNamespace(data=rows)


class _VisionProvider:
    max_vision_images = 6

    def __init__(self):
        self.image_paths = None

    def supports_vision(self):
        return True

    async def generate_with_images(self, messages, image_paths, temperature, max_tokens):
        self.image_paths = image_paths
        return "prose"


def _setup(monkeypatch, storage):
    tags = [
        {"screenshot_url": _key(USER, 650.0), "bbox_x": None, "bbox_y": None, "bbox_w": None, "bbox_h": None,
         "embedding": REFERENCE},
        {"screenshot_url": _key(OTHER, 700.0), "bbox_x": None, "bbox_y": None, "bbox_w": None, "bbox_h": None,
         "embedding": REFERENCE},
    ]
    client = _Supabase(_alice_faces(), tags)
    provider = _VisionProvider()

    async def get_provider(*args, **kwargs):
        return provider

    monkeypatch.setattr(image_embedding_module, "supabase", lambda: client)
    monkeypatch.setattr(supabase_module, "supabase", lambda: client)
    monkeypatch.setattr(media_storage_module, "get_media_storage", lambda: storage)
    monkeypatch.setattr(settings, "FACE_PRESENCE_SIMILARITY_THRESHOLD", 0.5)
    monkeypatch.setattr(settings, "FACE_PRESENCE_COMPARISON_THRESHOLD", 0.38)
    monkeypatch.setattr(appearances_module, "_load_speaker_reference_embedding", lambda vh, name: REFERENCE)
    monkeypatch.setattr(appearances_module, "get_transcription_from_any_source", lambda vh: {})
    monkeypatch.setattr(handler, "get_transcription_from_any_source", lambda vh: {})
    monkeypatch.setattr(handler, "_get_chat_provider", get_provider)
    return provider


def _compare():
    request = SimpleNamespace(
        question="How does Bianca look at the start versus the end?", video_hash=HASH, provider="grok",
        custom_instructions=None, model=None, reasoning_effort=None,
    )
    token = _chat_user_id.set(USER)
    try:
        return asyncio.run(handler._handle_person_comparison(None, request, ComparisonIntent(person_name="Bianca")))
    finally:
        _chat_user_id.reset(token)


def _answer_json(answer):
    return json.loads(re.search(r"```json\n(.*?)\n```", answer, re.S).group(1))


def test_a_comparison_signs_only_the_screenshots_it_shows_or_sends(monkeypatch):
    storage = _CountingStorage()
    provider = _setup(monkeypatch, storage)

    response = _compare()

    metadata = _answer_json(response["answer"])
    returned = [metadata["frame_a"]["url"], metadata["frame_b"]["url"], *(f["url"] for f in metadata["timeline"])]
    shown_or_sent = set(returned) | set(provider.image_paths)
    assert len(provider.image_paths) >= 2
    assert all(url.startswith(f"{SIGNED}screenshots/{USER}/{HASH}/") for url in shown_or_sent)
    assert len(storage.signed) <= len(shown_or_sent)
    assert len(storage.signed) == len(set(storage.signed))
    assert "screenshot_key" not in response["answer"]
    assert "screenshots/" not in re.sub(r"https://signed\.example/\S+?\?sig=1", "", response["answer"])


def test_another_owners_screenshot_is_never_kept_or_signed(monkeypatch):
    storage = _CountingStorage()
    _setup(monkeypatch, storage)

    token = _chat_user_id.set(USER)
    try:
        rows = asyncio.run(appearances_module._load_person_appearances_with_fallback(HASH, "Bianca"))
    finally:
        _chat_user_id.reset(token)

    assert rows
    assert not [r for r in rows if r["image_embedding_id"] == "img-stolen"]
    assert not [r for r in rows if OTHER in r["screenshot_key"]]
    assert storage.signed == []


def test_without_a_chat_user_nothing_loads_or_signs(monkeypatch):
    storage = _CountingStorage()
    _setup(monkeypatch, storage)

    rows = asyncio.run(appearances_module._load_person_appearances_with_fallback(HASH, "Bianca"))

    assert rows == []
    assert storage.signed == []


def test_an_unsignable_frame_answers_without_the_key(monkeypatch):
    storage = _CountingStorage(fail=True)
    provider = _setup(monkeypatch, storage)

    response = _compare()

    assert response["answer"] == "The comparison screenshots could not be loaded. Try again in a moment."
    assert provider.image_paths is None


@pytest.mark.parametrize("owner", [OTHER, None])
def test_signing_rechecks_ownership(monkeypatch, owner):
    from services.chat.visual_refs import _signed_screenshot_url

    storage = _CountingStorage()
    monkeypatch.setattr(media_storage_module, "get_media_storage", lambda: storage)
    token = _chat_user_id.set(owner)
    try:
        assert _signed_screenshot_url(_key(USER, 10.0), HASH) is None
    finally:
        _chat_user_id.reset(token)
    assert storage.signed == []


def test_unsignable_timeline_frames_are_dropped_and_the_answer_still_comes(monkeypatch):
    _setup(monkeypatch, _CountingStorage())
    first = _answer_json(_compare()["answer"])
    pair_keys = {first[f]["url"][len(SIGNED):].split("?", 1)[0] for f in ("frame_a", "frame_b")}

    class _PairOnlyStorage(_CountingStorage):
        def generate_download_url(self, object_key, expiry_seconds=None):
            if object_key not in pair_keys:
                self.signed.append(object_key)
                raise FileNotFoundError(object_key)
            return super().generate_download_url(object_key, expiry_seconds)

    provider = _setup(monkeypatch, _PairOnlyStorage())
    metadata = _answer_json(_compare()["answer"])

    assert len(first["timeline"]) > 2
    timeline = {f["url"] for f in metadata["timeline"]}
    assert timeline == {metadata["frame_a"]["url"], metadata["frame_b"]["url"]}
    assert provider.image_paths == [metadata["frame_a"]["url"], metadata["frame_b"]["url"]]


def test_the_swap_endpoint_answers_503_without_the_key(monkeypatch):
    import middleware.quota as quota
    import model_preloader
    from fastapi import HTTPException
    from models import ComparisonSwapRequest
    from routers import chat

    async def appearances(video_hash, person):
        return [
            {"screenshot_key": _key(USER, 10.0), "start_time": 10.0, "similarity": 0.9},
            {"screenshot_key": _key(USER, 90.0), "start_time": 90.0, "similarity": 0.9},
        ]

    async def unsignable(*args, **kwargs):
        raise handler.ComparisonScreenshotsUnavailable()

    monkeypatch.setattr(chat, "LLM_AVAILABLE", True)
    monkeypatch.setattr(quota, "check_can_chat", lambda profile: None)
    monkeypatch.setattr(model_preloader, "models_ready", lambda: True)
    monkeypatch.setattr(chat, "_authorize_video", lambda request, video_hash: (USER, {}))
    monkeypatch.setattr(chat, "_load_person_appearances_with_fallback", appearances)
    monkeypatch.setattr(chat, "_video_duration_seconds", lambda vh, rows: 100.0)
    monkeypatch.setattr(chat, "_run_person_comparison_llm", unsignable)
    request = SimpleNamespace(state=SimpleNamespace(profile={"id": USER}))
    body = ComparisonSwapRequest(video_hash=HASH, person="Bianca", frame_a_seconds=10.0, frame_b_seconds=90.0,
                                 question="How does Bianca change?")

    with pytest.raises(HTTPException) as raised:
        asyncio.run(chat.swap_comparison_frame.__wrapped__(request, body))

    assert raised.value.status_code == 503
    assert raised.value.detail == "The comparison screenshots could not be loaded."
