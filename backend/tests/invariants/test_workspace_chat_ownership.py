"""Workspace chat searches only the authenticated caller's videos.

The body can't choose whose library is searched: scope="workspace" never runs the
single-video authorization (so another user's video_hash in the body does nothing), and
the search receives the id from the authenticated profile, never a body field.
"""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from models import ChatRequest
from routers import chat
from services.chat import workspace

LIBRARIES = {
    "user-a": [{"text": "A-OWN line", "metadata": {
        "video_hash": "hash-a", "job_id": "job-a", "filename": "a.mp4", "start": 0.0, "end": 5.0,
        "start_time": "00:00:00", "end_time": "00:00:05", "speaker": "Alex"}, "similarity": 0.9}],
    "user-b": [{"text": "B-SECRET line", "metadata": {
        "video_hash": "hash-b", "job_id": "job-b", "filename": "b.mp4", "start": 0.0, "end": 5.0,
        "start_time": "00:00:00", "end_time": "00:00:05", "speaker": "Blake"}, "similarity": 0.99}],
}


class Provider:
    def __init__(self, seen):
        self.seen = seen

    def supports_vision(self):
        return False

    async def generate(self, messages, **_kwargs):
        self.seen.append(messages[-1]["content"])
        return "answer"


@pytest.fixture
def env(monkeypatch):
    state = SimpleNamespace(searched_for=[], prompts=[], authorized=[])

    async def run_inline(func, *args, **kwargs):
        return func(*args, **kwargs)

    def search(query, user_id, n_results, per_video_limit):
        state.searched_for.append(user_id)
        return list(LIBRARIES.get(user_id, []))

    async def provider(*_args):
        return Provider(state.prompts)

    import middleware.quota
    import model_preloader
    import services.usage_meter

    monkeypatch.setattr(chat, "LLM_AVAILABLE", True)
    monkeypatch.setattr(chat, "_authorize_video", lambda _r, video_hash: state.authorized.append(video_hash))
    monkeypatch.setattr(middleware.quota, "check_can_chat", lambda _profile: None)
    monkeypatch.setattr(model_preloader, "models_ready", lambda: True)
    monkeypatch.setattr(services.usage_meter, "record_chat_message", lambda user, llm_tokens: None)
    service = SimpleNamespace(
        search_workspace_transcript_chunks=search,
        workspace_index_coverage=lambda user_id: {"completed_videos": 1, "indexed_videos": 1},
    )
    monkeypatch.setattr(workspace, "_embedding_service", lambda: service)
    monkeypatch.setattr(workspace, "_run_in_executor", run_inline)
    monkeypatch.setattr(workspace, "_get_chat_provider", provider)
    return state


def _hostile_body():
    # Another user's video and an extra user_id field: neither may pick the library.
    return ChatRequest.model_validate({
        "question": "What was said?", "scope": "workspace", "provider": "grok",
        "video_hash": "hash-b", "user_id": "user-b",
    })


def _as(user):
    profile = {"id": user} if user else None
    return SimpleNamespace(state=SimpleNamespace(profile=profile, user=profile))


def test_json_endpoint_searches_only_the_authenticated_callers_library(env):
    body = asyncio.run(chat.chat_with_video.__wrapped__(_as("user-a"), _hostile_body()))

    assert env.searched_for == ["user-a"]
    assert env.authorized == []
    assert [s["job_id"] for s in body["sources"]] == ["job-a"]
    assert "B-SECRET" not in env.prompts[0] and "A-OWN" in env.prompts[0]


def test_stream_endpoint_searches_only_the_authenticated_callers_library(env):
    async def collect():
        response = await chat.chat_with_video_stream.__wrapped__(_as("user-a"), _hostile_body())
        return [chunk async for chunk in response.body_iterator]

    events = "".join(asyncio.run(collect()))
    assert env.searched_for == ["user-a"]
    assert env.authorized == []
    assert "B-SECRET" not in events and "job-b" not in events


def _user_without_profile_id():
    # A session user the auth decorator let through, but no profile id: only the
    # profile id may select the library (request.state.user is not an owner check).
    return SimpleNamespace(state=SimpleNamespace(profile={}, user={"id": "user-b"}))


@pytest.mark.parametrize("endpoint", ["chat_with_video", "chat_with_video_stream"])
@pytest.mark.parametrize("request_factory", [lambda: _as(None), _user_without_profile_id])
def test_without_an_authenticated_profile_id_workspace_chat_fails_closed(env, endpoint, request_factory):
    with pytest.raises(HTTPException) as err:
        asyncio.run(getattr(chat, endpoint).__wrapped__(request_factory(), _hostile_body()))
    assert err.value.status_code == 401
    assert env.searched_for == []
    assert env.authorized == []


def test_workspace_search_never_queries_without_an_owner(monkeypatch):
    from services import transcript_embedding_service as module

    calls = []
    monkeypatch.setattr(module, "supabase", lambda: calls.append("client") or SimpleNamespace(
        rpc=lambda *args, **kwargs: calls.append(("rpc", args, kwargs))))
    service = module.TranscriptEmbeddingService()
    service._embedding_model = SimpleNamespace(encode=lambda *a, **k: calls.append("encode"))

    for owner in (None, ""):
        assert service.search_workspace_transcript_chunks("budget", owner) == []
        assert service.workspace_index_coverage(owner) == {"completed_videos": 0, "indexed_videos": 0}
    assert calls == []
