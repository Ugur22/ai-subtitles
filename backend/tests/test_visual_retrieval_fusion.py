"""Offline tests for CLIP + caption score calibration and candidate diversity."""
import asyncio

from services.chat import visual_retrieval
from services.chat.context import _chat_user_id, _hash_resources_allowed

USER_A = "alice"
HASH = "video-hash-123"


def _clip_frame(start: float, similarity: float = 0.27) -> dict:
    return {
        "screenshot_url": f"https://signed/{USER_A}/{HASH}/{start:.2f}.jpg",
        "metadata": {
            "image_embedding_id": f"clip-{start:.0f}",
            "video_hash": HASH,
            "segment_id": f"seg-{start:.0f}",
            "start": start,
            "end": start + 1.0,
            "speaker": "SPEAKER_00",
        },
        "similarity": similarity,
    }


def _caption_frame(start: float, similarity: float = 0.80) -> dict:
    return {
        "screenshot_url": f"https://signed/{USER_A}/{HASH}/{start:.2f}.jpg",
        "metadata": {
            "image_embedding_id": f"cap-{start:.0f}",
            "video_hash": HASH,
            "segment_id": f"seg-{start:.0f}",
            "start": start,
            "end": start + 1.0,
            "speaker": "SPEAKER_00",
        },
        "similarity": similarity,
        "caption": f"Action at {start:.0f}s",
        "source": "caption",
    }


def _run_retrieval(monkeypatch, question, clip_frames, caption_frames, speakers=()):
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "image_collection_exists", lambda vh, uid: True)
    monkeypatch.setattr(visual_retrieval, "_extract_all_speakers_from_query", lambda q, vh: list(speakers))
    monkeypatch.setattr(
        visual_retrieval,
        "get_transcription_from_any_source",
        lambda vh: {"transcription": {"segments": [{"start": 0.0, "end": 4200.0, "speaker": speakers[0]}]}}
        if speakers
        else None,
    )
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service,
        "search_images",
        lambda *a, **kw: [dict(f) for f in clip_frames],
    )
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service,
        "search_images_by_caption",
        lambda *a, **kw: [dict(f) for f in caption_frames],
    )
    monkeypatch.setattr(visual_retrieval, "_load_speaker_face_embeddings", lambda vh, names: {})

    async def empty_presence(vh, embs):
        return {}, {name: [] for name in embs}

    monkeypatch.setattr(visual_retrieval, "_load_face_presence", empty_presence)
    monkeypatch.setattr(
        visual_retrieval,
        "_face_tag_image_results",
        lambda *a, **kw: asyncio.sleep(0, result=[]),
    )

    tok_u = _chat_user_id.set(USER_A)
    tok_h = _hash_resources_allowed.set(True)
    try:
        return asyncio.run(
            visual_retrieval._retrieve_visual_context(HASH, question, n_images=6)
        )
    finally:
        _chat_user_id.reset(tok_u)
        _hash_resources_allowed.reset(tok_h)


def test_weak_captions_do_not_outrank_clip_matches():
    weak_caption = _caption_frame(100.0, similarity=0.52)
    strong_caption = _caption_frame(200.0, similarity=0.82)
    moderate_clip = _clip_frame(3500.0, similarity=0.26)
    dual_match = _clip_frame(3600.0, similarity=0.26)
    dual_match["caption_similarity"] = 0.82

    assert visual_retrieval._scene_score(weak_caption) < visual_retrieval._scene_score(moderate_clip)
    assert visual_retrieval._scene_score(strong_caption) > visual_retrieval._scene_score(moderate_clip)
    assert visual_retrieval._scene_score(dual_match) > visual_retrieval._scene_score(strong_caption)


def test_partial_captions_cannot_crowd_out_uncaptioned_clip_frames(monkeypatch):
    early_captions = [_caption_frame(100.0 + i * 100.0, similarity=0.80) for i in range(6)]
    late_clip = [_clip_frame(3200.0 + i * 150.0, similarity=0.27) for i in range(6)]

    vis = _run_retrieval(monkeypatch, "what happens in the film?", late_clip, early_captions)

    sources = vis["visual_sources"]
    assert len(sources) == 6
    caption_only = [s for s in sources if s["source_kind"] == "caption"]
    late_clip_hits = [s for s in sources if s["source_kind"] == "clip" and s["start"] > 3000.0]
    assert len(caption_only) <= 3
    assert len(late_clip_hits) >= 3


def test_caption_only_backfills_when_clip_returns_fewer_frames():
    candidates = [_clip_frame(3500.0, similarity=0.26)] + [
        _caption_frame(100.0 + i * 50.0, similarity=0.80 - i * 0.02) for i in range(6)
    ]

    selected = visual_retrieval._select_visual_candidates(
        candidates, 6, visual_retrieval._scene_score
    )

    assert len(selected) == 6
    assert any(item.get("source") != "caption" for item in selected)


def test_speaker_hybrid_ranking_preserves_clip_candidates_with_partial_captions(monkeypatch):
    early_captions = [_caption_frame(100.0 + i * 100.0, similarity=0.80) for i in range(6)]
    late_clip = [_clip_frame(3200.0 + i * 150.0, similarity=0.27) for i in range(6)]

    vis = _run_retrieval(
        monkeypatch,
        "what happens to Bianca?",
        late_clip,
        early_captions,
        speakers=["Bianca"],
    )

    sources = vis["visual_sources"]
    assert len(sources) == 6
    assert sum(1 for s in sources if s["source_kind"] == "caption") <= 3
    assert sum(1 for s in sources if s["source_kind"] == "clip" and s["start"] > 3000.0) >= 3
