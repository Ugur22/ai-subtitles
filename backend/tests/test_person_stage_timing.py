import asyncio

import pytest

from services.chat import visual_retrieval
from services.chat.visual_diagnostics import VisualDiagnostics

HASH = "video-hash"


@pytest.mark.parametrize("timeline, expected_ids", [([(100.0, 101.0)], ["f-1"]), ([], ["img-1"])])
def test_the_person_stage_times_its_sub_steps(monkeypatch, timeline, expected_ids):
    async def presence(video_hash, embeddings):
        return {"img-1": {"Bianca": 0.9}}, {"Bianca": timeline}

    monkeypatch.setattr(visual_retrieval, "_load_speaker_face_embeddings", lambda vh, names: {"Bianca": [1.0]})
    monkeypatch.setattr(visual_retrieval, "_load_face_presence", presence)
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service, "frame_times",
        lambda vh, uid: [{"id": "f-1", "start_time": 100.0, "end_time": 101.0}],
    )
    diag = VisualDiagnostics()

    _, scene_ids = asyncio.run(visual_retrieval._person_scene_frames(HASH, "alice", ["Bianca"], diag))

    assert scene_ids == expected_ids
    assert {"person.face_tags", "person.face_matches", "person.scene_frames"} <= set(diag.timings_ms)


def test_counts_stay_out_of_the_timings():
    diag = VisualDiagnostics()

    diag.count("overlap.pairs", 120)
    diag.count("overlap.pairs", 30)

    logged = diag.log_dict()
    assert logged["counts"] == {"overlap.pairs": 150}
    assert set(logged["timings_ms"]) == {"total"}
