"""The chat comparison path reads every face match of a long film (ADR 0007, ADR 0008)."""
import asyncio
import math
from types import SimpleNamespace

import pytest

import services.image_embedding_service as image_embedding_module
import services.supabase_service as supabase_module
from config import settings
from services.chat.comparison import appearances as appearances_module
from services.chat.context import _chat_user_id

USER, OTHER, HASH = "alice", "mallory", "video-hash"
LAST_START = 4375.0
REFERENCE = [1.0, 0.0]


def _face_vector(similarity: float) -> list[float]:
    # Cosine with REFERENCE equals `similarity`, so the local recompute agrees with the RPC.
    return [similarity, math.sqrt(1.0 - similarity * similarity)]


def _alice_faces():
    """1,200 faces whose match weakens over the film, as in ADR 0007's measurement: the
    late scene ranks about 1,126th, past both the old 500 cut and the 400 face-row cap."""
    faces = [
        {"user_id": USER, "image_embedding_id": f"img-{i:04d}", "start_time": 600.0 + i * 3.0,
         "similarity": round(0.95 - i * 0.0004, 6)}
        for i in range(1200)
    ]
    faces.append({"user_id": USER, "image_embedding_id": "img-last", "start_time": LAST_START,
                  "similarity": 0.5001})
    return faces


def _mallory_faces():
    # Another owner's video with the same hash and stronger matches: must never surface.
    return [
        {"user_id": OTHER, "image_embedding_id": f"mal-{i:03d}", "start_time": 10.0 + i,
         "similarity": 0.99}
        for i in range(50)
    ]


class _FakeSupabase:
    """Applies only the filters the code asks for, so a missing owner filter returns mallory's rows."""

    def __init__(self, faces):
        self.faces = faces
        self.rpc_calls, self.table_calls = [], []

    def rpc(self, name, params):
        assert name == "match_faces_by_embedding"
        self.rpc_calls.append(params)
        rows = [
            {"image_embedding_id": f["image_embedding_id"], "start_time": f["start_time"],
             "end_time": f["start_time"] + 1.0, "similarity": f["similarity"]}
            for f in self.faces
            if f["user_id"] == params.get("p_user_id", f["user_id"])
            and f["similarity"] >= params["similarity_threshold"]
        ]
        rows.sort(key=lambda r: -r["similarity"])
        limit = params.get("match_limit", 500)
        return _RpcRequest(rows[: max(limit, 0) if limit is not None else 0])

    def table(self, name):
        return _TableQuery(self, name)


class _RpcRequest:
    def __init__(self, rows):
        self.rows, self.keys, self.window = rows, [], None

    def order(self, column, desc=False):
        self.keys.append((column, desc))
        return self

    def range(self, start, end):
        self.window = (start, end)
        return self

    def execute(self):
        rows = self.rows
        for column, desc in reversed(self.keys):
            rows = sorted(rows, key=lambda r: r[column], reverse=desc)
        if self.window:
            start, end = self.window
            rows = rows[start:end + 1]
        return SimpleNamespace(data=rows[:1000])


class _TableQuery:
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
        self.client.table_calls.append((self.name, self.filters))
        rows = []
        for face in self.client.faces:
            if self.name == "image_embeddings":
                row = {"id": face["image_embedding_id"], "user_id": face["user_id"], "video_hash": HASH,
                       "start_time": face["start_time"], "end_time": face["start_time"] + 1.0,
                       "speaker": None, "screenshot_url": f"shot/{face['image_embedding_id']}",
                       "embedding": [0.5, 0.5]}
            else:
                row = {"image_embedding_id": face["image_embedding_id"], "user_id": face["user_id"],
                       "video_hash": HASH, "face_embedding": _face_vector(face["similarity"]),
                       "bbox": {"x": 0.1}, "start_time": face["start_time"],
                       "end_time": face["start_time"] + 1.0}
            if all(row.get(column) in allowed for column, allowed in self.filters.items()):
                rows.append(row)
        return SimpleNamespace(data=rows)


@pytest.fixture
def client(monkeypatch):
    fake = _FakeSupabase(_alice_faces() + _mallory_faces())
    monkeypatch.setattr(image_embedding_module, "supabase", lambda: fake)
    monkeypatch.setattr(supabase_module, "supabase", lambda: fake)
    monkeypatch.setattr(settings, "FACE_PRESENCE_SIMILARITY_THRESHOLD", 0.5)
    monkeypatch.setattr(settings, "FACE_PRESENCE_COMPARISON_THRESHOLD", 0.38)
    monkeypatch.setattr(appearances_module, "_load_speaker_reference_embedding", lambda vh, name: REFERENCE)
    monkeypatch.setattr(appearances_module, "_owner_scoped_screenshot_url", lambda url, vh: url)
    return fake


def _appearances():
    token = _chat_user_id.set(USER)
    try:
        return asyncio.run(appearances_module._load_person_appearances(HASH, "Bianca"))
    finally:
        _chat_user_id.reset(token)


def _ids(rows):
    return [row["image_embedding_id"] for row in rows]


def test_a_long_films_late_scene_is_an_appearance(client):
    rows = _appearances()

    by_id = {row["image_embedding_id"]: row for row in rows}
    assert "img-last" in by_id
    assert by_id["img-last"]["start_time"] == LAST_START
    assert by_id["img-last"]["scene_embedding"] == [0.5, 0.5]
    assert "img-0000" in by_id
    # Every confident image, plus the strongest 15 faint ones.
    confident = [f for f in _alice_faces() if f["similarity"] >= 0.5]
    assert len(rows) == len(confident) + appearances_module.FAINT_FRAME_CAP


def test_another_owners_faces_never_surface(client):
    rows = _appearances()

    assert not [i for i in _ids(rows) if i.startswith("mal-")]
    assert all(call["p_user_id"] == USER for call in client.rpc_calls)
    assert all(filters.get("user_id") == {USER} for _, filters in client.table_calls)


def test_face_rows_load_for_a_bounded_set_that_reaches_the_end_of_the_film(client):
    rows = _appearances()

    with_face = [row for row in rows if row["face_embedding"]]
    assert len(with_face) <= appearances_module._FACE_ROWS_MAX_IMAGES
    assert "img-0000" in _ids(with_face)
    last_tenth = 600.0 + (LAST_START - 600.0) * 0.9
    assert any(row["start_time"] >= last_tenth for row in with_face)
    face_requests = [f for name, f in client.table_calls if name == "image_face_presence"]
    assert sum(len(f["image_embedding_id"]) for f in face_requests) <= appearances_module._FACE_ROWS_MAX_IMAGES


def test_faint_matches_past_the_cap_are_never_loaded(client):
    _appearances()

    faint = sorted(
        (f for f in _alice_faces() if 0.38 <= f["similarity"] < 0.5),
        key=lambda f: -f["similarity"],
    )
    dropped = {f["image_embedding_id"] for f in faint[appearances_module.FAINT_FRAME_CAP:]}
    requested = set().union(*(f.get("id", set()) | f.get("image_embedding_id", set())
                               for _, f in client.table_calls))
    assert dropped and not dropped & requested


def test_the_selection_is_the_same_on_every_call(client):
    first, second = _appearances(), _appearances()

    assert _ids(first) == _ids(second)
    assert [r["image_embedding_id"] for r in first if r["bbox"]] == [
        r["image_embedding_id"] for r in second if r["bbox"]
    ]
