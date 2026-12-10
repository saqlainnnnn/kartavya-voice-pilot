"""Rate-limit back-off (LLD §8.5, D45), with an injected sleep: no test waits."""

import random

import pytest

from kartavya.llm.errors import ProviderError, QuotaExhausted, RateLimited
from kartavya.runner.backoff import DELAYS_S, with_backoff


def flaky(*outcomes):
    """A call that raises or returns each outcome in turn."""
    queue = list(outcomes)

    def call():
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return call


def run(call):
    slept: list[float] = []
    result = with_backoff(call, sleep=slept.append, rng=random.Random(1))
    return result, slept


def test_retry_after_is_honoured():
    assert run(flaky(RateLimited("429", retry_after=7.5), "ok")) == ("ok", [7.5])


def test_without_a_hint_the_delays_double_with_jitter():
    _, slept = run(flaky(*[RateLimited("429")] * 6, "ok"))

    assert len(slept) == 6
    for waited, base in zip(slept, DELAYS_S, strict=True):
        assert base * 0.8 <= waited <= base * 1.2


def test_after_six_retries_it_is_a_provider_error():
    with pytest.raises(ProviderError, match="6 retries"):
        run(flaky(*[RateLimited("429")] * 7))


def test_quota_exhaustion_is_not_retried():
    with pytest.raises(QuotaExhausted):
        run(flaky(QuotaExhausted("daily"), "ok"))
