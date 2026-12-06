"""Person-scoped retrieval sees every face match of the named person, across the whole video."""
import asyncio

import pytest

from config import settings
from services.chat import visual_retrieval
from services.chat.context import _chat_user_id

USER, OTHER, HASH = "alice", "bob", "video-hash"
VIDEO_SECONDS = 4400.0  # 1:13:20


class _FakePostgrest:
    """match_faces_by_embedding as 009 defines it, behind PostgREST's per-response row cap."""

    def __init__(self, faces, max_rows):
        self.faces, self.max_rows, self.calls = faces, max_rows, []

    def rpc(self, name, params):
        assert name == "match_faces_by_embedding"
        self.calls.append(params)
        limit = params.get("match_limit", 500)
        limit = max(limit, 0) if limit is not None else 0  # GREATEST(NULL, 0) is 0
        rows = sorted(
            (f for f in self.faces
             if f["user_id"] == params["p_user_id"] and f["video_hash"] == params["target_video_hash"]
             and f["similarity"] >= params["similarity_threshold"]),
            key=lambda f: -f["similarity"],
        )[:limit]
        return _Request([{k: f[k] for k in ("image_embedding_id", "start_time", "end_time", "similarity")}
                         for f in rows], self.max_rows)


class _Request:
    def __init__(self, rows, max_rows):
        self.rows, self.max_rows, self.keys, self.window = rows, max_rows, [], None

    def order(self, column, desc=False):
        self.keys.append((column, desc))
        return self

    def range(self, start, end):
        self.window = (start, end)
        return self

    def execute(self):
        rows = self.rows
        for column, desc in reversed(self.keys):  # stable sorts, last key first
            rows = sorted(rows, key=lambda r: r[column], reverse=desc)
        start, end = self.window or (0, len(rows) - 1)
        return type("R", (), {"data": rows[start:end + 1][: self.max_rows]})()


def _faces():
    """1,200 of Alice's faces match the person; the weakest ones are the late appearances.
    Bob owns the same video hash with faces that would also match."""
    faces = []
    for i in range(1200):
        start = 600.0 + i * 3.0  # 10:00 to 1:09:57
        faces.append({"user_id": USER, "video_hash": HASH, "image_embedding_id": f"img-{i:04d}",
                      "start_time": start, "end_time": start + 1.0, "similarity": 0.95 - i * 0.0003})
    faces.append({"user_id": USER, "video_hash": HASH, "image_embedding_id": "img-last",
                  "start_time": 4375.0, "end_time": 4376.0, "similarity": 0.51})
    faces.append({"user_id": USER, "video_hash": HASH, "image_embedding_id": "img-below",
                  "start_time": 100.0, "end_time": 101.0, "similarity": 0.49})
    faces.extend({"user_id": OTHER, "video_hash": HASH, "image_embedding_id": f"bob-{i}",
                  "start_time": 4390.0, "end_time": 4391.0, "similarity": 0.9} for i in range(5))
    return faces


@pytest.mark.parametrize("max_rows", [1000, 300])
def test_person_scenes_cover_every_match_beyond_the_row_cap(monkeypatch, max_rows):
    import services.supabase_service as supabase_service

    client = _FakePostgrest(_faces(), max_rows)
    monkeypatch.setattr(supabase_service, "supabase", lambda: client)
    monkeypatch.setattr(settings, "FACE_PRESENCE_SIMILARITY_THRESHOLD", 0.5)
    monkeypatch.setattr(visual_retrieval, "_load_speaker_face_embeddings", lambda vh, names: {"Bianca": [1.0]})
    frames = [{"id": f"frame-{t}", "start_time": float(t), "end_time": float(t) + 1.0}
              for t in range(0, int(VIDEO_SECONDS), 2)]
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "frame_times", lambda vh, uid: frames)

    token = _chat_user_id.set(USER)
    try:
        (_, (by_image, timelines)), scene_ids = asyncio.run(
            visual_retrieval._person_scene_frames(HASH, USER, ["Bianca"])
        )
    finally:
        _chat_user_id.reset(token)

    assert len(by_image) == 1201
    assert "img-last" in by_image and "img-below" not in by_image
    assert not any(image_id.startswith("bob-") for image_id in by_image)
    assert max(end for _, end in timelines["Bianca"]) == 4376.0
    # The last appearance, padded by 15 s, is among the frames ranked for the question.
    assert {"frame-4374", "frame-4390"} <= set(scene_ids)
    assert all(call["p_user_id"] == USER for call in client.calls)


def test_the_page_bound_keeps_the_strongest_matches_and_says_so(monkeypatch, capsys):
    client = _FakePostgrest(_faces(), max_rows=300)
    monkeypatch.setattr(visual_retrieval, "_FACE_MATCH_MAX_PAGES", 2)

    rows = visual_retrieval._all_face_matches(client, USER, HASH, [1.0], 0.5)

    assert [r["image_embedding_id"] for r in rows] == [f"img-{i:04d}" for i in range(600)]
    assert "WARNING: face matching stopped at 2 pages (600 faces)" in capsys.readouterr().out


def test_the_pages_use_the_real_postgrest_order_and_range(monkeypatch):
    from supabase import create_client

    client = create_client("http://localhost:1", "x" * 40)
    requests = []
    monkeypatch.setattr(type(client.rpc("f", {})), "execute", lambda self: requests.append(self.params) or
                        type("R", (), {"data": []})())

    visual_retrieval._all_face_matches(client, USER, HASH, [1.0], 0.5)

    assert str(requests[0]) == "order=similarity.desc%2Cimage_embedding_id.asc&offset=0&limit=1000"
