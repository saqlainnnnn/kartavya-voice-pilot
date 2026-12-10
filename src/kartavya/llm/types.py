"""Neutral model types (LLD §6.1, D10). No vendor SDK type crosses this boundary."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any]
    # Opaque provider state that must travel back with the call (Gemini's thought signature,
    # required on function calls by Gemini 3). Never read outside the adapter that set it.
    signature: str | None = None


class Message(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str | None = None


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0  # the provider's own prompt caching
    cache_hits: int = 0  # model calls answered by our response cache, at no quota cost

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cached_tokens=self.cached_tokens + other.cached_tokens,
            cache_hits=self.cache_hits + other.cache_hits,
        )


class ModelResponse(BaseModel):
    text: str | None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: Usage
    model_id: str  # as reported by the provider
    finish_reason: str


class Params(BaseModel):
    temperature: float = 0.0
    max_tokens: int
    json_mode: bool = False
    reasoning_effort: str | None = None
