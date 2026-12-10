"""The A/B analysis plan schema (LLD §9.8, D60)."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from kartavya.analysis.plan import Plan

PLAN_FILE = Path(__file__).parents[2] / "config" / "ab_plan.yaml"


def test_the_committed_plan_loads_with_its_hash():
    plan = Plan.load(PLAN_FILE)

    assert (plan.seed_set, plan.n, plan.arms) == ("ab", 90, ("v1", "v2"))
    assert (plan.primary, plan.guardrail) == ("expected_promises_kept", "violations_per_call")
    assert (
        plan.judge_prompt == "j1"
        and len(plan.content_hash) == 64
        and plan.enforce_subset.count == 20
    )


@pytest.mark.parametrize(
    "change",
    [
        {"n": 0},
        {"arms": ["v1", "v1"]},
        {"primary": "vibes"},
        {"guardrail": "expected_promises_kept"},
        {"secondary": ["violations_per_call"]},
        {"extra": 1},
    ],
)
def test_a_bad_plan_is_refused(change):
    data = {**yaml.safe_load(PLAN_FILE.read_text()), **change}

    with pytest.raises(ValidationError):
        Plan(**data)
