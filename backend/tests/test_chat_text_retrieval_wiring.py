"""_retrieve_text_context end to end: which searches it runs, for whom, and what reaches the prompt.

The helpers it combines (neighbour expansion, lexical matches, merging, formatting)
have their own tests in test_chat_retrieval_context.py, and the chat pipeline stubs
this function out. These tests run the real function with only the vector store,
the transcript lookup and the speaker lookup faked.
"""
import asyncio

import pytest

from services.chat import text_retrieval
from services.chat.context import _chat_user_id

HASH = "hash-1"


def _segments(count=30):
    segments = [
        {"start": float(i * 10), "end": float(i * 10 + 9), "text": f"filler line {i}", "speaker": "SPEAKER_00"}
        for i in range(count)
    ]
    segments[4]["text"] = "the reactor coolant pump failed this morning"
    segments[5]["text"] = "nobody noticed until the alarm went off"
    segments[25]["text"] = "the coolant was replaced last year"
    segments[12]["speaker"] = "Alice"
    segments[12]["text"] = "Alice explains the budget"
    return segments


def _hit(segment, similarity=0.9):
    return {
        "text": segment["text"],
        "metadata": {
            "video_hash": HASH,
            "start": segment["start"],
            "end": segment["end"],
            "start_time": f"{segment['start']:.0f}",
            "end_time": f"{segment['end']:.0f}",
            "speaker": segment["speaker"],
        },
        "similarity": similarity,
    }


class FakeStore:
    def __init__(self, results_per_search):
        self.results = list(results_per_search)
        self.searches = []
        self.indexed = []

    def search_transcript_chunks(self, video_hash, query, user_id, n_results=5):
        self.searches.append((video_hash, query, user_id, n_results))
        return self.results.pop(0) if self.results else []

    def index_transcript_chunks(self, video_hash, segments, user_id):
        self.indexed.append((video_hash, len(segments), user_id))


@pytest.fixture
def retrieval(monkeypatch):
    def setup(results_per_search, segments=None, user_id="user-a", speakers=()):
        store = FakeStore(results_per_search)
        segments = _segments() if segments is None else segments
        lookups = []

        def get_transcription(video_hash, user_id=None, refresh_screenshot_urls=False):
            lookups.append((video_hash, user_id or _chat_user_id.get()))
            return {"transcription": {"segments": segments}}

        monkeypatch.setattr(text_retrieval, "transcript_embedding_service", store)
        monkeypatch.setattr(text_retrieval, "get_transcription_from_any_source", get_transcription)
        monkeypatch.setattr(text_retrieval, "_extract_all_speakers_from_query", lambda q, h: list(speakers))

        def run(question, n_results=5):
            async def go():
                token = _chat_user_id.set(user_id)
                try:
                    return await text_retrieval._retrieve_text_context(HASH, question, n_results)
                finally:
                    _chat_user_id.reset(token)
            return asyncio.run(go())

        return store, lookups, segments, run

    return setup


def test_without_a_chat_user_nothing_is_searched(retrieval):
    store, lookups, _, run = retrieval([[{"text": "x"}]], user_id=None)

    assert run("what failed?") == ([], "", [])
    assert store.searches == [] and store.indexed == [] and lookups == []


def test_search_and_transcript_are_scoped_to_the_chat_user(retrieval):
    segments = _segments()
    store, lookups, _, run = retrieval([[_hit(segments[4])]], segments=segments, user_id="user-b")

    run("what failed?", n_results=7)

    assert [(h, u, n) for h, _q, u, n in store.searches] == [(HASH, "user-b", 7)]
    assert lookups and all(entry == (HASH, "user-b") for entry in lookups)


def test_a_missing_index_is_built_once_from_the_transcript_and_searched_again(retrieval):
    segments = _segments()
    store, _, _, run = retrieval([[], [_hit(segments[4])]], segments=segments)

    results, context, sources = run("what failed this morning?")

    assert store.indexed == [(HASH, len(segments), "user-a")]
    assert len(store.searches) == 2
    assert "the reactor coolant pump failed this morning" in context
    assert any(s["tier"] == "semantic_hit" and s["start"] == 40.0 for s in sources)


def test_a_named_speaker_answers_from_their_own_segments_when_search_finds_nothing(retrieval):
    store, _, _, run = retrieval([[], []], speakers=["Alice"])

    results, context, sources = run("what does Alice say?")

    assert [s["tier"] for s in sources] == ["speaker_match"]
    assert sources[0]["speaker"] == "Alice"
    assert "Alice explains the budget" in context


def test_keyword_matches_answer_when_search_and_speakers_find_nothing(retrieval):
    store, _, _, run = retrieval([[], []])

    results, context, sources = run("what happened to the coolant pump?")

    assert sources and {s["tier"] for s in sources} == {"lexical"}
    assert "the reactor coolant pump failed this morning" in context
    assert "filler line 15" not in context


def test_nothing_found_anywhere_gives_an_empty_context(retrieval):
    store, _, _, run = retrieval([[], []])

    assert run("zzz qqq?") == ([], "", [])


def test_a_hit_brings_its_neighbours_and_far_keyword_matches_into_the_context(retrieval):
    segments = _segments()
    store, _, _, run = retrieval([[_hit(segments[4])]], segments=segments)

    results, context, sources = run("what happened to the coolant?")

    tiers = {s["start"]: s["tier"] for s in sources}
    assert tiers[40.0] == "semantic_hit"
    # Segments 3-5 are the hit's own chunk; one whole chunk further out on each side is read too.
    assert tiers[20.0] == "neighbor" and tiers[60.0] == "neighbor"
    # Segment 25 is far outside the hit's window; only the lexical merge can bring it in.
    assert tiers[250.0] == "lexical"
    assert context.startswith("TOP RANKED SEMANTIC MATCHES")
    assert len(results) == len(sources)


def test_a_causal_question_reads_further_after_the_hit(retrieval):
    segments = _segments()
    plain_store, _, _, plain = retrieval([[_hit(segments[4])]], segments=segments)
    _, _, plain_sources = plain("what did the pump do?")
    causal_store, _, _, causal = retrieval([[_hit(segments[4])]], segments=segments)
    _, _, causal_sources = causal("why did the pump fail?")

    plain_last = max(s["start"] for s in plain_sources if s["tier"] != "lexical")
    causal_last = max(s["start"] for s in causal_sources if s["tier"] != "lexical")
    assert causal_last > plain_last


def test_passed_segments_are_used_for_reindexing_without_a_transcript_lookup(retrieval):
    owned = _segments()
    store, lookups, _, _run = retrieval([[], [_hit(owned[4])]], segments=[])

    async def go():
        token = _chat_user_id.set("user-a")
        try:
            return await text_retrieval._retrieve_text_context(HASH, "what failed this morning?", 5, segments=owned)
        finally:
            _chat_user_id.reset(token)

    _results, context, _sources = asyncio.run(go())

    assert lookups == []
    assert store.indexed == [(HASH, len(owned), "user-a")]
    assert "the reactor coolant pump failed this morning" in context
