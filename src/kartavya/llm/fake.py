"""A provider that plays canned replies, for tests and `--fake` runs (LLD §6.1)."""

from collections.abc import Callable, Sequence

from kartavya.llm.types import Message, ModelResponse, Params, ToolSpec


class FakeExhausted(RuntimeError):
    """The fake was asked for more replies than it was given: fail, never hang."""


class ScriptedFakeProvider:
    def __init__(
        self,
        responses: Sequence[ModelResponse] | Callable[[list[Message]], ModelResponse],
        model_id: str = "fake",
    ) -> None:
        self.model_id = model_id
        self._responses = responses if callable(responses) else list(responses)
        self.requests: list[list[Message]] = []  # what the model was shown, per call

    def complete(
        self, messages: list[Message], tools: list[ToolSpec] | None, params: Params
    ) -> ModelResponse:
        self.requests.append([m.model_copy(deep=True) for m in messages])
        if callable(self._responses):
            return self._responses(messages)
        index = len(self.requests) - 1
        if index >= len(self._responses):
            raise FakeExhausted(
                f"{self.model_id}: asked for reply {index + 1}, scripted {len(self._responses)}"
            )
        return self._responses[index]
