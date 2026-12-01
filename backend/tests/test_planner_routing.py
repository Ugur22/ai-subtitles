import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from services.chat import pipeline, providers
from services.model_catalog import select_fast_planner_model


class TestSelectFastPlannerModel:
    def test_anthropic_picks_newest_haiku_for_heavy_models(self):
        models = [
            "claude-opus-4-20250514",
            "claude-sonnet-4-20250514",
            "claude-3-5-haiku-20241022",
            "claude-haiku-4-5-20251001",
        ]
        model, effort = select_fast_planner_model("anthropic", "claude-opus-4-20250514", models)
        assert model == "claude-haiku-4-5-20251001"
        assert effort is None

    def test_anthropic_keeps_haiku_when_already_selected(self):
        model, effort = select_fast_planner_model(
            "anthropic", "claude-haiku-4-5-20251001", ["claude-haiku-4-5-20251001"]
        )
        assert model == "claude-haiku-4-5-20251001"
        assert effort is None

    def test_openai_prefers_gpt_4_1_mini(self):
        models = ["gpt-4.1", "gpt-4.1-mini", "gpt-4o-mini"]
        model, effort = select_fast_planner_model("openai", "gpt-4.1", models)
        assert model == "gpt-4.1-mini"
        assert effort is None

    def test_grok_prefers_fast_non_reasoning_when_available(self):
        models = ["grok-4.6", "grok-4-fast-reasoning", "grok-4-fast-non-reasoning"]
        model, effort = select_fast_planner_model("grok", "grok-4.6", models)
        assert model == "grok-4-fast-non-reasoning"
        assert effort is None

    def test_grok_downgrades_reasoning_effort_when_no_fast_model_listed(self):
        model, effort = select_fast_planner_model("grok", "grok-4.6", ["grok-4.6"])
        assert model == "grok-4.6"
        assert effort == "low"

    def test_deepseek_switches_reasoner_to_chat(self):
        model, effort = select_fast_planner_model("deepseek", "deepseek-reasoner", [])
        assert model == "deepseek-chat"
        assert effort is None

    def test_groq_and_ollama_keep_answer_model(self):
        assert select_fast_planner_model("groq", "llama-3.3-70b-versatile", []) == (
            "llama-3.3-70b-versatile",
            None,
        )
        assert select_fast_planner_model("ollama", "llama3.2", []) == ("llama3.2", None)


class TestGetPlannerProvider:
    def test_same_mode_returns_fallback_without_lookup(self):
        fallback = SimpleNamespace(model="claude-opus-4", reasoning_effort=None)
        req = SimpleNamespace(state=SimpleNamespace(profile={"id": "u1"}))
        result = asyncio.run(
            providers._get_planner_provider(
                req, "anthropic", "claude-opus-4", fallback, planner_mode="same"
            )
        )
        assert result is fallback

    def test_auto_mode_uses_fast_sibling_with_same_key(self, monkeypatch):
        fallback = SimpleNamespace(model="claude-opus-4", reasoning_effort=None)
        fast = SimpleNamespace(model="claude-haiku-4-5", reasoning_effort=None)
        req = SimpleNamespace(state=SimpleNamespace(profile={"id": "u1"}))

        monkeypatch.setattr(providers, "_get_saved_provider_key", AsyncMock(return_value="sk-ant-test"))
        monkeypatch.setattr(
            providers,
            "list_models",
            AsyncMock(return_value=["claude-opus-4", "claude-haiku-4-5"]),
        )
        captured = {}

        def fake_get_provider(name, api_key_override=None, model_override=None, reasoning_effort=None):
            captured.update(
                name=name,
                api_key_override=api_key_override,
                model_override=model_override,
                reasoning_effort=reasoning_effort,
            )
            return fast

        monkeypatch.setattr(providers.llm_manager, "get_provider", fake_get_provider)

        result = asyncio.run(
            providers._get_planner_provider(
                req, "anthropic", "claude-opus-4", fallback, planner_mode="auto"
            )
        )
        assert result is fast
        assert captured == {
            "name": "anthropic",
            "api_key_override": "sk-ant-test",
            "model_override": "claude-haiku-4-5",
            "reasoning_effort": None,
        }


class TestVisionStreaming:
    def test_stream_answer_yields_vision_chunks_incrementally(self):
        class StreamingVisionProvider:
            async def generate_with_images_stream(self, messages, image_paths, temperature=0.7, max_tokens=2000):
                for part in ("The astronaut ", "stands beside ", "the lunar lander."):
                    yield part

            async def generate_with_images(self, *args, **kwargs):
                raise AssertionError("Should not fall back when streaming succeeds")

        prepared = pipeline.Prepared(
            provider=StreamingVisionProvider(),
            messages=[{"role": "user", "content": "What is shown?"}],
            image_paths=["/tmp/frame.jpg"],
            use_images=True,
            text_only_with_images=False,
        )

        async def collect():
            return [ev async for ev in pipeline.stream_answer(prepared, "grok")]

        events = asyncio.run(collect())
        tokens = [e["content"] for e in events if e.get("type") == "token"]
        assert tokens == ["The astronaut ", "stands beside ", "the lunar lander."]
