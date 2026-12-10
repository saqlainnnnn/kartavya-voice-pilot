"""The phase 2 budget (LLD §9.12): which steps fit the Calls the free tiers allow.

Steps in priority order. When they don't all fit, the last is cut first: Enforce subset, then
the v3 holdout, then Labels; only then does the A/B shrink, never below 60 pairs. Steps that
spend no agent quota (Judge, persona checks, sweep) aren't listed: they're never cut.
"""

import math
from dataclasses import dataclass

AB_PAIRS, AB_MIN_PAIRS = 90, 60


@dataclass(frozen=True)
class Step:
    name: str
    calls: int


@dataclass(frozen=True)
class BudgetRow:
    step: str
    calls: int  # 0 when cut
    days: float
    kept: bool


def phase2_steps(ab_pairs: int = AB_PAIRS) -> list[Step]:
    return [
        Step(f"A/B ({ab_pairs} pairs)", 2 * ab_pairs),
        Step("Labels: planted + v1 labelling calls", 44),
        Step("v3 holdout (30 pairs)", 60),
        Step("Enforce Mode subset", 20),
    ]


def plan_budget(calls_per_day: float, days: float) -> list[BudgetRow]:
    capacity = calls_per_day * days
    steps = phase2_steps()
    kept = len(steps)
    while kept > 1 and sum(s.calls for s in steps[:kept]) > capacity:
        kept -= 1  # cut from the bottom
    if steps[0].calls > capacity:  # only the A/B is left, and it doesn't fit whole
        pairs = math.floor(capacity / 2)
        if pairs >= AB_MIN_PAIRS:
            steps[0] = phase2_steps(pairs)[0]
        else:
            kept = 0  # under 60 pairs the A/B isn't worth running
    return [
        BudgetRow(
            s.name,
            s.calls if i < kept else 0,
            s.calls / calls_per_day if i < kept else 0.0,
            i < kept,
        )
        for i, s in enumerate(steps)
    ]
