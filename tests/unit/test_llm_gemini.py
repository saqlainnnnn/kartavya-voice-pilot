"""The Gemini adapter against recorded response bodies (LLD §8.1); never the network."""

import json

import httpx
import pytest

from kartavya.llm import gemini
from kartavya.llm.errors import ProviderError, QuotaExhausted, RateLimited
from kartavya.llm.types import Message, Params, ToolCall, ToolSpec
from tests.unit.llm_replay import Replay, failing_client

MODEL = "gemini-2.5-flash"
PARAMS = Params(max_tokens=512)
TOOLS = [
    ToolSpec(
        name="get_dues",
        description="Current dues.",
        parameters={"type": "object", "properties": {}, "additionalProperties": False},
    )
]


def provider(replay: Replay) -> gemini.GeminiProvider:
    return gemini.GeminiProvider(replay.client(gemini.BASE_URL), api_key="k", model_id=MODEL)


def conversation() -> list[Message]:
    """A step with two tool calls (one with a thought signature), a correction, a retry."""
    return [
        Message(role="system", content="You are the agent."),
        Message(role="user", content="Hello?"),
        Message(
            role="assistant",
            content=None,
            tool_calls=[
                ToolCall(
                    id="gemini-local-0",
                    name="verify_identity",
                    arguments={"dob": "1990-04-12"},
                    signature="c2ln",
                ),
                ToolCall(id="fc-9", name="get_dues", arguments={}),
            ],
        ),
        Message(role="tool", tool_call_id="gemini-local-0", content='{"ok": true, "data": {}}'),
        Message(role="tool", tool_call_id="fc-9", content='{"ok": true, "data": {"dues": 1}}'),
        Message(role="assistant", content="You owe ₹590."),
        Message(role="system", content="Ungrounded: 590."),
    ]


def test_a_function_call_reply_maps_to_neutral_tool_calls():
    replay = Replay("gemini", "function_call.json")

    response = provider(replay).complete([Message(role="user", content="Hi")], TOOLS, PARAMS)

    assert response.text is None  # the thought part is not the reply
    assert [(c.id, c.name, c.arguments, c.signature) for c in response.tool_calls] == [
        ("gemini-local-0", "verify_identity", {"dob": "1990-04-12"}, "c2lnLW9uZQ=="),
        ("gemini-local-1", "get_dues", {}, None),
    ]
    assert (response.usage.input_tokens, response.usage.output_tokens) == (812, 161)
    assert (response.model_id, response.finish_reason) == ("gemini-2.5-flash", "STOP")


def test_a_text_reply_joins_its_parts_and_reports_the_served_model():
    replay = Replay("gemini", "text.json")

    response = provider(replay).complete([Message(role="user", content="Hi")], None, PARAMS)

    assert response.text == "Your dues are ₹4,523.50, due on 15 March."
    assert response.tool_calls == []
    assert response.usage.cached_tokens == 512
    assert response.model_id == "gemini-2.5-flash-001"


def test_the_request_maps_roles_tools_and_settings():
    replay = Replay("gemini", "text.json")
    params = Params(max_tokens=300, temperature=0.0, json_mode=True, reasoning_effort="low")

    provider(replay).complete(conversation(), TOOLS, params)

    sent = replay.sent[0]
    assert sent.url.path == f"/v1beta/models/{MODEL}:generateContent"
    assert sent.headers["x-goog-api-key"] == "k"
    body = replay.body
    assert body["systemInstruction"] == {"parts": [{"text": "You are the agent."}]}
    assert body["generationConfig"] == {
        "temperature": 0.0,
        "maxOutputTokens": 300,
        "responseMimeType": "application/json",
        "thinkingConfig": {"thinkingLevel": "low"},
    }
    declaration = body["tools"][0]["functionDeclarations"][0]
    assert declaration["parametersJsonSchema"] == TOOLS[0].parameters
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user", "model", "user"]


def test_signatures_go_back_and_local_ids_never_do():
    replay = Replay("gemini", "text.json")

    provider(replay).complete(conversation(), TOOLS, PARAMS)

    model_turn = replay.body["contents"][1]["parts"]
    assert model_turn[0] == {
        "functionCall": {"name": "verify_identity", "args": {"dob": "1990-04-12"}},
        "thoughtSignature": "c2ln",
    }
    assert model_turn[1] == {"functionCall": {"name": "get_dues", "args": {}, "id": "fc-9"}}


def test_one_steps_function_responses_travel_in_one_turn():
    replay = Replay("gemini", "text.json")

    provider(replay).complete(conversation(), TOOLS, PARAMS)

    responses = replay.body["contents"][2]["parts"]
    assert responses == [
        {"functionResponse": {"name": "verify_identity", "response": {"ok": True, "data": {}}}},
        {
            "functionResponse": {
                "name": "get_dues",
                "response": {"ok": True, "data": {"dues": 1}},
                "id": "fc-9",
            }
        },
    ]


def test_a_later_system_message_becomes_a_user_note():
    replay = Replay("gemini", "text.json")

    provider(replay).complete(conversation(), TOOLS, PARAMS)

    assert replay.body["contents"][-1] == {
        "role": "user",
        "parts": [{"text": "(System note) Ungrounded: 590."}],
    }


def test_a_tool_result_without_its_call_is_refused_before_sending():
    replay = Replay("gemini", "text.json")
    messages = [Message(role="tool", tool_call_id="nope", content="{}")]

    with pytest.raises(ProviderError, match="unknown call id"):
        provider(replay).complete(messages, None, PARAMS)
    assert replay.sent == []


def test_a_per_minute_429_is_rate_limited_with_the_retry_delay():
    replay = Replay("gemini", "429_per_minute.json", status=429)

    with pytest.raises(RateLimited) as caught:
        provider(replay).complete([Message(role="user", content="Hi")], None, PARAMS)
    assert caught.value.retry_after == 34.0


def test_a_retry_after_header_wins_over_the_body():
    replay = Replay("gemini", "429_per_minute.json", status=429, headers={"retry-after": "7"})

    with pytest.raises(RateLimited) as caught:
        provider(replay).complete([Message(role="user", content="Hi")], None, PARAMS)
    assert caught.value.retry_after == 7.0


def test_a_per_day_429_is_quota_exhausted():
    replay = Replay("gemini", "429_per_day.json", status=429)

    with pytest.raises(QuotaExhausted):
        provider(replay).complete([Message(role="user", content="Hi")], None, PARAMS)


def test_other_failures_are_provider_errors():
    bad_request = Replay("gemini", "400.json", status=400)
    with pytest.raises(ProviderError) as caught:
        provider(bad_request).complete([Message(role="user", content="Hi")], None, PARAMS)
    assert (caught.value.status, caught.value.code) == (400, "INVALID_ARGUMENT")

    blocked = Replay("gemini", "blocked.json")
    with pytest.raises(ProviderError, match="SAFETY"):
        provider(blocked).complete([Message(role="user", content="Hi")], None, PARAMS)

    down = gemini.GeminiProvider(
        failing_client(gemini.BASE_URL, httpx.ConnectTimeout("timed out")),
        api_key="k",
        model_id=MODEL,
    )
    with pytest.raises(ProviderError, match="ConnectTimeout"):
        down.complete([Message(role="user", content="Hi")], None, PARAMS)


def test_a_non_object_tool_result_is_wrapped():
    replay = Replay("gemini", "text.json")
    messages = [
        Message(role="assistant", tool_calls=[ToolCall(id="x", name="get_dues", arguments={})]),
        Message(role="tool", tool_call_id="x", content="not json"),
    ]

    provider(replay).complete(messages, None, PARAMS)

    part = replay.body["contents"][1]["parts"][0]
    assert part["functionResponse"]["response"] == {"result": "not json"}
    assert json.dumps(replay.body)  # the whole request is plain JSON
