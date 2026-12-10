"""The Groq adapter against recorded response bodies (LLD §8.1); never the network."""

import httpx
import pytest

from kartavya.llm import groq
from kartavya.llm.errors import ProviderError, QuotaExhausted, RateLimited
from kartavya.llm.types import Message, Params, ToolCall, ToolSpec
from tests.unit.llm_replay import Replay, failing_client

MODEL = "openai/gpt-oss-120b"
PARAMS = Params(max_tokens=200)
HI = [Message(role="user", content="Hi")]


def provider(replay: Replay, model_id: str = MODEL) -> groq.GroqProvider:
    return groq.GroqProvider(replay.client(groq.BASE_URL), api_key="k", model_id=model_id)


def test_tool_calls_map_to_neutral_calls_and_bad_arguments_survive():
    replay = Replay("groq", "tool_call.json")

    response = provider(replay).complete(HI, None, PARAMS)

    assert response.text is None
    first, second = response.tool_calls
    assert (first.id, first.name, first.arguments) == ("call_a1", "get_dues", {})
    # Truncated JSON: kept raw, so the tool schema rejects it as a validation error (D46).
    assert second.arguments == {"_unparsed": '{"amount_rupees": 4523.5, '}
    assert (response.usage.input_tokens, response.usage.output_tokens) == (700, 60)
    assert response.usage.cached_tokens == 256
    assert (response.model_id, response.finish_reason) == (MODEL, "tool_calls")


def test_a_json_mode_reply_is_the_text():
    replay = Replay("groq", "json_mode.json")

    response = provider(replay, "llama-3.3-70b-versatile").complete(HI, None, PARAMS)

    assert response.text is not None and response.text.startswith('{"reply": "Yes, this is Priya."')
    assert response.model_id == "llama-3.3-70b-versatile"


def test_the_request_is_openai_shaped():
    replay = Replay("groq", "json_mode.json")
    tools = [ToolSpec(name="get_dues", description="Dues.", parameters={"type": "object"})]
    messages = [
        Message(role="system", content="Be Priya."),
        Message(role="user", content="Hello?"),
        Message(
            role="assistant",
            content=None,
            tool_calls=[ToolCall(id="c1", name="get_dues", arguments={"a": 1})],
        ),
        Message(role="tool", tool_call_id="c1", content='{"ok": true}'),
    ]
    params = Params(max_tokens=200, temperature=0.7, json_mode=True, reasoning_effort="low")

    provider(replay).complete(messages, tools, params)

    sent = replay.sent[0]
    assert sent.url.path == "/openai/v1/chat/completions"
    assert sent.headers["authorization"] == "Bearer k"
    body = replay.body
    assert body["model"] == MODEL
    assert (body["temperature"], body["max_completion_tokens"]) == (0.7, 200)
    assert body["response_format"] == {"type": "json_object"}
    assert body["reasoning_effort"] == "low"
    assert body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "get_dues",
                "description": "Dues.",
                "parameters": {"type": "object"},
            },
        }
    ]
    assert body["messages"][2]["tool_calls"] == [
        {"id": "c1", "type": "function", "function": {"name": "get_dues", "arguments": '{"a": 1}'}}
    ]
    assert body["messages"][3] == {"role": "tool", "tool_call_id": "c1", "content": '{"ok": true}'}


def test_optional_settings_are_left_out():
    replay = Replay("groq", "json_mode.json")

    provider(replay).complete(HI, None, PARAMS)

    assert {"tools", "response_format", "reasoning_effort"}.isdisjoint(replay.body)


def test_a_per_minute_429_is_rate_limited_with_retry_after():
    replay = Replay("groq", "429_per_minute.json", status=429, headers={"retry-after": "3"})

    with pytest.raises(RateLimited) as caught:
        provider(replay).complete(HI, None, PARAMS)
    assert caught.value.retry_after == 3.0


def test_a_429_without_retry_after_still_rate_limits():
    replay = Replay("groq", "429_per_minute.json", status=429)

    with pytest.raises(RateLimited) as caught:
        provider(replay).complete(HI, None, PARAMS)
    assert caught.value.retry_after is None


def test_a_per_day_429_is_quota_exhausted():
    replay = Replay("groq", "429_per_day.json", status=429, headers={"retry-after": "86"})

    with pytest.raises(QuotaExhausted):
        provider(replay).complete(HI, None, PARAMS)


def test_json_mode_failure_keeps_its_code_for_the_repair_retry():
    replay = Replay("groq", "400_json_validate.json", status=400)

    with pytest.raises(ProviderError) as caught:
        provider(replay).complete(HI, None, PARAMS)
    assert (caught.value.status, caught.value.code) == (400, "json_validate_failed")


def test_network_failures_are_provider_errors():
    down = groq.GroqProvider(
        failing_client(groq.BASE_URL, httpx.ConnectError("refused")), api_key="k", model_id=MODEL
    )

    with pytest.raises(ProviderError, match="ConnectError"):
        down.complete(HI, None, PARAMS)
