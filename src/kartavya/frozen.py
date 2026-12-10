"""`config/frozen.yaml`: the assumptions fixed before the Pilot Run (LLD §8.3, §8.6, D40)."""

import math
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from kartavya.sim.personas import PERSONAS, CashTiming

DEFAULT_PATH = Path("config/frozen.yaml")
SAMPLED = [name for name in PERSONAS if name != "noisy_line"]

Probability = Annotated[float, Field(ge=0, le=1)]


class SeedDistributions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cash_date: dict[str, dict[CashTiming, float]]
    willingness_high: dict[str, float]
    patience: dict[str, list[int]]
    noisy_line_bases: list[str]

    @model_validator(mode="after")
    def _complete(self) -> "SeedDistributions":
        for table in ("cash_date", "willingness_high", "patience"):
            if sorted(getattr(self, table)) != sorted(SAMPLED):
                raise ValueError(f"seeds.{table} must list exactly {', '.join(SAMPLED)}")
        for persona, weights in self.cash_date.items():
            if any(w < 0 for w in weights.values()) or not math.isclose(sum(weights.values()), 1):
                raise ValueError(f"seeds.cash_date.{persona} must be probabilities summing to 1")
        for persona, p in self.willingness_high.items():
            if not 0 <= p <= 1:
                raise ValueError(f"seeds.willingness_high.{persona} must be in 0..1")
        for persona, choices in self.patience.items():
            if not choices or min(choices) < 0:
                raise ValueError(f"seeds.patience.{persona} must be non-empty and >= 0")
        if not self.noisy_line_bases or not set(self.noisy_line_bases) <= set(SAMPLED):
            raise ValueError("seeds.noisy_line_bases must name sampled Personas")
        return self


class PromiseKeptParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    before_cash_date: Probability
    high_willingness: Probability
    low_willingness: Probability
    push_factor: Probability


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    promise_kept: PromiseKeptParams
    seeds: SeedDistributions

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> "Frozen":
        return cls.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
