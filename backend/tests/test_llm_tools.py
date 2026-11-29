import asyncio
import copy
import json

import httpx
import pytest

import llm_providers
from llm_providers import ToolCall, llm_manager

TOOLS = [{"name": "read_transcript", "description": "d",
          "parameters": {"type": "object", "properties": {"start": {"type": "string"}}}}]
HISTORY = [
    {"role": "system", "content": "plan"},
    {"role": "user", "content": "question"},
    {"role": "assistant", "content": "", "tool_calls": [
        ToolCall("c1", "read_transcript", {"start": "60"}), ToolCall("c2", "list_scenes", {})]},
    {"role": "tool", "tool_call_id": "c1", "name": "read_transcript", "content": "lines"},
    {"role": "tool", "tool_call_id": "c2", "name": "list_scenes", "content": "scenes"},
]


@pytest.fixture
def http(monkeypatch):
    seen = {"requests": [], "reply": None, "status": 200}
    real_client = httpx.AsyncClient

    def handler(request):
        seen["requests"].append(request)
        return httpx.Response(seen["status"], json=seen["reply"]) if seen["status"] == 200 else \
            httpx.Response(seen["status"], text=seen["reply"])

    monkeypatch.setattr(llm_providers.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    llm_providers._TOOLS_REFUSED.clear()
    yield seen
    llm_providers._TOOLS_REFUSED.clear()


def provider(name, model=None):
    return llm_manager.get_provider(name, api_key_override="sk-test", model_override=model)


def body(seen):
    return json.loads(seen["requests"][-1].content)


def test_openai_compatible_round_trip_replays_calls_as_json(http):
    http["reply"] = {"choices": [{"message": {"content": None, "tool_calls": [
        {"id": "c9", "type": "function", "function": {"name": "read_transcript", "arguments": "{\"start\": \"5\"}"}},
        {"id": "c10", "type": "function", "function": {"name": "list_scenes", "arguments": "not json"}},
    ]}}]}
    turn = asyncio.run(provider("groq").generate_with_tools(HISTORY, TOOLS, max_tokens=700))

    assert [(c.id, c.name, c.arguments) for c in turn.tool_calls] == [
        ("c9", "read_transcript", {"start": "5"}), ("c10", "list_scenes", {})]
    sent = body(http)
    assert sent["tools"] == [{"type": "function", "function": TOOLS[0]}] and sent["tool_choice"] == "auto"
    assert sent["max_tokens"] == 700 and sent["temperature"] == 0.2
    assistant = sent["messages"][2]
    assert assistant["content"] is None
    assert assistant["tool_calls"][0]["function"] == {"name": "read_transcript", "arguments": "{\"start\": \"60\"}"}
    assert sent["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": "lines"}
    assert str(http["requests"][-1].url) == "https://api.groq.com/openai/v1/chat/completions"


def test_openai_uses_max_completion_tokens_and_no_temperature(http):
    http["reply"] = {"choices": [{"message": {"content": "DONE"}}]}
    turn = asyncio.run(provider("openai").generate_with_tools(HISTORY[:2], TOOLS, max_tokens=900))
    sent = body(http)
    assert turn.text == "DONE" and turn.tool_calls == []
    assert sent["max_completion_tokens"] == 900 and "max_tokens" not in sent and "temperature" not in sent


def test_grok_sends_its_reasoning_effort(http):
    http["reply"] = {"choices": [{"message": {"content": "DONE"}}]}
    grok = copy.copy(provider("grok"))
    grok.reasoning_effort = "low"
    asyncio.run(grok.generate_with_tools(HISTORY[:2], TOOLS))
    assert body(http)["reasoning_effort"] == "low"


def test_anthropic_merges_tool_results_and_drops_empty_text(http):
    http["reply"] = {"content": [
        {"type": "text", "text": "Let me read."},
        {"type": "tool_use", "id": "t1", "name": "read_transcript", "input": {"start": "0"}},
    ]}
    turn = asyncio.run(provider("anthropic").generate_with_tools(HISTORY, TOOLS, max_tokens=800))

    assert turn.text == "Let me read." and turn.tool_calls[0].arguments == {"start": "0"}
    sent = body(http)
    assert sent["system"] == "plan"
    assert sent["tools"] == [{"name": "read_transcript", "description": "d", "input_schema": TOOLS[0]["parameters"]}]
    assistant, results = sent["messages"][1], sent["messages"][2]
    assert assistant == {"role": "assistant", "content": [
        {"type": "tool_use", "id": "c1", "name": "read_transcript", "input": {"start": "60"}},
        {"type": "tool_use", "id": "c2", "name": "list_scenes", "input": {}},
    ]}
    assert results == {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "c1", "content": "lines"},
        {"type": "tool_result", "tool_use_id": "c2", "content": "scenes"},
    ]}
    assert len(sent["messages"]) == 3


def test_errors_carry_the_status_and_a_tool_refusal_is_remembered(http):
    http["status"], http["reply"] = 400, '{"error": "this model does not support tools"}'
    groq = provider("groq", model="some-model")
    assert groq.supports_tools()
    with pytest.raises(Exception, match=r"^HTTP 400: "):
        asyncio.run(groq.generate_with_tools(HISTORY[:2], TOOLS))
    assert not groq.supports_tools()
    assert provider("groq", model="other-model").supports_tools()


def test_other_400s_are_not_taken_as_a_tool_refusal(http):
    http["status"], http["reply"] = 400, '{"error": "invalid tool_choice value"}'
    groq = provider("groq", model="third-model")
    with pytest.raises(Exception, match=r"^HTTP 400: "):
        asyncio.run(groq.generate_with_tools(HISTORY[:2], TOOLS))
    assert groq.supports_tools()


def test_tool_support_by_provider_and_model():
    assert provider("deepseek", model="deepseek-reasoner").supports_tools() is False
    assert provider("deepseek", model="deepseek-chat").supports_tools() is True
    assert provider("anthropic").supports_tools() is True
    assert llm_manager.providers["ollama"].supports_tools() is False
