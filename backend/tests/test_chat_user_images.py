import asyncio
import base64
import io
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import ValidationError

from llm_providers import _load_image_as_base64
from models.chat import ChatRequest, UserImageAttachment
from services.chat import pipeline
from services.chat.prompt import _build_chat_messages


def _make_png_b64(width: int = 8, height: int = 8) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(120, 40, 200)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_user_image_attachment_validation():
    raw_b64 = _make_png_b64()
    data_url = f"data:image/png;base64,{raw_b64}"

    att_url = UserImageAttachment(data=data_url, media_type="image/png", name="ref.png")
    assert att_url.data == data_url

    att_upper = UserImageAttachment(data=f"DATA:IMAGE/PNG;base64,{raw_b64}", media_type="image/png")
    assert att_upper.data == data_url

    att_raw = UserImageAttachment(data=raw_b64, media_type="image/png")
    assert att_raw.data == raw_b64

    with pytest.raises(ValidationError):
        UserImageAttachment(data="not-valid-base64!!!", media_type="image/png")

    with pytest.raises(ValidationError):
        UserImageAttachment(data=f"data:image/svg+xml;base64,{raw_b64}", media_type="image/png")


def test_chat_request_enforces_max_four_user_images():
    data_url = f"data:image/png;base64,{_make_png_b64()}"
    attachments = [
        UserImageAttachment(data=data_url, media_type="image/png", name=f"img-{i}.png")
        for i in range(5)
    ]
    with pytest.raises(ValidationError):
        ChatRequest(question="What is this?", video_hash="abc", user_images=attachments)


def test_load_image_as_base64_accepts_inline_data_url():
    data_url = f"data:image/png;base64,{_make_png_b64(16, 16)}"
    loaded = _load_image_as_base64(data_url)
    assert loaded is not None
    encoded, media_type = loaded
    assert media_type == "image/jpeg"
    decoded = base64.b64decode(encoded)
    img = Image.open(io.BytesIO(decoded))
    assert img.size == (16, 16)


def test_build_chat_messages_describes_user_uploaded_images():
    messages = _build_chat_messages(
        question="Does this diagram match the video?",
        context="Speaker 1 [00:00:10]: Here is the chart.",
        visual_context="Screenshot 1 at 00:00:10",
        audio_context="",
        has_images=True,
        custom_instructions=None,
        conversation_history=None,
        user_image_names=["diagram.png"],
        screenshot_count=2,
    )
    user_turn = messages[-1]["content"]
    assert "USER-UPLOADED IMAGES" in user_turn
    assert "first 2 attached image(s) are screenshots extracted from the video" in user_turn
    assert "diagram.png" in user_turn


def test_prepare_generation_appends_user_images_even_without_video_screenshots(monkeypatch):
    class _FakeVisionProvider:
        model = "fake-vision"

        def supports_vision(self) -> bool:
            return True

    async def _fake_get_chat_provider(*_args, **_kwargs):
        return _FakeVisionProvider()

    async def _fake_get_planner_provider(*_args, **_kwargs):
        return _FakeVisionProvider()

    async def _fake_augment(_ctx, _planner, retrieved):
        yield retrieved

    monkeypatch.setattr(pipeline, "_get_chat_provider", _fake_get_chat_provider)
    monkeypatch.setattr(pipeline, "_get_planner_provider", _fake_get_planner_provider)
    monkeypatch.setattr(pipeline, "augment_with_summaries", _fake_augment)

    raw_b64 = _make_png_b64()
    req = ChatRequest(
        question="What is in my uploaded image?",
        video_hash="vid123",
        include_visuals=False,
        user_images=[UserImageAttachment(data=raw_b64, media_type="image/png", name="notes.png")],
    )
    ctx = pipeline.ChatContext(
        request=SimpleNamespace(state=SimpleNamespace(profile={})),
        chat_request=req,
        user_id="user-1",
        owned_transcription={},
    )
    retrieved = pipeline.Retrieved(
        question=req.question,
        context="[00:00:05] Speaker 1: Hello",
        sources=[{"start": 5, "end": 8, "speaker": "Speaker 1", "text": "Hello"}],
        image_paths=[],
        visual_context="",
        visual_sources=[],
        visual_query_used=None,
        visual_query_variants=[],
        audio_context="",
        audio_sources=[],
    )

    prepared = asyncio.run(pipeline.final_result(pipeline.prepare_generation(ctx, retrieved)))
    assert prepared.use_images is True
    assert len(prepared.image_paths) == 1
    assert prepared.image_paths[0].startswith("data:image/png;base64,")
    assert "notes.png" in prepared.messages[-1]["content"]
