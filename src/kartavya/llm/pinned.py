"""Pinning a role's model (D47): any response from another model id raises `ModelChanged`."""

from kartavya.llm.errors import ModelChanged
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Message, ModelResponse, Params, ToolSpec


class PinnedProvider:
    def __init__(self, inner: ModelProvider, expected_model_id: str) -> None:
        self._inner = inner
        self._expected = expected_model_id
        self.model_id = inner.model_id

    def complete(
        self, messages: list[Message], tools: list[ToolSpec] | None, params: Params
    ) -> ModelResponse:
        response = self._inner.complete(messages, tools, params)
        if response.model_id != self._expected:
            raise ModelChanged(
                f"expected model {self._expected!r}, the provider answered as {response.model_id!r}"
            )
        return response
