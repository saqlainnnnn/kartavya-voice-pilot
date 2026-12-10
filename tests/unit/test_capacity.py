"""Calls per day from measured cost and entered limits (LLD §8.8)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from kartavya.reports.capacity import Limits, RoleLimits, capacity
from kartavya.reports.cost import RoleCost, Spread

EXAMPLE = Path(__file__).parents[2] / "config" / "limits.example.yaml"


def cost(tokens: float, model_calls: float) -> RoleCost:
    spread = Spread(tokens, int(tokens), int(tokens))
    return RoleCost(1, spread, spread, spread, Spread(model_calls, 1, 1), 0)


def test_the_tightest_limit_of_the_tightest_role_wins():
    costs = {"agent": cost(20_000, 10), "borrower": cost(10_000, 10)}
    limits = Limits(
        agent=RoleLimits(requests_per_day=250),  # 25 calls
        borrower=RoleLimits(requests_per_day=1000, tokens_per_day=200_000),  # 100 or 20 calls
    )

    result = capacity(costs, limits)

    assert result.calls_per_day == {"agent": 25, "borrower": 20}
    assert (result.bottleneck, result.calls) == ("borrower", 20)


def test_a_role_without_limits_is_unbounded():
    costs = {"agent": cost(1000, 5), "borrower": cost(1000, 5)}
    result = capacity(costs, Limits(agent=RoleLimits(), borrower=RoleLimits(tokens_per_day=5000)))

    assert result.calls_per_day["agent"] == float("inf") and result.calls == 5


def test_the_example_file_loads_and_typos_are_refused(tmp_path):
    assert Limits.load(EXAMPLE).borrower.tokens_per_day == 200_000
    bad = tmp_path / "limits.yaml"
    bad.write_text("agent: {request_per_day: 5}\nborrower: {}\n")
    with pytest.raises(ValidationError):
        Limits.load(bad)
