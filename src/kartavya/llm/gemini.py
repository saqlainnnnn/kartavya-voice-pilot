"""The agent's model: Gemini through the Google AI Studio REST API (LLD §8.1).

Plain HTTP rather than the SDK, through an injected `httpx.Client` like the tool clients
(D8): no vendor types, and tests replay recorded bodies through `httpx.MockTransport`.

Mapping from the neutral types:
- Leading `system` messages become `systemInstruction`. A later `system` message (Enforce
  Mode's correction) becomes a user-role note, as Gemini has no mid-conversation system role.
- `assistant` → role `model`: its text, then one `functionCall` part per tool call. A call's
  `signature` is echoed back as `thoughtSignature`, which Gemini 3 requires.
- `tool` → a `functionResponse` part, named by looking the call id up in earlier messages.
- Consecutive contents with the same role are merged, so all of a step's function
  responses travel in one turn.
Gemini may not give function calls ids. Ours are then `gemini-local-<n>`, deterministic so
the response cache keeps working, and they are never sent back to Gemini.
"""

import json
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

BASE_URL = "https://generativelanguage.googleapis.com"
LOCAL_ID_PREFIX = "gemini-local-"
SYSTEM_NOTE_PREFIX = "(System note) "


class GeminiProvider:
    def __init__(self, http: httpx.Client, *, api_key: str, model_id: str) -> None:
        self._http = http
        self._api_key = api_key
        self.model_id = model_id

    def complete(
        self, messages: list[Message], tools: list[ToolSpec] | None, params: Params
    ) -> ModelResponse:
        payload = post_json(
            self._http,
            f"/v1beta/models/{self.model_id}:generateContent",
            to_request(messages, tools, params),
            {"x-goog-api-key": self._api_key},
            vendor="gemini",
            on_error=to_error,
        )
        return from_response(payload, self.model_id)


def to_request(
    messages: list[Message], tools: list[ToolSpec] | None, params: Params
) -> dict[str, Any]:
    leading_system: list[str] = []
    rest = list(messages)
    while rest and rest[0].role == "system":
        leading_system.append(rest.pop(0).content or "")

    names = {call.id: call.name for m in messages for call in m.tool_calls}
    contents: list[dict[str, Any]] = []
    for message in rest:
        role, parts = _content(message, names)
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"].extend(parts)
        else:
            contents.append({"role": role, "parts": parts})

    config: dict[str, Any] = {
        "temperature": params.temperature,
        "maxOutputTokens": params.max_tokens,
    }
    if params.json_mode:
        config["responseMimeType"] = "application/json"
    if params.reasoning_effort is not None:
        config["thinkingConfig"] = {"thinkingLevel": params.reasoning_effort}

    body: dict[str, Any] = {"contents": contents, "generationConfig": config}
    if leading_system:
        body["systemInstruction"] = {"parts": [{"text": "\n\n".join(leading_system)}]}
    if tools:
        body["tools"] = [
            {
                "functionDeclarations": [
                    {
                        "name": t.name,
                        "description": t.description,
                        "parametersJsonSchema": t.parameters,
                    }
                    for t in tools
                ]
            }
        ]
    return body


def _content(message: Message, names: dict[str, str]) -> tuple[str, list[dict[str, Any]]]:
    if message.role == "user":
        return "user", [{"text": message.content or ""}]
    if message.role == "system":
        return "user", [{"text": SYSTEM_NOTE_PREFIX + (message.content or "")}]
    if message.role == "assistant":
        parts: list[dict[str, Any]] = []
        if message.content:
            parts.append({"text": message.content})
        for call in message.tool_calls:
            function_call: dict[str, Any] = {"name": call.name, "args": call.arguments}
            if not call.id.startswith(LOCAL_ID_PREFIX):
                function_call["id"] = call.id
            part: dict[str, Any] = {"functionCall": function_call}
            if call.signature is not None:
                part["thoughtSignature"] = call.signature
            parts.append(part)
        return "model", parts or [{"text": ""}]
    # tool
    call_id = message.tool_call_id or ""
    if call_id not in names:
        raise ProviderError(f"gemini: tool result for unknown call id {call_id!r}")
    function_response: dict[str, Any] = {
        "name": names[call_id],
        "response": _as_object(message.content),
    }
    if not call_id.startswith(LOCAL_ID_PREFIX):
        function_response["id"] = call_id
    return "user", [{"functionResponse": function_response}]


def _as_object(content: str | None) -> dict[str, Any]:
    """Gemini wants a JSON object as the function response; tool envelopes already are."""
    try:
        value = json.loads(content or "")
    except ValueError:
        return {"result": content}
    return value if isinstance(value, dict) else {"result": value}


def from_response(payload: dict[str, Any], requested_model: str) -> ModelResponse:
    candidates = payload.get("candidates") or []
    if not candidates:
        reason = (payload.get("promptFeedback") or {}).get("blockReason", "no candidates")
        raise ProviderError(f"gemini: no reply ({reason})", code=str(reason))
    candidate = candidates[0]
    texts: list[str] = []
    calls: list[ToolCall] = []
    for part in (candidate.get("content") or {}).get("parts") or []:
        if part.get("thought"):
            continue  # thinking summaries are not the reply
        if "functionCall" in part:
            fc = part["functionCall"]
            calls.append(
                ToolCall(
                    id=fc.get("id") or f"{LOCAL_ID_PREFIX}{len(calls)}",
                    name=fc["name"],
                    arguments=fc.get("args") or {},
                    signature=part.get("thoughtSignature"),
                )
            )
        elif "text" in part:
            texts.append(part["text"])

    meta = payload.get("usageMetadata") or {}
    usage = Usage(
        input_tokens=meta.get("promptTokenCount", 0),
        # Thinking tokens are billed and count against the quota like any output.
        output_tokens=meta.get("candidatesTokenCount", 0) + meta.get("thoughtsTokenCount", 0),
        cached_tokens=meta.get("cachedContentTokenCount", 0),
    )
    text = "".join(texts).strip()
    return ModelResponse(
        text=text or None,
        tool_calls=calls,
        usage=usage,
        model_id=payload.get("modelVersion") or requested_model,
        finish_reason=candidate.get("finishReason", ""),
    )


def to_error(response: httpx.Response, payload: dict[str, Any]) -> ModelError:
    message = f"gemini {response.status_code}: {error_message(payload, response)}"
    error = payload.get("error")
    if not isinstance(error, dict):
        error = {}
    if response.status_code != 429:
        return ProviderError(message, status=response.status_code, code=error.get("status"))

    details = error.get("details") or []
    retry_after = parse_retry_after(response.headers.get("retry-after"))
    daily = False
    for detail in details:
        kind = str(detail.get("@type", ""))
        if kind.endswith("QuotaFailure"):
            ids = [str(v.get("quotaId", "")) for v in detail.get("violations") or []]
            daily = daily or any("PerDay" in quota_id for quota_id in ids)
        elif kind.endswith("RetryInfo") and retry_after is None:
            retry_after = _seconds(detail.get("retryDelay"))
    if daily:
        return QuotaExhausted(message)
    return RateLimited(message, retry_after)


def _seconds(delay: Any) -> float | None:
    """`"34s"` or `"1.5s"` → seconds."""
    if isinstance(delay, str) and delay.endswith("s"):
        return parse_retry_after(delay[:-1])
    return None
