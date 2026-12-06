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


def _run_retrieval(
    monkeypatch,
    question,
    clip_frames,
    caption_frames,
    speakers=(),
    face_embeddings=None,
    face_presence=None,
    restricted_clip_frames=(),
    restricted_caption_frames=(),
    captured_caption_queries=None,
    clip_vectors=None,
    scene_frames=None,
):
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "indexed_image_count", lambda vh, uid: 1500)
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
        "search_images_exact",
        lambda *a, **kw: [dict(f) for f in clip_frames],
    )
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service,
        "clip_embeddings_by_ids",
        lambda *a, **kw: dict(clip_vectors or {}),
    )

    all_frames = [
        *clip_frames, *caption_frames, *restricted_clip_frames, *restricted_caption_frames,
        *(scene_frames or ()),
    ]
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service,
        "frame_times",
        lambda vh, uid: [
            {
                "id": f["metadata"]["image_embedding_id"],
                "start_time": f["metadata"]["start"],
                "end_time": f["metadata"]["end"],
            }
            for f in all_frames
        ],
    )

    def fake_caption_search(vh, query, uid, n_results=6):
        if captured_caption_queries is not None:
            captured_caption_queries.append(("global", query))
        return [dict(f) for f in caption_frames]

    def within(frames, ids):
        return [dict(f) for f in frames if f["metadata"]["image_embedding_id"] in set(ids)]

    def fake_restricted_clip(vh, queries, uid, ids, n_results=5, timed=None, path=None):
        if path:
            path("db", "")
        return [
            [dict(f) for f in restricted_clip_frames] or within(clip_frames, ids)
            for _ in queries
        ]

    def fake_restricted_caption(vh, query, uid, ids, n_results=6, timed=None, path=None):
        if path:
            path("db", "")
        if captured_caption_queries is not None:
            captured_caption_queries.append(("restricted", query, list(ids)))
        return [dict(f) for f in restricted_caption_frames] or within(caption_frames, ids)

    monkeypatch.setattr(
        visual_retrieval.image_embedding_service,
        "search_images_by_caption",
        fake_caption_search,
    )
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service,
        "search_images_within_many",
        fake_restricted_clip,
    )
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service,
        "search_images_by_caption_within",
        fake_restricted_caption,
    )
    monkeypatch.setattr(
        visual_retrieval,
        "_load_speaker_face_embeddings",
        lambda vh, names: dict(face_embeddings or {}),
    )

    async def fake_presence(vh, embs):
        if face_presence is not None:
            return face_presence
        return {}, {name: [] for name in embs}

    monkeypatch.setattr(visual_retrieval, "_load_face_presence", fake_presence)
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

    selected = visual_retrieval._select_with_caption_cap(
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


def test_caption_action_match_beats_unrelated_high_face_score_talking_head(monkeypatch):
    talking_heads = [_clip_frame(100.0 + i * 20.0, similarity=0.21) for i in range(6)]
    action_moderate_face = _caption_frame(500.0, similarity=0.75)
    action_face_turned_away = _caption_frame(808.0, similarity=0.75)

    presence_by_image = {
        f"clip-{100 + i * 20}": {"Concetta": 0.88} for i in range(6)
    }
    presence_by_image["cap-500"] = {"Concetta": 0.55}
    # Frame at 808s has no direct face detection (face_score=0.0), but Concetta's
    # face presence timeline includes a frame 8s earlier at 800s.
    timelines = {
        "Concetta": [(100.0 + i * 20.0, 101.0 + i * 20.0) for i in range(6)]
        + [(500.0, 501.0), (799.0, 800.0)]
    }

    vis = _run_retrieval(
        monkeypatch,
        "is Concetta kissing someone?",
        talking_heads,
        [action_moderate_face, action_face_turned_away],
        speakers=["Concetta"],
        face_embeddings={"Concetta": [1.0, 0.0]},
        face_presence=(presence_by_image, timelines),
    )

    top_starts = [s["start"] for s in vis["visual_sources"][:2]]
    assert set(top_starts) == {500.0, 808.0}
    assert vis["visual_sources"][0]["source_kind"] == "caption"


def test_person_restricted_caption_search_surfaces_named_person_captions(monkeypatch):
    clip_frames = [_clip_frame(200.0 + i * 20.0, similarity=0.22) for i in range(6)]
    other_person_captions = [_caption_frame(100.0 + i * 10.0, similarity=0.80) for i in range(6)]
    concetta_caption = _caption_frame(950.0, similarity=0.76)

    presence_by_image = {"cap-950": {"Concetta": 0.65}}
    timelines = {"Concetta": [(950.0, 951.0)]}
    captured = []

    vis = _run_retrieval(
        monkeypatch,
        "is Concetta swimming?",
        clip_frames,
        other_person_captions,
        speakers=["Concetta"],
        face_embeddings={"Concetta": [1.0, 0.0]},
        face_presence=(presence_by_image, timelines),
        restricted_caption_frames=[concetta_caption],
        captured_caption_queries=captured,
    )

    assert any(call[0] == "restricted" and "cap-950" in call[2] for call in captured)
    assert any(s["start"] == 950.0 and s["source_kind"] == "caption" for s in vis["visual_sources"])
    counts = vis["visual_diagnostics"].counts
    assert counts["person.clip.path.db"] == 1 and counts["person.caption.path.db"] == 1


def test_named_person_act_beats_her_close_ups_and_other_peoples_acts(monkeypatch):
    close_ups = [_clip_frame(900.0 + i * 12.0, similarity=0.277) for i in range(6)]
    her_act = _caption_frame(3834.0, similarity=0.667)
    other_peoples_acts = [_caption_frame(4110.0 + i * 40.0, similarity=0.78) for i in range(4)]
    captured = []

    presence_by_image = {f"clip-{900 + i * 12}": {"Concetta": 0.76} for i in range(6)}
    presence_by_image["cap-3834"] = {"Concetta": 0.52}
    timelines = {
        "Concetta": [(900.0 + i * 12.0, 901.0 + i * 12.0) for i in range(6)] + [(3834.0, 3835.0)]
    }

    vis = _run_retrieval(
        monkeypatch,
        "is there a scene where Concetta is having sex?",
        close_ups,
        other_peoples_acts,
        speakers=["Concetta"],
        face_embeddings={"Concetta": [1.0, 0.0]},
        face_presence=(presence_by_image, timelines),
        restricted_caption_frames=[her_act],
        captured_caption_queries=captured,
    )

    starts = [s["start"] for s in vis["visual_sources"]]
    assert starts[0] == 3834.0
    assert not any(start >= 4100.0 for start in starts)
    assert [call[0] for call in captured] == ["restricted"]


def test_person_scene_search_includes_frames_where_her_face_is_turned_away(monkeypatch):
    face_matched = _clip_frame(1000.0, similarity=0.22)
    turned_away = _caption_frame(1010.0, similarity=0.75)
    far_away = _clip_frame(2000.0, similarity=0.22)
    captured = []

    vis = _run_retrieval(
        monkeypatch,
        "is Concetta swimming?",
        [face_matched],
        [],
        speakers=["Concetta"],
        face_embeddings={"Concetta": [1.0, 0.0]},
        face_presence=({"clip-1000": {"Concetta": 0.7}}, {"Concetta": [(1000.0, 1001.0)]}),
        restricted_caption_frames=[turned_away],
        captured_caption_queries=captured,
        scene_frames=[far_away],
    )

    searched_ids = next(call[2] for call in captured if call[0] == "restricted")
    assert "cap-1010" in searched_ids
    assert "clip-2000" not in searched_ids
    assert vis["visual_sources"][0]["start"] == 1010.0


def test_search_images_within_many_reads_the_frames_once_for_all_queries(monkeypatch):
    from types import SimpleNamespace
    import numpy as np
    from services import image_embedding_service as image_module

    rows = [
        {"id": "x", "video_hash": HASH, "segment_id": "s", "start_time": 1.0, "end_time": 2.0,
         "speaker": None, "screenshot_url": f"alice/{HASH}/1.00.jpg", "embedding": [1.0, 0.0]},
        {"id": "y", "video_hash": HASH, "segment_id": "s", "start_time": 3.0, "end_time": 4.0,
         "speaker": None, "screenshot_url": f"alice/{HASH}/3.00.jpg", "embedding": [0.0, 1.0]},
    ]
    fetches = []

    class Query:
        def select(self, *_a, **_kw):
            return self

        def eq(self, *_a):
            return self

        def in_(self, _col, ids):
            fetches.append(list(ids))
            return self

        def execute(self):
            return SimpleNamespace(data=[dict(r) for r in rows])

    class Encoder:
        def encode(self, texts, **_kw):
            return np.array([[1.0, 0.0] if t == "first" else [0.0, 1.0] for t in texts])

    storage = SimpleNamespace(
        parse_screenshot_key=lambda ref: ref,
        is_owned_screenshot_key=lambda key, owner, vh, **_kw: key.startswith(f"{owner}/"),
        generate_download_url=lambda key: f"fresh:{key}",
    )
    monkeypatch.setattr(image_module, "supabase", lambda: SimpleNamespace(table=lambda _n: Query()))
    monkeypatch.setattr(image_module, "get_media_storage", lambda: storage)
    svc = image_module.ImageEmbeddingService()
    svc._clip_model = Encoder()

    steps = []
    first, second = svc.search_images_within_many(
        HASH, ["first", "second"], "alice", ["x", "y"], 2, timed=lambda step, _started: steps.append(step)
    )

    assert len(fetches) == 1
    # The fake client has no rpc(), as before migration 032: the database attempt fails first.
    assert steps == ["encode", "rank", "download", "parse", "score"]
    assert [h["metadata"]["image_embedding_id"] for h in first] == ["x", "y"]
    assert [h["metadata"]["image_embedding_id"] for h in second] == ["y", "x"]


def test_person_scene_spans_pad_and_merge_face_matches():
    spans = visual_retrieval._person_scene_spans({
        "A": [(100.0, 101.0), (120.0, 121.0)],
        "B": [(500.0, 502.0)],
    })
    assert spans == [(85.0, 136.0), (485.0, 517.0)]


def test_frame_times_is_owner_scoped_and_pages(monkeypatch):
    from types import SimpleNamespace
    import pytest
    from services import image_embedding_service as image_module

    rows = [
        {"id": f"a-{i}", "user_id": "alice", "video_hash": HASH, "start_time": float(i), "end_time": i + 1.0}
        for i in range(1500)
    ] + [{"id": "b-1", "user_id": "bob", "video_hash": HASH, "start_time": 5.0, "end_time": 6.0}]

    class Query:
        def __init__(self):
            self.eqs = {}
            self.bounds = (0, len(rows))

        def select(self, *_a, **_kw):
            return self

        def eq(self, col, val):
            self.eqs[col] = val
            return self

        def order(self, *_a, **_kw):
            return self

        def range(self, start, end):
            self.bounds = (start, end + 1)
            return self

        def execute(self):
            matched = [
                {k: r[k] for k in ("id", "start_time", "end_time")}
                for r in rows
                if all(r.get(k) == v for k, v in self.eqs.items())
            ]
            return SimpleNamespace(data=matched[self.bounds[0]:self.bounds[1]])

    monkeypatch.setattr(image_module, "supabase", lambda: SimpleNamespace(table=lambda _n: Query()))
    svc = image_module.ImageEmbeddingService()

    with pytest.raises(ValueError):
        svc.frame_times(HASH, "")
    alice = svc.frame_times(HASH, "alice")
    assert len(alice) == 1500
    assert all(frame["id"].startswith("a-") for frame in alice)
    assert [frame["id"] for frame in svc.frame_times(HASH, "bob")] == ["b-1"]


def test_search_images_by_caption_within_is_owner_scoped(monkeypatch):
    from types import SimpleNamespace
    import numpy as np
    import pytest
    from services import image_embedding_service as image_module

    class Encoder:
        def encode(self, texts, **_kwargs):
            return np.array([[1.0, 0.0] for _ in texts])

    rows = [
        {
            "id": "a-1",
            "user_id": "alice",
            "video_hash": HASH,
            "segment_id": "seg-1",
            "start_time": 10.0,
            "end_time": 12.0,
            "speaker": "SPEAKER_00",
            "screenshot_url": f"alice/{HASH}/10.00.jpg",
            "caption": "Alice frame",
            "caption_embedding": [1.0, 0.0],
            "caption_embedding_model": image_module.settings.TEXT_EMBEDDING_MODEL,
        },
        {
            "id": "b-1",
            "user_id": "bob",
            "video_hash": HASH,
            "segment_id": "seg-1",
            "start_time": 10.0,
            "end_time": 12.0,
            "speaker": "SPEAKER_00",
            "screenshot_url": f"bob/{HASH}/10.00.jpg",
            "caption": "Bob frame",
            "caption_embedding": [1.0, 0.0],
            "caption_embedding_model": image_module.settings.TEXT_EMBEDDING_MODEL,
        },
    ]

    class Query:
        def __init__(self):
            self.eqs = {}
            self.ins = {}

        def select(self, *_a, **_kw):
            return self

        def eq(self, col, val):
            self.eqs[col] = val
            return self

        def in_(self, col, vals):
            self.ins[col] = set(vals)
            return self

        def execute(self):
            matched = [
                dict(r)
                for r in rows
                if all(r.get(k) == v for k, v in self.eqs.items())
                and all(r.get(k) in v for k, v in self.ins.items())
            ]
            return SimpleNamespace(data=matched)

    storage = SimpleNamespace(
        parse_screenshot_key=lambda ref: ref,
        is_owned_screenshot_key=lambda key, owner, vh, **_kw: key.startswith(f"{owner}/{vh}/"),
        generate_download_url=lambda key: f"fresh:{key}",
    )

    monkeypatch.setattr(image_module.settings, "ENABLE_VISION_CAPTIONS", True)
    monkeypatch.setattr(image_module, "supabase", lambda: SimpleNamespace(table=lambda _n: Query()))
    monkeypatch.setattr(image_module, "get_media_storage", lambda: storage)
    monkeypatch.setattr(
        image_module.ImageEmbeddingService,
        "caption_embedding_model",
        property(lambda _: Encoder()),
    )

    svc = image_module.ImageEmbeddingService()
    with pytest.raises(ValueError):
        svc.search_images_by_caption_within(HASH, "action", "", ["a-1"])

    alice_hits = svc.search_images_by_caption_within(HASH, "action", "alice", ["a-1", "b-1"])
    assert [h["metadata"]["image_embedding_id"] for h in alice_hits] == ["a-1"]
    # Candidates carry the owner-checked key; only the frames finally shown get signed.
    assert alice_hits[0]["screenshot_url"] == f"alice/{HASH}/10.00.jpg"
    assert alice_hits[0]["caption"] == "Alice frame"

    bob_hits = svc.search_images_by_caption_within(HASH, "action", "bob", ["a-1", "b-1"])
    assert [h["metadata"]["image_embedding_id"] for h in bob_hits] == ["b-1"]
    assert bob_hits[0]["screenshot_url"] == f"bob/{HASH}/10.00.jpg"


def test_select_with_caption_cap_deduplicates_nearby_timestamps():
    candidates = [
        _clip_frame(100.0, similarity=0.35),
        _clip_frame(101.0, similarity=0.34),
        _clip_frame(102.5, similarity=0.33),
        _clip_frame(200.0, similarity=0.30),
        _clip_frame(300.0, similarity=0.29),
        _clip_frame(400.0, similarity=0.28),
    ]
    selected = visual_retrieval._select_with_caption_cap(
        candidates, 4, visual_retrieval._scene_score
    )
    starts = [item["metadata"]["start"] for item in selected]
    assert starts == [100.0, 200.0, 300.0, 400.0]

    # When total candidates <= limit, all are kept cleanly.
    small = visual_retrieval._select_with_caption_cap(
        candidates[:3], 6, visual_retrieval._scene_score
    )
    assert len(small) == 3


def test_visual_query_variants_strips_negations_and_filler_and_feeds_caption_search(monkeypatch):
    from services.chat.query import _visual_query_variants

    variants = _visual_query_variants(
        "is she not going to kiss the person involving person?"
    )
    assert variants[0] == "she going kiss person"
    assert "not" not in variants[0].split()
    assert "involving" not in variants[0].split()

    variants_neg = _visual_query_variants(
        "does person have no time to never swim in the pool involving person"
    )
    assert variants_neg[0] == "person have time swim pool"

    captured = []
    _run_retrieval(
        monkeypatch,
        "is Concetta not kissing the actor in this film?",
        [_clip_frame(100.0, similarity=0.25)],
        [_caption_frame(200.0, similarity=0.75)],
        speakers=["Concetta"],
        captured_caption_queries=captured,
    )
    assert captured and captured[0][0] == "global"
    assert captured[0][1] == "person kissing actor"


def test_visual_diagnostics_count_each_strategy_and_log_no_frame_identifiers(monkeypatch, capsys):
    clip = [_clip_frame(3200.0 + i * 150.0, similarity=0.27) for i in range(6)]
    captions = [_caption_frame(100.0 + i * 100.0, similarity=0.80) for i in range(6)]

    vis = _run_retrieval(monkeypatch, "what happens in the film?", clip, captions)

    diag = vis["visual_diagnostics"]
    variants = len(vis["visual_query_variants"])
    assert diag.eligible_frames == 1500
    assert diag.strategies["clip"] == {"returned": 6 * variants, "added": 6, "calls": variants}
    assert diag.strategies["caption"] == {"returned": 6, "added": 6, "calls": 1}
    assert diag.excluded.get("duplicate", 0) == 6 * (variants - 1)
    assert diag.pool["size"] == 12 and diag.pool["with_caption"] == 6
    assert diag.excluded["not_selected"] == 6
    assert len(diag.selected) == 6 and len(diag.selected_ids) == 6
    assert diag.temporal["clusters"] == 6

    logged = [line for line in capsys.readouterr().out.splitlines() if line.startswith("[visual-diag] ")]
    assert len(logged) == 1
    for identifier in ("signed", "clip-", "cap-", "seg-", "Action at", HASH, USER_A):
        assert identifier not in logged[0]


def test_visual_diagnostics_record_a_search_failure_and_still_log(monkeypatch, capsys):
    def failing_search(*args, **kwargs):
        raise RuntimeError("search down")

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "indexed_image_count", lambda vh, uid: 1500)
    _run_retrieval(monkeypatch, "who swims?", [], [])
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "search_images_exact", failing_search)
    tok_u = _chat_user_id.set(USER_A)
    tok_h = _hash_resources_allowed.set(True)
    try:
        vis = asyncio.run(visual_retrieval._retrieve_visual_context(HASH, "who swims?", n_images=6))
    finally:
        _chat_user_id.reset(tok_u)
        _hash_resources_allowed.reset(tok_h)

    assert vis["image_paths"] == []
    assert vis["visual_diagnostics"].error == "RuntimeError"
    assert '"error": "RuntimeError"' in capsys.readouterr().out


def test_mmr_picks_distinct_moments_over_near_duplicate_frames_of_one_shot(monkeypatch):
    monkeypatch.setattr(visual_retrieval, "_MMR_LAMBDA", 0.5)
    import numpy as np

    static_shot_frames_a_minute_apart = [
        _clip_frame(100.0 + i * 60.0, similarity=0.30 - i * 0.001) for i in range(6)
    ]
    others = [_clip_frame(1000.0 + i * 500.0, similarity=0.27) for i in range(6)]
    same_shot = np.array([1.0, 0.0, 0.0])
    vectors = {f"clip-{100 + i * 60}": same_shot for i in range(6)}
    for i in range(6):
        other = np.zeros(3)
        other[1], other[2] = np.cos(i), np.sin(i)
        vectors[f"clip-{1000 + i * 500}"] = other

    selected = visual_retrieval._select_with_caption_cap(
        static_shot_frames_a_minute_apart + others, 6, visual_retrieval._scene_score, vectors=vectors
    )

    scores = [visual_retrieval._scene_score(item) for item in selected]
    assert scores == sorted(scores, reverse=True)
    starts = sorted(item["metadata"]["start"] for item in selected)
    assert starts[0] == 100.0  # the best frame of the shot stays
    assert sum(1 for s in starts if s < 1000.0) <= 2
    selected_by_time_only = visual_retrieval._select_with_caption_cap(
        static_shot_frames_a_minute_apart + others, 6, visual_retrieval._scene_score
    )
    assert sum(1 for item in selected_by_time_only if item["metadata"]["start"] < 1000.0) > 2


def test_mmr_keeps_score_order_for_unrelated_frames():
    frames = [_clip_frame(1000.0 * (i + 1), similarity=0.30 - 0.01 * i) for i in range(8)]
    ordered = visual_retrieval._mmr_order(frames, visual_retrieval._scene_score, {})
    assert [f["metadata"]["start"] for f in ordered] == [1000.0 * (i + 1) for i in range(8)]


def test_clip_pool_grows_with_the_video_and_uses_the_exact_search(monkeypatch):
    calls = []

    def exact(video_hash, query, user_id, n_results=60, exclude_ids=None):
        calls.append(n_results)
        return []

    _run_retrieval(monkeypatch, "who swims?", [], [])
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "search_images_exact", exact)
    for frames, expected in ((1500, 60), (400, 32), (10000, 120)):
        calls.clear()
        monkeypatch.setattr(visual_retrieval.image_embedding_service, "indexed_image_count", lambda vh, uid, n=frames: n)
        tok_u = _chat_user_id.set(USER_A)
        tok_h = _hash_resources_allowed.set(True)
        try:
            asyncio.run(visual_retrieval._retrieve_visual_context(HASH, "who swims?", n_images=6))
        finally:
            _chat_user_id.reset(tok_u)
            _hash_resources_allowed.reset(tok_h)
        assert calls and set(calls) == {expected}


def test_exact_search_returns_owner_checked_keys_without_signing(monkeypatch):
    import types

    from services import image_embedding_service as module

    svc = module.ImageEmbeddingService()
    signed = []

    class Encoder:
        def encode(self, texts, **_kwargs):
            import numpy as np
            return np.ones((len(texts), 512), dtype=np.float32)

    rows = [
        {"id": "a-1", "video_hash": HASH, "segment_id": "s1", "start_time": 10.0, "end_time": 11.0,
         "speaker": "S", "screenshot_url": f"{USER_A}/{HASH}/10.00.jpg", "caption": "A frame", "similarity": 0.3},
        {"id": "x-1", "video_hash": HASH, "segment_id": "s2", "start_time": 20.0, "end_time": 21.0,
         "speaker": "S", "screenshot_url": f"mallory/{HASH}/20.00.jpg", "caption": None, "similarity": 0.29},
    ]
    rpc_calls = []

    class Client:
        def rpc(self, name, params):
            rpc_calls.append((name, params["p_user_id"]))
            return types.SimpleNamespace(execute=lambda: types.SimpleNamespace(data=rows))

    monkeypatch.setattr(svc, "_clip_model", Encoder())
    monkeypatch.setattr(module, "supabase", lambda: Client())
    monkeypatch.setattr(module, "get_media_storage", lambda: types.SimpleNamespace(
        parse_screenshot_key=lambda ref: ref,
        is_owned_screenshot_key=lambda key, owner, vh, **_kw: key.startswith(f"{owner}/{vh}/"),
        generate_download_url=lambda key: signed.append(key) or f"signed:{key}",
    ))

    results = svc.search_images_exact(HASH, "a car", USER_A, n_results=60)

    assert rpc_calls == [("search_video_images_exact", USER_A)]
    assert [r["screenshot_url"] for r in results] == [f"{USER_A}/{HASH}/10.00.jpg"]
    assert results[0]["caption"] == "A frame"
    assert signed == []


def test_mmr_spreads_frames_whose_scores_are_nearly_equal(monkeypatch):
    monkeypatch.setattr(visual_retrieval, "_MMR_LAMBDA", 0.5)
    frames = [_clip_frame(165.0 + i * 10.0, similarity=0.240 - i * 0.001) for i in range(8)]

    selected = visual_retrieval._select_with_caption_cap(frames, 4, visual_retrieval._scene_score)

    starts = sorted(item["metadata"]["start"] for item in selected)
    assert starts[0] == 165.0
    assert starts[-1] - starts[0] >= 50.0


def test_search_answer_returns_the_best_frames_scenes_for_a_followup(monkeypatch):
    clip = [_clip_frame(3200.0 + i * 150.0, similarity=0.30 - i * 0.01) for i in range(6)]

    vis = _run_retrieval(monkeypatch, "who swims?", clip, [])

    assert "visual_ranges" not in vis
    assert vis["followup_ranges"] == [(3185.0, 3216.0)]


def test_screenshot_lines_separate_who_is_on_screen_from_whose_voice_is_heard(monkeypatch):
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)
    voice_only = _clip_frame(100.0)
    voice_only["metadata"]["speaker"] = "Berlin"
    face_match = _clip_frame(200.0)
    face_match.update(face_score=0.8, likely_speakers=["Tokyo"])
    face_match["metadata"]["speaker"] = "SPEAKER_01"
    silent = _clip_frame(300.0)
    silent["metadata"]["speaker"] = "VISUAL"

    lines = [visual_retrieval._people_note(f) for f in (voice_only, face_match, silent)]

    assert lines[0] == ", Voice at this moment (may be off-screen): Berlin"
    assert lines[1] == ", On screen (face match): Tokyo, Voice at this moment (may be off-screen): SPEAKER_01"
    assert lines[2] == ""
    context = visual_retrieval._format_visual_results([voice_only], HASH)[2]
    assert context.startswith("Screenshot 1 - Timestamp: 100.00s - 101.00s, Voice at this moment")
    assert "Speaker:" not in context


def test_default_selection_keeps_a_matching_scene_and_skips_the_vector_lookup(monkeypatch):
    scene = [_clip_frame(2000.0 + i * 10.0, similarity=0.30 - i * 0.001) for i in range(6)]
    elsewhere = [_clip_frame(500.0 * (i + 1), similarity=0.27) for i in range(6)]

    selected = visual_retrieval._select_with_caption_cap(scene + elsewhere, 6, visual_retrieval._scene_score)

    assert sorted(item["metadata"]["start"] for item in selected) == [2000.0 + i * 10.0 for i in range(6)]

    def lookup(*_args, **_kwargs):
        raise AssertionError("no vector lookup while selection is relevance-first")

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "clip_embeddings_by_ids", lookup)
    assert asyncio.run(visual_retrieval._clip_vectors(HASH, USER_A, scene, visual_retrieval._scene_score)) == {}


def test_default_selection_still_drops_frames_within_four_seconds():
    frames = [_clip_frame(start, similarity=0.30 - i * 0.001) for i, start in enumerate((100.0, 101.0, 103.0, 200.0))]

    selected = visual_retrieval._select_with_caption_cap(frames, 2, visual_retrieval._scene_score)

    assert [item["metadata"]["start"] for item in selected] == [100.0, 200.0]
