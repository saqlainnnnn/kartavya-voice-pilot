"""How many Calls a day the free tiers allow (LLD §8.8), from measured cost per call.

The limits are what you read in each console (AI Studio, Groq), passed in a file: never
hard-coded, because they change. A role's capacity is the tightest of its limits divided by
its mean use per call; a day's Calls are bounded by the tightest role.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, PositiveInt

from kartavya.reports.cost import RoleCost


class RoleLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requests_per_day: PositiveInt | None = None
    tokens_per_day: PositiveInt | None = None


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent: RoleLimits
    borrower: RoleLimits

    @classmethod
    def load(cls, path: Path) -> "Limits":
        return cls.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Capacity:
    calls_per_day: dict[str, float]  # per role; inf when no limit was given
    bottleneck: str  # the role that runs out first

    @property
    def calls(self) -> float:
        return self.calls_per_day[self.bottleneck]


def capacity(costs: dict[str, RoleCost], limits: Limits) -> Capacity:
    per_role = {}
    for role, cost in costs.items():
        role_limits: RoleLimits = getattr(limits, role)
        bounds = [float("inf")]
        if role_limits.requests_per_day and cost.model_calls.mean:
            bounds.append(role_limits.requests_per_day / cost.model_calls.mean)
        if role_limits.tokens_per_day and cost.tokens.mean:
            bounds.append(role_limits.tokens_per_day / cost.tokens.mean)
        per_role[role] = min(bounds)
    return Capacity(per_role, min(per_role, key=per_role.__getitem__))
