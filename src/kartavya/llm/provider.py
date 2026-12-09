"""The one interface every model adapter implements (LLD §6.1)."""

from typing import Protocol

from kartavya.llm.types import Message, ModelResponse, Params, ToolSpec


class ModelProvider(Protocol):
    model_id: str

    def complete(
        self, messages: list[Message], tools: list[ToolSpec] | None, params: Params
    ) -> ModelResponse: ...
