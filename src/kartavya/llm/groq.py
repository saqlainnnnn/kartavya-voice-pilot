"""The Borrower's and Judge's models: Groq's OpenAI-compatible chat API (LLD §8.1).

Plain HTTP through an injected `httpx.Client`, like the Gemini adapter.

- Tool call arguments arrive as a JSON string. One that doesn't parse to an object becomes
  `{"_unparsed": <raw>}`: the strict tool schemas reject it, so it goes back to the model as a
  validation error (D46) instead of crashing the Call.
- A 429 that names a per-day limit (RPD or TPD) is `QuotaExhausted`; any other 429 is
  `RateLimited`, with the `retry-after` header as the hint.
- JSON mode output that fails Groq's own check comes back as a 400 with the code
  `json_validate_failed`, kept on the `ProviderError` so the simulator can ask for a repair.
"""

import json
import re
from typing import Any

import httpx

from kartavya.llm._http import error_message, post_json
from kartavya.llm.errors import (
    ModelError,
    ProviderError,
    QuotaExhausted,
    RateLimited,
    parse_retry_after,
)
from kartavya.llm.types import Message, ModelResponse, Params, ToolCall, ToolSpec, Usage

BASE_URL = "https://api.groq.com/openai/v1"
DAILY_LIMIT = re.compile(r"per day|\((RPD|TPD)\)", re.IGNORECASE)


class GroqProvider:
    def __init__(self, http: httpx.Client, *, api_key: str, model_id: str) -> None:
        self._http = http
        self._api_key = api_key
        self.model_id = model_id

    def complete(
        self, messages: list[Message], tools: list[ToolSpec] | None, params: Params
    ) -> ModelResponse:
        payload = post_json(
            self._http,
            "/chat/completions",
            to_request(self.model_id, messages, tools, params),
            {"Authorization": f"Bearer {self._api_key}"},
            vendor="groq",
            on_error=to_error,
        )
        return from_response(payload, self.model_id)


def to_request(
    model_id: str, messages: list[Message], tools: list[ToolSpec] | None, params: Params
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model_id,
        "messages": [_message(m) for m in messages],
        "temperature": params.temperature,
        "max_completion_tokens": params.max_tokens,
    }
    if tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in tools
        ]
    if params.json_mode:
        body["response_format"] = {"type": "json_object"}
    if params.reasoning_effort is not None:
        body["reasoning_effort"] = params.reasoning_effort
    return body


def _message(message: Message) -> dict[str, Any]:
    if message.role == "tool":
        return {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.content}
    out: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        out["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in message.tool_calls
        ]
    return out


def from_response(payload: dict[str, Any], requested_model: str) -> ModelResponse:
    choices = payload.get("choices") or []
    if not choices:
        raise ProviderError("groq: no choices in the response")
    choice = choices[0]
    message = choice.get("message") or {}
    calls = [
        ToolCall(
            id=raw["id"],
            name=raw["function"]["name"],
            arguments=_arguments(raw["function"].get("arguments")),
        )
        for raw in message.get("tool_calls") or []
    ]
    usage = payload.get("usage") or {}
    text = (message.get("content") or "").strip()
    return ModelResponse(
        text=text or None,
        tool_calls=calls,
        usage=Usage(
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
        ),
        model_id=payload.get("model") or requested_model,
        finish_reason=choice.get("finish_reason") or "",
    )


def _arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {"_unparsed": raw}
    return value if isinstance(value, dict) else {"_unparsed": raw}


def to_error(response: httpx.Response, payload: dict[str, Any]) -> ModelError:
    text = error_message(payload, response)
    message = f"groq {response.status_code}: {text}"
    if response.status_code == 429:
        if DAILY_LIMIT.search(text):
            return QuotaExhausted(message)
        return RateLimited(message, parse_retry_after(response.headers.get("retry-after")))
    error = payload.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    return ProviderError(message, status=response.status_code, code=code)
