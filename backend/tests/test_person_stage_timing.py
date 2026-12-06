import asyncio
from types import SimpleNamespace

import numpy as np

from services import image_embedding_service as image_module
from services.chat import visual_retrieval
from services.chat.visual_diagnostics import VisualDiagnostics

HASH = "video-hash"


def test_the_clip_search_times_encode_download_parse_and_score(monkeypatch):
    rows = [
        {"id": "x", "video_hash": HASH, "segment_id": "s", "start_time": 1.0, "end_time": 2.0,
         "speaker": None, "screenshot_url": f"alice/{HASH}/1.00.jpg", "embedding": "[1.0, 0.0]"},
    ]

    class Query:
        def select(self, *_a, **_kw):
            return self

        def eq(self, *_a):
            return self

        def in_(self, _col, ids):
            return self

        def execute(self):
            return SimpleNamespace(data=[dict(r) for r in rows])

    class Encoder:
        def encode(self, texts, **_kw):
            return np.array([[1.0, 0.0] for _ in texts])

    storage = SimpleNamespace(
        parse_screenshot_key=lambda ref: ref,
        is_owned_screenshot_key=lambda key, owner, vh, **_kw: key.startswith(f"{owner}/"),
        generate_download_url=lambda key: f"fresh:{key}",
    )
    monkeypatch.setattr(image_module, "supabase", lambda: SimpleNamespace(table=lambda _n: Query()))
    monkeypatch.setattr(image_module, "get_media_storage", lambda: storage)
    svc = image_module.ImageEmbeddingService()
    svc._clip_model = Encoder()
    timings = {}

    [hits] = svc.search_images_within_many(HASH, ["cap"], "alice", ["x"], 1, timings=timings)

    assert [h["metadata"]["image_embedding_id"] for h in hits] == ["x"]
    assert set(timings) == {"encode", "download", "parse", "score"}
    assert all(ms >= 0 for ms in timings.values())


def test_the_person_stage_times_its_sub_steps(monkeypatch):
    async def presence(video_hash, embeddings):
        return {"img-1": {"Bianca": 0.9}}, {"Bianca": [(100.0, 101.0)]}

    monkeypatch.setattr(visual_retrieval, "_load_speaker_face_embeddings", lambda vh, names: {"Bianca": [1.0]})
    monkeypatch.setattr(visual_retrieval, "_load_face_presence", presence)
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service, "frame_times",
        lambda vh, uid: [{"id": "f-1", "start_time": 100.0, "end_time": 101.0}],
    )
    diag = VisualDiagnostics()

    _, scene_ids = asyncio.run(visual_retrieval._person_scene_frames(HASH, "alice", ["Bianca"], diag))

    assert scene_ids == ["f-1"]
    assert {"person.face_tags", "person.face_matches", "person.scene_frames"} <= set(diag.timings_ms)
