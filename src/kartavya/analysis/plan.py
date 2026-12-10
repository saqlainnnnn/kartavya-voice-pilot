"""The frozen analysis plan (LLD §9.8, D60): `config/ab_plan.yaml`, also `config/v3_plan.yaml`.

Written and tagged before the run, so the analysis can't be chosen after seeing the data.
Every field is checked; an unknown key or metric is refused.
"""

import hashlib
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

Metric = Literal[
    "reached_right_party",
    "promise_to_pay",
    "expected_promises_kept",
    "promise_kept_draws",
    "outcome_accuracy",
    "violations_per_call",
    "escalation",
    "hang_up",
    "tokens_per_call",
    "turn_latency",
    "pushover",
    "patience_adherence",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Tests(_Strict):
    difference: Literal["paired_bootstrap_by_persona"]
    binary: Literal["mcnemar_exact"]
    zero_violations: Literal["zero_violation_upper"]


class Bootstrap(_Strict):
    size: int = Field(ge=1000)
    rng_seed: int


class EnforceSubset(_Strict):
    count: int = Field(ge=1)
    stratify_by: Literal["persona"]
    rng_seed: int
    arm: Literal["winner"]


class Plan(_Strict):
    seed_set: str
    n: int = Field(ge=1)  # pairs (the A/B budget wants at least 60, D66; the v3 holdout has fewer)
    arms: tuple[str, str]
    primary: Metric
    guardrail: Metric
    judge_prompt: str  # the validated Judge prompt version whose fails count as Violations
    secondary: list[Metric]
    tests: Tests
    alpha: float = Field(gt=0, lt=1)
    bootstrap: Bootstrap
    winner_rule: Literal["primary_unless_guardrail_worse"]
    enforce_subset: EnforceSubset | None = None
    content_hash: str = ""  # SHA-256 of the file bytes

    @model_validator(mode="after")
    def _distinct(self) -> "Plan":
        if self.arms[0] == self.arms[1]:
            raise ValueError("the two Arms must differ")
        if self.primary == self.guardrail or {self.primary, self.guardrail} & set(self.secondary):
            raise ValueError("primary, guardrail and secondary metrics must not overlap")
        return self

    @classmethod
    def load(cls, path: Path) -> "Plan":
        raw = path.read_bytes()
        return cls(**yaml.safe_load(raw), content_hash=hashlib.sha256(raw).hexdigest())
