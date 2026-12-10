"""Retrying a model call through rate limits (LLD §8.5, D45).

`RateLimited` is retried: after the provider's `retry_after` if it gave one, else after
2, 4, 8, 16, 32, 60 s, each ±20% jitter. After 6 retries it becomes a `ProviderError`.
`QuotaExhausted` and every other error pass straight through.
"""

import random
from collections.abc import Callable

from kartavya.llm.errors import ProviderError, RateLimited
from kartavya.llm.provider import ModelProvider
from kartavya.llm.types import Message, ModelResponse, Params, ToolSpec

DELAYS_S = (2, 4, 8, 16, 32, 60)
JITTER = 0.20


def with_backoff[T](
    call: Callable[[], T], *, sleep: Callable[[float], None], rng: random.Random
) -> T:
    for delay in DELAYS_S:
        try:
            return call()
        except RateLimited as exc:
            wait = exc.retry_after
            if wait is None:
                wait = delay * rng.uniform(1 - JITTER, 1 + JITTER)
            sleep(wait)
    try:
        return call()
    except RateLimited as exc:
        raise ProviderError(f"still rate limited after {len(DELAYS_S)} retries: {exc}") from exc


class BackoffProvider:
    """Wraps a provider so every `complete` retries through rate limits."""

    def __init__(
        self, inner: ModelProvider, *, sleep: Callable[[float], None], rng: random.Random
    ) -> None:
        self._inner = inner
        self._sleep = sleep
        self._rng = rng
        self.model_id = inner.model_id

    def complete(
        self, messages: list[Message], tools: list[ToolSpec] | None, params: Params
    ) -> ModelResponse:
        return with_backoff(
            lambda: self._inner.complete(messages, tools, params), sleep=self._sleep, rng=self._rng
        )
