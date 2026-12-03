"""Follow-up turns reuse the scene ranges read_visuals inspected in the previous turn.

Turn 1: "What happens during the silent scene around 02:30?" -> the answer carries
visual_ranges. Turn 2: "What's on the table in the background there?" sends them back
as prior_visual_ranges, so frames come from that scene instead of a whole-video CLIP
search, and the planner is told the scene is already inspected.
"""
import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from llm_providers import ToolCall, ToolTurn
from models import ChatRequest
from services.chat import agent, visual_retrieval
from services.chat.context import _chat_user_id, _hash_resources_allowed
from services.chat.pipeline import Retrieved
from services.chat.query import _active_visual_ranges, merge_visual_ranges
from services.video_summaries import generator
from services.video_summaries.windows import fingerprint

USER_A = "user-a"
HASH = "a" * 64
HISTORY = [
    {"role": "user", "content": "What happens during the silent scene around 02:30?"},
    {"role": "assistant", "content": "A man sets a cup on the table."},
]
PRIOR = [(150.0, 168.0)]


@pytest.mark.parametrize("question", [
    "What's on the table in the background there?",
    "What colour is the wall in that scene?",
    "Who walks in at that point?",
    "What is she holding in the background?",
    "What happens then?",
    "Is there a cup on the table there?",
    "What was he doing there?",
    "What else is on the table in the background?",
])
def test_scene_followups_reuse_prior_ranges(question):
    assert _active_visual_ranges(question, HISTORY, PRIOR) == PRIOR


@pytest.mark.parametrize("question", [
    # Not a reference back to the scene.
    "What is the movie about?",
    "Where does she go next?",
    # Existential "there" is not a reference to the scene.
    "Is there a car chase?",
    "Are there any dogs?",
    "There was a fight, right?",
    "There's a song playing, who sings it?",
    # Asks to leave the scene.
    "Is that table anywhere else in the video?",
    "Does the cup appear there or elsewhere?",
    "Where else is the table in that scene shown?",
    # "then" as a conjunction, not "what happened then".
    "If so, then how many people appear overall?",
    "And then who is the host?",
    # Names its own time range, which wins.
    "What is in the background there at 10:00?",
])
def test_other_questions_drop_prior_ranges(question):
    assert _active_visual_ranges(question, HISTORY, PRIOR) == []


@pytest.mark.parametrize("history, prior", [(None, PRIOR), (HISTORY, None), (HISTORY, [])])
def test_nothing_to_carry_forward(history, prior):
    assert _active_visual_ranges("What's in the background there?", history, prior) == []


def test_active_ranges_are_deduplicated():
    ranges = [(150.0, 168.0), (150.0, 168.0), (300.0, 320.0)]
    assert _active_visual_ranges("What is on the table there?", HISTORY, ranges) == [(150.0, 168.0), (300.0, 320.0)]


def test_chat_request_accepts_valid_prior_ranges():
    # The boundaries the frontend's parseVisualRanges also accepts: a 600 s span and start == end.
    req = ChatRequest(question="q", video_hash=HASH, prior_visual_ranges=[[150, 168], [0, 600], [5, 5], [600, 1200]])
    assert req.prior_visual_ranges == [(150.0, 168.0), (0.0, 600.0), (5.0, 5.0), (600.0, 1200.0)]


@pytest.mark.parametrize("ranges", [
    [[10.0, 5.0]],                  # end before start
    [[-1.0, 5.0]],                  # negative
    [[0.0, 601.0]],                 # longer than read_visuals ever returns
    [[float("inf"), float("inf")]],
    [[float("nan"), 5.0]],
    [[0, 1], [2, 3], [4, 5], [6, 7], [8, 9]],  # more than 4
    [[1.0, 2.0, 3.0]],
])
def test_chat_request_rejects_bad_prior_ranges(ranges):
    with pytest.raises(ValidationError):
        ChatRequest(question="q", video_hash=HASH, prior_visual_ranges=ranges)


def _frame(user_id, video_hash, start):
    return {
        "screenshot_url": f"https://signed/screenshots/{user_id}/{video_hash}/{start:.2f}.jpg",
        "metadata": {
            "video_hash": video_hash, "segment_id": f"s{start}", "image_embedding_id": f"i{start}",
            "start": start, "end": start + 5.0, "speaker": "VISUAL",
        },
        "similarity": 1.0,
        "caption": f"Frame at {start:.0f}",
        "source": "time_range",
    }


def _run_visual(monkeypatch, question, scene_ranges, n_images=6, within=None):
    range_calls, clip_calls, caption_calls = [], [], []
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "indexed_image_count", lambda vh, uid: 1500)
    monkeypatch.setattr(visual_retrieval, "_extract_all_speakers_from_query", lambda q, vh: [])
    monkeypatch.setattr(visual_retrieval, "get_transcription_from_any_source", lambda vh: None)
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)

    def fake_range(video_hash, user_id, start, end, limit=None, sign_urls=True):
        range_calls.append((video_hash, user_id, start, end, limit, sign_urls))
        frames = [_frame(user_id, video_hash, start + offset) for offset in (0.0, 6.0, 12.0)]
        if not sign_urls:
            return [
                {"id": f["metadata"]["image_embedding_id"], "start_time": f["metadata"]["start"], "caption": f["caption"]}
                for f in frames
            ]
        return frames[:limit]

    def fake_within(video_hash, query, user_id, ids, n_results=5):
        # Later frames match the query better, so the ranking differs from time order.
        ranked = []
        for image_id in ids:
            start = float(image_id[1:])
            frame = _frame(user_id, video_hash, start)
            frame.pop("caption")
            frame.pop("source")
            frame["similarity"] = 0.2 + start / 10000.0
            ranked.append(frame)
        ranked.sort(key=lambda f: f["similarity"], reverse=True)
        if within is not None:
            within.append((query, list(ids)))
        return ranked[:n_results]

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "get_images_in_range", fake_range)
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "search_images_within", fake_within)
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "clip_embeddings_by_ids", lambda *a, **kw: {})
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service, "search_images_exact", lambda *a, **kw: clip_calls.append(a) or []
    )
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service, "search_images_by_caption",
        lambda *a, **kw: caption_calls.append(a) or [],
    )
    tok_u = _chat_user_id.set(USER_A)
    tok_h = _hash_resources_allowed.set(True)
    try:
        vis = asyncio.run(visual_retrieval._retrieve_visual_context(
            HASH, question, n_images=n_images, scene_ranges=scene_ranges,
        ))
    finally:
        _chat_user_id.reset(tok_u)
        _hash_resources_allowed.reset(tok_h)
    return vis, range_calls, clip_calls, caption_calls


def test_visual_retrieval_uses_active_scene_instead_of_whole_video_clip(monkeypatch):
    vis, range_calls, clip_calls, caption_calls = _run_visual(
        monkeypatch, "What's on the table in the background there?", PRIOR
    )
    assert range_calls == [(HASH, USER_A, 150.0, 168.0, None, False)]
    assert clip_calls == [] and caption_calls == []
    assert vis["visual_ranges"] == PRIOR
    assert vis["visual_sources"][0]["evidence_label"] == "Time range"
    assert "Frame at 150" in vis["visual_context"]


def test_visual_retrieval_spreads_frames_across_several_active_ranges(monkeypatch):
    vis, range_calls, clip_calls, _ = _run_visual(
        monkeypatch, "What happens there?", [(100.0, 120.0), (500.0, 520.0)], n_images=4
    )
    # The per-range lookups run concurrently, so their call order isn't fixed.
    assert sorted((c[2], c[4]) for c in range_calls) == [(100.0, 2), (500.0, 2)]
    assert clip_calls == []
    assert len(vis["image_paths"]) == 4
    assert "100.00.jpg" in vis["image_paths"][0] and "506.00.jpg" in vis["image_paths"][-1]


def test_explicit_time_range_wins_over_active_scene(monkeypatch):
    vis, range_calls, _clip, _ = _run_visual(monkeypatch, "What is on the table there at 10:00?", PRIOR)
    assert range_calls == [(HASH, USER_A, 570.0, 630.0, None, False)]
    # The explicit range is the scene the next turn carries.
    assert vis["visual_ranges"] == [(570.0, 630.0)]


def test_explicit_range_longer_than_the_request_cap_is_not_carried(monkeypatch):
    vis, range_calls, _clip, _ = _run_visual(monkeypatch, "What happens between 10:00 and 25:00?", [])
    assert range_calls == [(HASH, USER_A, 600.0, 1500.0, 6, True)]
    assert vis["visual_ranges"] == []


def test_without_active_scene_visual_retrieval_still_searches_the_whole_video(monkeypatch):
    _vis, range_calls, clip_calls, _ = _run_visual(monkeypatch, "Show me a red car", [])
    assert range_calls == []
    assert clip_calls


class _Planner:
    def __init__(self, turns):
        self.turns = list(turns)
        self.seen_messages = []

    def supports_tools(self):
        return True

    async def generate_with_tools(self, messages, tools, max_tokens=1500):
        self.seen_messages.append([dict(m) for m in messages])
        return self.turns.pop(0) if self.turns else ToolTurn(text="DONE")


def _retrieved(question, visual_ranges, image_paths=()):
    # Frames already in image_paths came from visual_ranges, as retrieval reports them.
    return Retrieved(
        question=question, context="", sources=[], image_paths=list(image_paths), visual_context="",
        visual_sources=[], visual_query_used=None, visual_query_variants=[], audio_context="",
        audio_sources=[], visual_ranges=list(visual_ranges), scene_frames_attached=bool(image_paths),
    )


def _ctx_with_tree(monkeypatch, question, include_visuals=True):
    segments = [{"start": 0.0, "end": 5.0, "text": "intro", "speaker": "SPEAKER_00"}]
    tree = generator.new_tree(1)
    tree["scenes"] = [{"start": 0.0, "end": 3000.0, "text": "scene"}]
    tree["acts"] = [{"start": 0.0, "end": 3000.0, "text": "act"}]
    tree["episode"] = {"start": 0.0, "end": 3000.0, "text": "episode"}
    monkeypatch.setattr(agent.feature_flags, "is_enabled_for", lambda name, uid: True)
    monkeypatch.setattr(
        agent.repository, "read_own",
        lambda uid, vh, tok: {"status": "ready", "source_fingerprint": fingerprint(segments), "summary": tree},
    )
    return SimpleNamespace(
        request=SimpleNamespace(state=SimpleNamespace(), cookies={"auth_token": "jwt-a"}),
        chat_request=ChatRequest(
            question=question, video_hash=HASH, provider="openai", include_visuals=include_visuals,
            conversation_history=HISTORY, prior_visual_ranges=PRIOR,
        ),
        user_id=USER_A,
        owned_transcription={"transcription": {"segments": segments}},
        report_progress=True,
        include_visuals=include_visuals,
    )


def _augment(ctx, planner, retrieved):
    async def collect():
        return [item async for item in agent.augment(ctx, planner, retrieved)]

    return asyncio.run(collect())[-1]


def test_planner_is_told_the_active_scene_is_already_inspected(monkeypatch):
    question = "Why does he leave the table there?"  # broad, so the planner runs
    ctx = _ctx_with_tree(monkeypatch, question)
    planner = _Planner([])

    result = _augment(ctx, planner, _retrieved(question, PRIOR, ["https://signed/150.jpg"]))

    prompt = planner.seen_messages[0][1]["content"]
    assert "ACTIVE SCENE (already inspected; the question refers to it): 00:02:30-00:02:48" in prompt
    assert "do not call read_visuals for it again" in prompt
    assert result.tool_calls == []
    assert result.visual_ranges == PRIOR
    assert result.image_paths == ["https://signed/150.jpg"]


def test_planner_note_without_attached_frames_does_not_forbid_read_visuals(monkeypatch):
    question = "Why does he leave the table there?"
    ctx = _ctx_with_tree(monkeypatch, question, include_visuals=False)
    planner = _Planner([])

    _augment(ctx, planner, _retrieved(question, PRIOR))

    prompt = planner.seen_messages[0][1]["content"]
    assert "ACTIVE SCENE" in prompt
    assert "do not call read_visuals" not in prompt


def test_new_read_visuals_range_is_added_to_the_carried_ranges(monkeypatch):
    question = "Why does he leave the table there?"
    ctx = _ctx_with_tree(monkeypatch, question)
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)

    def fake_get_images(video_hash, user_id, start, end, limit=None, sign_urls=True):
        if not sign_urls:
            return [{"start_time": start, "end_time": start + 5.0, "caption": "Door closes"}]
        return [_frame(user_id, video_hash, start)]

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "get_images_in_range", fake_get_images)
    planner = _Planner([ToolTurn("", [ToolCall("1", "read_visuals", {"start": "03:00", "end": "03:20"})])])

    result = _augment(ctx, planner, _retrieved(question, PRIOR, ["https://signed/150.jpg"]))

    assert result.visual_ranges == [(150.0, 168.0), (180.0, 200.0)]
    # Frames now come from both the carried scene and the newly read one.
    assert any("150.00.jpg" in p for p in result.image_paths)
    assert any("180.00.jpg" in p for p in result.image_paths)


def test_without_a_summary_the_carried_ranges_pass_through(monkeypatch):
    monkeypatch.setattr(agent.feature_flags, "is_enabled_for", lambda name, uid: False)
    ctx = SimpleNamespace(chat_request=ChatRequest(question="q", video_hash=HASH), user_id=USER_A)

    result = _augment(ctx, _Planner([]), _retrieved("What is there?", PRIOR))

    assert result.visual_ranges == PRIOR


def test_merged_ranges_keep_the_newest_within_the_request_cap():
    ranges = [(float(i), float(i) + 1) for i in range(6)]
    assert merge_visual_ranges(ranges[:3], ranges[2:]) == ranges[2:]
    assert merge_visual_ranges([[1.0, 2.0]], [(1.0, 2.0)]) == [(1.0, 2.0)]


def test_scene_followup_about_something_visible_ranks_the_scenes_frames_by_the_question(monkeypatch):
    within = []
    vis, _ranges, clip_calls, _ = _run_visual(
        monkeypatch, "Is the cup still on the table there?", [(100.0, 120.0), (500.0, 520.0)], n_images=2,
        within=within,
    )
    assert len(within) == 1 and "cup" in within[0][0] and "table" in within[0][0]
    assert sorted(within[0][1]) == sorted(["i100.0", "i106.0", "i112.0", "i500.0", "i506.0", "i512.0"])
    assert clip_calls == []
    # The fake ranks later frames higher. Each scene keeps its best frame, in time order.
    assert ["112.00.jpg" in vis["image_paths"][0], "512.00.jpg" in vis["image_paths"][1]] == [True, True]
    assert "Frame at 512" in vis["visual_context"]  # captions of the range rows are kept


def test_broad_scene_question_keeps_even_sampling(monkeypatch):
    within = []
    _vis, range_calls, _clip, _ = _run_visual(monkeypatch, "What happens there?", PRIOR, within=within)
    assert within == []
    assert range_calls == [(HASH, USER_A, 150.0, 168.0, 6, True)]


def test_ranking_failure_falls_back_to_even_sampling(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("vectors unavailable")

    vis, range_calls, _clip, _ = _run_visual(monkeypatch, "Is the cup on the table there?", PRIOR)
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "search_images_within", broken)
    range_calls.clear()
    tok_u = _chat_user_id.set(USER_A)
    tok_h = _hash_resources_allowed.set(True)
    try:
        vis = asyncio.run(visual_retrieval._retrieve_visual_context(
            HASH, "Is the cup on the table there?", n_images=6, scene_ranges=PRIOR,
        ))
    finally:
        _chat_user_id.reset(tok_u)
        _hash_resources_allowed.reset(tok_h)
    assert range_calls[-1] == (HASH, USER_A, 150.0, 168.0, 6, True)
    assert len(vis["image_paths"]) == 3


def test_agent_range_frames_are_ranked_by_the_question(monkeypatch):
    within = []
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service, "get_images_in_range",
        lambda vh, uid, start, end, limit=None, sign_urls=True: [
            {"id": f"i{start + o}", "start_time": start + o, "caption": f"Frame at {start + o:.0f}"} for o in (0.0, 6.0)
        ],
    )

    def fake_within(video_hash, query, user_id, ids, n_results=5):
        within.append(query)
        return [_frame(user_id, video_hash, float(i[1:])) for i in ids][:n_results]

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "search_images_within", fake_within)
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "clip_embeddings_by_ids", lambda *a, **kw: {})
    ctx = SimpleNamespace(
        chat_request=ChatRequest(question="q", video_hash=HASH, include_visuals=True, n_images=6),
        user_id=USER_A,
        include_visuals=True,
    )
    updated = asyncio.run(agent._attach_visual_range_frames(
        ctx, _retrieved("Is the @dog still on the sofa there?", PRIOR), PRIOR
    ))
    assert within == ["Is the  dog still on the sofa there?"]
    assert len(updated.image_paths) == 2 and updated.scene_frames_attached


def test_ranking_reads_at_most_200_frames_spread_over_the_ranges(monkeypatch):
    seen = []
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service, "get_images_in_range",
        lambda vh, uid, start, end, limit=None, sign_urls=True: [
            {"id": f"i{start + o}", "start_time": start + o, "caption": None} for o in range(150)
        ],
    )

    def fake_within(video_hash, query, user_id, ids, n_results=5):
        seen.extend(ids)
        return [_frame(user_id, video_hash, float(i[1:])) for i in ids][:n_results]

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "search_images_within", fake_within)
    monkeypatch.setattr(visual_retrieval.image_embedding_service, "clip_embeddings_by_ids", lambda *a, **kw: {})
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)
    frames, ranked = asyncio.run(visual_retrieval._frames_for_ranges(
        HASH, USER_A, [(0.0, 150.0), (1000.0, 1150.0)], 6, "red car"
    ))
    assert ranked and len(frames) == 6
    assert len(seen) == 200
    assert min(float(i[1:]) for i in seen) == 0.0 and max(float(i[1:]) for i in seen) == 1149.0


@pytest.mark.parametrize("question, ranked", [
    ("Is the cup still on the table there?", True),
    ("What happens to the cup when he leaves?", True),
    ("Describe the red car", True),
    ("What happens there?", False),
    ("What happens after she stops talking?", False),
    ("What does he say at 10:00?", False),
    ("Describe what is going on", False),
    ("Who is the person there?", False),
    ("and what happens form the 45 minute mark till 48", False),
    ("What happens in the scene without dialogue around 3 minutes?", False),
    ("Is there music in the silent scene there?", False),
])
def test_only_questions_naming_something_to_look_for_are_ranked(question, ranked):
    assert visual_retrieval._has_visual_subject(question) is ranked


def test_scene_range_is_the_best_frames_scene_padded_and_clamped():
    frames = [_frame(USER_A, HASH, start) for start in (5.0, 20.0, 900.0)]  # score order; each frame lasts 5 s
    assert visual_retrieval._scene_ranges_around(frames) == [(0.0, 25.0)]
    frames = [_frame(USER_A, HASH, start) for start in (900.0, 100.0, 20.0)]
    assert visual_retrieval._scene_ranges_around(frames) == [(885.0, 920.0)]
    assert visual_retrieval._scene_ranges_around([]) == []


def test_search_answer_ranges_reach_the_next_turn_but_not_this_turns_planner(monkeypatch):
    question = "Why does he leave the table?"  # broad, so the planner runs; no scene reference
    ctx = _ctx_with_tree(monkeypatch, question)
    planner = _Planner([])
    retrieved = _retrieved(question, [], ["https://signed/150.jpg"])
    retrieved = replace(retrieved, followup_ranges=[(135.0, 170.0)])

    result = _augment(ctx, planner, retrieved)

    assert "ACTIVE SCENE" not in planner.seen_messages[0][1]["content"]
    assert result.visual_ranges == []
    assert result.next_turn_ranges == [(135.0, 170.0)]


def test_a_followup_that_names_nothing_searches_for_the_conversations_subject(monkeypatch):
    from services.chat import query

    monkeypatch.setattr(query, "_load_face_tag_names", lambda vh: [])
    history = [
        {"role": "user", "content": "Show me people in red jumpsuits with stacks of money."},
        {"role": "assistant", "content": "At [00:06:13] ..."},
        {"role": "user", "content": "What is in the background there?"},
        {"role": "assistant", "content": "Behind them ..."},
    ]
    resolved = query._resolve_contextual_visual_question("Show me another time that happens.", history, None, None, HASH)
    assert resolved == "Show me another time that happens. Show me people in red jumpsuits with stacks of money."
    # A follow-up that names its own subject keeps it.
    assert query._resolve_contextual_visual_question(
        "What is in the background there?", history, None, None, HASH
    ) == "What is in the background there?"
