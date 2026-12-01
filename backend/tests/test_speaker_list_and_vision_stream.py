import asyncio
import sys
from types import SimpleNamespace

from services.chat import pipeline
from speaker_recognition import SpeakerRecognitionSystem, SupabaseService


def test_speaker_recognition_list_speakers_does_not_load_pyannote(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyannote", None)
    monkeypatch.setitem(sys.modules, "pyannote.audio", None)

    class _Query:
        def select(self, *_args, **_kwargs):
            return self

        def eq(self, *_args, **_kwargs):
            return self

        def execute(self):
            return SimpleNamespace(data=[{"speaker_name": "Alice"}])

    class _Client:
        def table(self, name):
            assert name == "speaker_voiceprints"
            return _Query()

    monkeypatch.setattr(SupabaseService, "get_client", staticmethod(lambda: _Client()))

    system = SpeakerRecognitionSystem()
    assert system.list_speakers("user-1") == ["Alice"]


def test_stream_answer_vision_closes_cleanly_without_stop_async_iteration_error(capsys):
    fallback_called = False

    class _FakeVisionProvider:
        async def generate_with_images_stream(self, *_args, **_kwargs):
            yield "Hello "
            yield "world from vision stream!"

        async def generate_with_images(self, *_args, **_kwargs):
            nonlocal fallback_called
            fallback_called = True
            return "fallback"

    prepared = pipeline.Prepared(
        provider=_FakeVisionProvider(),
        messages=[{"role": "user", "content": "hi"}],
        image_paths=["data:image/png;base64,AAAA"],
        use_images=True,
        text_only_with_images=False,
    )

    async def _collect():
        return [event async for event in pipeline.stream_answer(prepared, "grok")]

    events = asyncio.run(_collect())
    tokens = [e["content"] for e in events if e.get("type") == "token"]
    assert "".join(tokens) == "Hello world from vision stream!"
    assert fallback_called is False
    assert "StopAsyncIteration" not in capsys.readouterr().out
