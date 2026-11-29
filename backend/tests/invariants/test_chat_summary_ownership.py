import asyncio
from types import SimpleNamespace

import pytest

from models import ChatRequest
from services.chat import agent
from services.chat.pipeline import Retrieved
from services.video_summaries import generator
from services.video_summaries.windows import fingerprint

SHARED_HASH = "c" * 64
TOKENS = {"jwt-a": "user-a", "jwt-b": "user-b"}
SEGMENTS = {
    "user-a": [{"start": 0.0, "end": 5.0, "text": "A-OWN line", "speaker": "SPEAKER_00"}],
    "user-b": [{"start": 0.0, "end": 5.0, "text": "B-SECRET line", "speaker": "SPEAKER_00"}],
}


def _tree(secret):
    tree = generator.new_tree(1)
    tree["scenes"] = [{"start": 0.0, "end": 5.0, "text": f"{secret} scene"}]
    tree["acts"] = [{"start": 0.0, "end": 5.0, "text": f"{secret} act"}]
    tree["episode"] = {"start": 0.0, "end": 5.0, "text": f"{secret} episode"}
    return tree


def _row(user, status="ready"):
    secret = "A-OWN" if user == "user-a" else "B-SECRET"
    return {"user_id": user, "video_hash": SHARED_HASH, "status": status,
            "source_fingerprint": fingerprint(SEGMENTS[user]), "summary": _tree(secret)}


@pytest.fixture
def db(monkeypatch):
    """video_summaries rows for both users of one file, read the way RLS answers them."""
    state = SimpleNamespace(rows={"user-a": _row("user-a"), "user-b": _row("user-b")}, reads=[])

    def read_own(user_id, video_hash, token):
        state.reads.append((user_id, token))
        caller = TOKENS.get(token)
        row = state.rows.get(caller)
        return row if row and row["user_id"] == user_id and row["video_hash"] == video_hash else None

    monkeypatch.setattr(agent.feature_flags, "is_enabled_for", lambda name, uid: True)
    monkeypatch.setattr(agent.repository, "read_own", read_own)
    return state


def _ctx(user, token):
    return SimpleNamespace(
        request=SimpleNamespace(state=SimpleNamespace(), cookies={"auth_token": token}),
        chat_request=ChatRequest(question="What is this about?", video_hash=SHARED_HASH, provider="openai"),
        user_id=user,
        owned_transcription={"transcription": {"segments": SEGMENTS[user]}},
        report_progress=False,
    )


def _retrieved():
    return Retrieved(
        question="What is this about?", context="ctx", sources=[], image_paths=[], visual_context="",
        visual_sources=[], visual_query_used=None, visual_query_variants=[], audio_context="", audio_sources=[],
    )


def _augment(ctx):
    async def run():
        items = [item async for item in agent.augment(ctx, SimpleNamespace(supports_tools=lambda: False), _retrieved())]
        return items[-1]
    return asyncio.run(run())


def test_a_sees_only_their_own_summary_of_a_shared_file(db):
    result = _augment(_ctx("user-a", "jwt-a"))
    assert "A-OWN episode" in result.overview_context
    assert "B-SECRET" not in result.overview_context
    assert db.reads == [("user-a", "jwt-a")]


def test_b_sees_only_their_own_summary_of_a_shared_file(db):
    result = _augment(_ctx("user-b", "jwt-b"))
    assert "B-SECRET episode" in result.overview_context and "A-OWN" not in result.overview_context


def test_without_an_own_summary_nothing_of_the_other_user_is_used(db):
    del db.rows["user-a"]
    result = _augment(_ctx("user-a", "jwt-a"))
    assert result.overview_context == "" and db.reads == [("user-a", "jwt-a")]


def test_a_summary_that_is_not_ready_is_never_used(db):
    db.rows["user-a"] = _row("user-a", status="generating")
    assert _augment(_ctx("user-a", "jwt-a")).overview_context == ""


def test_a_summary_of_an_older_transcript_is_never_used(db):
    db.rows["user-a"]["source_fingerprint"] = fingerprint(SEGMENTS["user-b"])
    assert _augment(_ctx("user-a", "jwt-a")).overview_context == ""
