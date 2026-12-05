import asyncio
from types import SimpleNamespace

import pytest

from llm_providers import ToolCall, ToolTurn
from models import ChatRequest
from services.chat import agent, visual_retrieval
from services.chat.context import _chat_user_id, _hash_resources_allowed
from services.chat.pipeline import Retrieved
from services.chat.query import _extract_time_range
from services.image_embedding_service import ImageEmbeddingService
from services.video_summaries import generator
from services.video_summaries.windows import fingerprint

USER_A = "user-a"
USER_B = "user-b"
HASH = "a" * 64


@pytest.mark.parametrize("question,expected", [
    ("and what happens form the 45 minute mark till 48", (2700.0, 2880.0)),
    ("What happens between 45 and 48 minutes?", (2700.0, 2880.0)),
    ("Show me minute 45 to 48", (2700.0, 2880.0)),
    ("What is going on from 45:00-48:00?", (2700.0, 2880.0)),
    ("From 00:45:00 to 00:48:00 what happens?", (2700.0, 2880.0)),
    ("Between 1:02:30 and 1:05:00", (3750.0, 3900.0)),
    ("From 120 to 180 seconds", (120.0, 180.0)),
    ("What happens at 45:30?", (2700.0, 2760.0)),
    ("What happens at the 49-minute mark?", (2925.0, 3000.0)),
    ("Around minute 49 what happens?", (2925.0, 3000.0)),
    ("What happens at 2 minutes and 30 seconds?", (105.0, 180.0)),
])
def test_extract_time_range_parses_explicit_timestamps(question, expected):
    assert _extract_time_range(question) == expected


@pytest.mark.parametrize("question", [
    "Who are the 3 men in the room?",
    "What happened in 1994?",
    "What happens between 2 people?",
    "2 minutes and 5 people entered",
    "She left 5 minutes ago",
    "Why is he wearing a red jumpsuit?",
    "From 48:00 to 45:00",
])
def test_extract_time_range_ignores_non_timestamps(question):
    assert _extract_time_range(question) is None


class _FakeTable:
    def __init__(self, rows):
        self._rows = rows
        self._filters = []

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def lte(self, col, val):
        self._filters.append(("lte", col, val))
        return self

    def gte(self, col, val):
        self._filters.append(("gte", col, val))
        return self

    def order(self, col, desc=False):
        self._order = (col, desc)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        out = []
        for row in self._rows:
            ok = True
            for op, col, val in self._filters:
                if op == "eq" and row.get(col) != val:
                    ok = False
                elif op == "lte" and not (row.get(col) <= val):
                    ok = False
                elif op == "gte" and not (row.get(col) >= val):
                    ok = False
            if ok:
                out.append(dict(row))
        out.sort(key=lambda r: r["start_time"])
        return SimpleNamespace(data=out[: getattr(self, "_limit", 200)])


class _FakeSupabase:
    def __init__(self, rows):
        self._rows = rows

    def table(self, name):
        assert name == "image_embeddings"
        return _FakeTable(self._rows)


def _sample_rows(user_id=USER_A, count=18, base_start=2704.0, step=10.0):
    return [
        {
            "id": f"img-{user_id}-{i}",
            "user_id": user_id,
            "video_hash": HASH,
            "segment_id": f"seg-{i}",
            "start_time": base_start + i * step,
            "end_time": base_start + i * step + 9.0,
            "speaker": "AMBIENT",
            "screenshot_url": f"screenshots/{user_id}/{HASH}/{base_start + i * step:.2f}.jpg",
            "caption": f"Frame {i} description",
        }
        for i in range(count)
    ]


def test_get_images_in_range_enforces_user_scoping_and_even_sampling(monkeypatch):
    rows = _sample_rows(USER_A, count=18) + _sample_rows(USER_B, count=4)
    svc = ImageEmbeddingService()
    monkeypatch.setattr("services.image_embedding_service.supabase", lambda: _FakeSupabase(rows))

    formatted_calls = []

    def fake_format(items, user_id, video_hash):
        formatted_calls.append((len(items), user_id, video_hash))
        return [
            {
                "screenshot_url": f"https://signed/{item['screenshot_url']}",
                "metadata": {
                    "video_hash": item["video_hash"],
                    "segment_id": item["segment_id"],
                    "image_embedding_id": item["id"],
                    "start": item["start_time"],
                    "end": item["end_time"],
                    "speaker": item["speaker"],
                },
                "similarity": item["similarity"],
            }
            for item in items
        ]

    monkeypatch.setattr(svc, "_format_search_results", fake_format)

    with pytest.raises(ValueError):
        svc.get_images_in_range(HASH, "", 2700.0, 2880.0, limit=6)

    assert svc.get_images_in_range(HASH, USER_A, float("nan"), 2880.0) == []
    assert svc.get_images_in_range(HASH, USER_A, 2700.0, float("inf")) == []

    res_a = svc.get_images_in_range(HASH, USER_A, 2700.0, 2880.0, limit=6, sign_urls=True)
    assert len(res_a) == 6
    assert res_a[0]["metadata"]["start"] == 2704.0
    assert res_a[-1]["metadata"]["start"] == 2874.0
    assert all(r["source"] == "time_range" for r in res_a)
    assert all(USER_A in r["screenshot_url"] for r in res_a)
    assert formatted_calls == [(6, USER_A, HASH)]

    res_b = svc.get_images_in_range(HASH, USER_B, 2700.0, 2880.0, limit=None, sign_urls=False)
    assert len(res_b) == 4
    assert all(r["id"].startswith(f"img-{USER_B}-") for r in res_b)
    assert len(formatted_calls) == 1


def test_visual_retrieval_uses_time_range_instead_of_clip(monkeypatch):
    range_calls = []
    clip_calls = []

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "indexed_image_count", lambda vh, uid: 1500)
    monkeypatch.setattr(visual_retrieval, "_extract_all_speakers_from_query", lambda q, vh: [])
    monkeypatch.setattr(visual_retrieval, "get_transcription_from_any_source", lambda vh: None)
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)

    def fake_range(video_hash, user_id, start, end, limit=None, sign_urls=True):
        range_calls.append((video_hash, user_id, start, end, limit, sign_urls))
        return [
            {
                "screenshot_url": f"https://signed/screenshots/{user_id}/{video_hash}/2714.27.jpg",
                "metadata": {"video_hash": video_hash, "segment_id": "s1", "start": 2714.27, "end": 2724.0, "speaker": "AMBIENT"},
                "similarity": 1.0,
                "caption": "Silent scene at 45:14",
                "source": "time_range",
            },
            {
                "screenshot_url": f"https://signed/screenshots/{user_id}/{video_hash}/2826.01.jpg",
                "metadata": {"video_hash": video_hash, "segment_id": "s2", "start": 2826.01, "end": 2836.0, "speaker": "VISUAL"},
                "similarity": 1.0,
                "caption": "Silent scene at 47:06",
                "source": "time_range",
            },
        ]

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "get_images_in_range", fake_range)
    monkeypatch.setattr(
        visual_retrieval.image_embedding_service,
        "search_images_exact",
        lambda *a, **kw: clip_calls.append(a) or [],
    )

    tok_u = _chat_user_id.set(USER_A)
    tok_h = _hash_resources_allowed.set(True)
    try:
        vis = asyncio.run(
            visual_retrieval._retrieve_visual_context(
                HASH, "and what happens form the 45 minute mark till 48", n_images=6
            )
        )
    finally:
        _chat_user_id.reset(tok_u)
        _hash_resources_allowed.reset(tok_h)

    assert range_calls == [(HASH, USER_A, 2700.0, 2880.0, 6, True)]
    assert clip_calls == []
    assert len(vis["image_paths"]) == 2
    assert vis["visual_sources"][0]["evidence_label"] == "Time range"
    assert "Silent scene at 45:14" in vis["visual_context"]
    assert "Silent scene at 47:06" in vis["visual_context"]
    diag = vis["visual_diagnostics"]
    assert diag.path == "time_range"
    assert diag.strategies["time_range"]["returned"] == 2
    assert len(diag.selected) == 2 and diag.temporal["clusters"] == 2


class _Planner:
    def __init__(self, turns):
        self.turns = list(turns)
        self.seen_messages = []

    def supports_tools(self):
        return True

    async def generate_with_tools(self, messages, tools, max_tokens=1500):
        self.seen_messages.append([dict(m) for m in messages])
        return self.turns.pop(0) if self.turns else ToolTurn(text="DONE")


def test_agent_read_visuals_adds_captions_and_attaches_signed_frames(monkeypatch):
    segments = [{"start": 0.0, "end": 5.0, "text": "intro", "speaker": "SPEAKER_00"}]
    tree = generator.new_tree(1)
    tree["scenes"] = [{"start": 0.0, "end": 3000.0, "text": "scene"}]
    tree["acts"] = [{"start": 0.0, "end": 3000.0, "text": "act"}]
    tree["episode"] = {"start": 0.0, "end": 3000.0, "text": "episode"}

    monkeypatch.setattr(agent.feature_flags, "is_enabled_for", lambda name, uid: True)
    monkeypatch.setattr(
        agent.repository,
        "read_own",
        lambda uid, vh, tok: {"user_id": uid, "status": "ready", "source_fingerprint": fingerprint(segments), "summary": tree},
    )
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)

    calls = []

    def fake_get_images(video_hash, user_id, start, end, limit=None, sign_urls=True):
        calls.append((video_hash, user_id, start, end, limit, sign_urls))
        if not sign_urls:
            return [
                {"id": "i1", "start_time": 2714.0, "end_time": 2724.0, "speaker": "AMBIENT", "caption": "Quiet room <script>"},
                {"id": "i2", "start_time": 2826.0, "end_time": 2836.0, "speaker": "VISUAL", "caption": "Door closes"},
            ]
        return [
            {
                "screenshot_url": f"https://signed/screenshots/{user_id}/{video_hash}/2714.00.jpg",
                "metadata": {"video_hash": video_hash, "segment_id": "s1", "image_embedding_id": "i1", "start": 2714.0, "end": 2724.0, "speaker": "AMBIENT"},
                "similarity": 1.0,
                "caption": "Quiet room <script>",
                "source": "time_range",
            },
            {
                "screenshot_url": f"https://signed/screenshots/{user_id}/{video_hash}/2826.00.jpg",
                "metadata": {"video_hash": video_hash, "segment_id": "s2", "image_embedding_id": "i2", "start": 2826.0, "end": 2836.0, "speaker": "VISUAL"},
                "similarity": 1.0,
                "caption": "Door closes",
                "source": "time_range",
            },
        ]

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "get_images_in_range", fake_get_images)

    planner = _Planner([
        ToolTurn("", [ToolCall("1", "read_visuals", {"start": "45:00", "end": "48:00", "user_id": USER_B, "video_hash": "b" * 64})]),
    ])
    ctx = SimpleNamespace(
        request=SimpleNamespace(state=SimpleNamespace(), cookies={"auth_token": "jwt-a"}),
        chat_request=ChatRequest(question="What happens after she stops talking?", video_hash=HASH, provider="openai", include_visuals=True),
        user_id=USER_A,
        owned_transcription={"transcription": {"segments": segments}},
        report_progress=True,
        include_visuals=True,
    )
    initial = Retrieved(
        question="What happens after she stops talking?",
        context="",
        sources=[],
        image_paths=["https://signed/old_unrelated.jpg"],
        visual_context="old unrelated",
        visual_sources=[],
        visual_query_used=None,
        visual_query_variants=[],
        audio_context="",
        audio_sources=[],
    )

    async def collect():
        return [item async for item in agent.augment(ctx, planner, initial)]

    items = asyncio.run(collect())
    result = items[-1]

    assert calls[0] == (HASH, USER_A, 2700.0, 2880.0, None, False)
    assert calls[1] == (HASH, USER_A, 2700.0, 2880.0, 6, True)
    assert [c["name"] for c in result.tool_calls] == ["read_visuals"]
    assert result.tool_calls[0]["label"] == "Reading visuals 00:45:00-00:48:00"
    assert "Door closes" in result.overview_context
    assert "<script>" not in result.overview_context
    assert len(result.image_paths) == 2
    assert "2714.00.jpg" in result.image_paths[0]
    assert "2826.00.jpg" in result.image_paths[1]
    assert result.visual_sources[0]["evidence_label"] == "Time range"


def test_attach_visual_range_frames_evenly_samples_across_multiple_ranges(monkeypatch):
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)

    def fake_get_images(video_hash, user_id, start, end, limit=None, sign_urls=True):
        return [
            {
                "screenshot_url": f"https://signed/{start + offset:.2f}.jpg",
                "metadata": {
                    "video_hash": video_hash,
                    "segment_id": f"s-{start}-{offset}",
                    "image_embedding_id": f"id-{start}-{offset}",
                    "start": start + offset,
                    "end": start + offset + 5.0,
                    "speaker": "VISUAL",
                },
                "similarity": 1.0,
                "caption": f"Frame {start + offset:.0f}",
                "source": "time_range",
            }
            for offset in (0.0, 10.0)
        ]

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "get_images_in_range", fake_get_images)
    ctx = SimpleNamespace(
        chat_request=ChatRequest(question="q", video_hash=HASH, provider="openai", include_visuals=True, n_images=6),
        user_id=USER_A,
        include_visuals=True,
    )
    initial = Retrieved(
        question="q",
        context="",
        sources=[],
        image_paths=[],
        visual_context="",
        visual_sources=[],
        visual_query_used=None,
        visual_query_variants=[],
        audio_context="",
        audio_sources=[],
    )
    ranges = [(100.0, 120.0), (500.0, 520.0), (1000.0, 1020.0), (2000.0, 2020.0)]
    updated = asyncio.run(agent._attach_visual_range_frames(ctx, initial, ranges))
    assert len(updated.image_paths) == 6
    assert any("100.00.jpg" in p for p in updated.image_paths)
    assert any("2010.00.jpg" in p for p in updated.image_paths)



@pytest.mark.parametrize("evidence, label", [("not_found_in_checked", "Not checked"), (None, "Time range")])
def test_agent_range_frames_after_a_not_found_check_are_labelled_not_checked(monkeypatch, evidence, label):
    monkeypatch.setattr(visual_retrieval, "_owner_scoped_screenshot_url", lambda ref, vh: ref)

    def fake_get_images(video_hash, user_id, start, end, limit=None, sign_urls=True):
        return [{
            "screenshot_url": f"https://signed/{start + offset:.2f}.jpg",
            "metadata": {"video_hash": video_hash, "segment_id": f"s{offset}", "image_embedding_id": f"i{offset}",
                         "start": start + offset, "end": start + offset + 5.0, "speaker": "VISUAL"},
            "similarity": 1.0, "caption": "Frame", "source": "time_range",
        } for offset in (0.0, 10.0)]

    monkeypatch.setattr(visual_retrieval.image_embedding_service, "get_images_in_range", fake_get_images)
    ctx = SimpleNamespace(
        chat_request=ChatRequest(question="q", video_hash=HASH, provider="openai", include_visuals=True),
        user_id=USER_A,
        include_visuals=True,
    )
    initial = Retrieved(
        question="q", context="", sources=[], image_paths=[], visual_context="", visual_sources=[],
        visual_query_used=None, visual_query_variants=[], audio_context="", audio_sources=[],
        visual_evidence=evidence,
    )

    updated = asyncio.run(agent._attach_visual_range_frames(ctx, initial, [(300.0, 320.0)]))

    assert [s["evidence_label"] for s in updated.visual_sources] == [label, label]
