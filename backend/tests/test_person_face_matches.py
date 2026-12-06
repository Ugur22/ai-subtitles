import asyncio
from types import SimpleNamespace

import services.image_embedding_service as image_embedding_module
from config import settings
from services.chat import visual_retrieval
from services.chat.context import _chat_user_id
from services.chat.visual_diagnostics import VisualDiagnostics

USER, HASH = "alice", "video-hash"
LAST_START = 4375.0


class _FakePostgrest:
    def __init__(self, faces, max_rows):
        self.faces, self.max_rows, self.calls = faces, max_rows, []

    def rpc(self, name, params):
        assert name == "match_faces_by_embedding"
        self.calls.append(params)
        limit = params.get("match_limit", 500)
        limit = max(limit, 0) if limit is not None else 0
        rows = sorted(
            (f for f in self.faces
             if f["video_hash"] == params["target_video_hash"] and f["similarity"] >= params["similarity_threshold"]),
            key=lambda f: -f["similarity"],
        )[:limit]
        return _Request(rows, self.max_rows)


class _Request:
    def __init__(self, rows, max_rows):
        self.rows, self.max_rows, self.keys = rows, max_rows, []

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
        start, end = self.window
        return SimpleNamespace(data=rows[start:end + 1][: self.max_rows])


def _matches_weakening_towards_the_end():
    faces = [
        {"video_hash": HASH, "image_embedding_id": f"img-{i:04d}", "start_time": 600.0 + i * 3.0,
         "end_time": 601.0 + i * 3.0, "similarity": 0.95 - i * 0.0003}
        for i in range(1200)
    ]
    faces.append({"video_hash": HASH, "image_embedding_id": "img-last",
                  "start_time": LAST_START, "end_time": LAST_START + 1.0, "similarity": 0.51})
    faces.append({"video_hash": HASH, "image_embedding_id": "img-below",
                  "start_time": 100.0, "end_time": 101.0, "similarity": 0.49})
    return faces


def _use(monkeypatch, client):
    monkeypatch.setattr(image_embedding_module, "supabase", lambda: client)


def test_person_scenes_cover_every_match_beyond_the_row_cap(monkeypatch):
    client = _FakePostgrest(_matches_weakening_towards_the_end(), max_rows=1000)
    _use(monkeypatch, client)
    monkeypatch.setattr(settings, "FACE_PRESENCE_SIMILARITY_THRESHOLD", 0.5)
    monkeypatch.setattr(visual_retrieval, "_load_speaker_face_embeddings", lambda vh, names: {"Bianca": [1.0]})
    frames = [{"id": f"frame-{t}", "start_time": float(t), "end_time": float(t) + 1.0} for t in range(0, 4400, 2)]
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "frame_times", lambda vh, uid: frames)

    token = _chat_user_id.set(USER)
    try:
        (_, (by_image, timelines)), scene_ids = asyncio.run(
            visual_retrieval._person_scene_frames(HASH, USER, ["Bianca"], VisualDiagnostics())
        )
    finally:
        _chat_user_id.reset(token)

    assert len(by_image) == 1201
    assert "img-last" in by_image and "img-below" not in by_image
    assert max(start for start, _ in timelines["Bianca"]) == LAST_START
    pad = visual_retrieval._PERSON_SCENE_PAD_SECONDS
    last_scene = visual_retrieval._scene_frame_ids(frames, [(LAST_START - pad, LAST_START + 1.0 + pad)])
    assert last_scene and set(last_scene) <= set(scene_ids)
    assert all(call["p_user_id"] == USER for call in client.calls)


def test_the_page_bound_keeps_the_strongest_matches_and_says_so(monkeypatch, capsys):
    _use(monkeypatch, _FakePostgrest(_matches_weakening_towards_the_end(), max_rows=300))
    monkeypatch.setattr(image_embedding_module, "FACE_MATCH_MAX_PAGES", 2)

    rows = image_embedding_module.image_embedding_service.face_matches(HASH, USER, [1.0], 0.5)

    assert [r["image_embedding_id"] for r in rows] == [f"img-{i:04d}" for i in range(600)]
    assert "WARNING: face matching stopped at 2 pages (600 faces)" in capsys.readouterr().out


def test_the_pages_use_the_real_postgrest_order_and_range(monkeypatch):
    from supabase import create_client

    client = create_client("http://localhost:1", "x" * 40)
    requests = []

    def execute(builder):
        requests.append(builder.params)
        return SimpleNamespace(data=[])

    monkeypatch.setattr(type(client.rpc("f", {})), "execute", execute)
    _use(monkeypatch, client)

    image_embedding_module.image_embedding_service.face_matches(HASH, USER, [1.0], 0.5)

    assert str(requests[0]) == "order=similarity.desc%2Cimage_embedding_id.asc&offset=0&limit=1000"
