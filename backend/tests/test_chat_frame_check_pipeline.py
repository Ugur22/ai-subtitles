import asyncio

from models import ChatRequest
from routers import chat
from services.chat import pipeline
from test_chat_pipeline import ANSWER, TEXT_SOURCES, _of_type, _request, _stream_events

pytest_plugins = ["test_chat_pipeline"]

NOTE = "Screenshot check: none of the checked screenshots shows it."


def _not_found(monkeypatch):
    async def visual_context(_video, _question, _n, **_kwargs):
        return {
            "images_indexed": True,
            "image_paths": [],
            "visual_context": NOTE,
            "visual_sources": [],
            "visual_query_used": "show me the police car",
            "visual_query_variants": ["police car"],
            "image_results": [],
            "followup_ranges": [],
            "visual_evidence": "not_found_in_checked",
        }

    monkeypatch.setattr(pipeline, "_retrieve_visual_context", visual_context)


def _visual_request(**extra):
    return ChatRequest(question="Show me the police car", video_hash="vh", include_visuals=True, provider="grok", **extra)


def test_with_nothing_else_to_answer_from_chat_says_not_found_in_the_frames_checked(chat_env, monkeypatch):
    chat_env.search_hits = []
    _not_found(monkeypatch)

    body = asyncio.run(chat.chat_with_video.__wrapped__(_request(), _visual_request()))
    events = _stream_events(_visual_request())

    assert body["answer"] == pipeline.NOT_FOUND_IN_CHECKED_ANSWER != pipeline.NO_RESULTS_ANSWER
    assert "".join(e["content"] for e in _of_type(events, "token")) == pipeline.NOT_FOUND_IN_CHECKED_ANSWER
    assert "not in the video" not in pipeline.NOT_FOUND_IN_CHECKED_ANSWER
    assert chat_env.metered == []


def test_with_transcript_hits_the_note_reaches_the_model_and_sources_stay(chat_env, monkeypatch):
    _not_found(monkeypatch)
    seen = []

    class Provider:
        def supports_vision(self):
            return True

        async def generate(self, messages, **_kwargs):
            seen.append(messages)
            return ANSWER

    async def provider(*_args):
        return Provider()

    monkeypatch.setattr(pipeline, "_get_chat_provider", provider)
    body = asyncio.run(chat.chat_with_video.__wrapped__(_request(), _visual_request()))

    assert body["answer"] == ANSWER
    assert body["sources"] == TEXT_SOURCES
    assert any(NOTE in str(message.get("content")) for message in seen[0])


def test_attached_user_images_still_reach_the_model(chat_env, monkeypatch):
    chat_env.search_hits = []
    _not_found(monkeypatch)
    request = _visual_request(user_images=[{"data": "iVBORw0KGgo=", "media_type": "image/png", "name": "mine"}])
    ctx = pipeline.ChatContext(request=_request(), chat_request=request, user_id="owner-1", owned_transcription={})

    async def collect():
        return [item async for item in pipeline.retrieve(ctx)]

    items = asyncio.run(collect())
    assert not any(isinstance(item, pipeline.EarlyAnswer) for item in items)
    retrieved = items[-1]
    assert isinstance(retrieved, pipeline.Retrieved)
    assert retrieved.visual_evidence == "not_found_in_checked"


def test_frames_the_check_confirmed_are_kept_for_the_planner(chat_env, monkeypatch):
    yes = {"screenshot_url": "https://signed/a.jpg", "metadata": {"start": 10.0, "end": 15.0}, "frame_check": "yes"}
    unsure = {"screenshot_url": "https://signed/b.jpg", "metadata": {"start": 40.0, "end": 45.0}, "frame_check": "unsure"}
    unchecked = {"screenshot_url": "https://signed/c.jpg", "metadata": {"start": 70.0, "end": 75.0}}

    async def visual_context(_video, _question, _n, **_kwargs):
        return {
            "images_indexed": True, "image_paths": ["https://signed/a.jpg", "https://signed/b.jpg", "https://signed/c.jpg"],
            "visual_context": "", "visual_sources": [], "visual_query_used": "police car", "visual_query_variants": [],
            "image_results": [yes, unsure, unchecked], "followup_ranges": [], "visual_evidence": None,
            "frames_checked": 2,
        }

    monkeypatch.setattr(pipeline, "_retrieve_visual_context", visual_context)
    ctx = pipeline.ChatContext(request=_request(), chat_request=_visual_request(), user_id="owner-1", owned_transcription={})

    async def collect():
        return [item async for item in pipeline.retrieve(ctx)]

    retrieved = asyncio.run(collect())[-1]
    assert isinstance(retrieved, pipeline.Retrieved)
    assert retrieved.confirmed_frames == [yes]
    assert retrieved.frames_checked == 2
