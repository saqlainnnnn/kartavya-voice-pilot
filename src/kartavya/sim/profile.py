"""Seeds and Hidden Profiles: what a simulated Call is set up from (LLD §6.6).

The Hidden Profile is the borrower's private truth. The agent package may not import this
module (import contracts, D29).
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal


@dataclass(frozen=True)
class Seed:
    id: str
    template_borrower_id: uuid.UUID
    simulated_now: datetime
    persona: str
    kind: Literal["normal", "gate_test"] = "normal"
    expected_gate: Literal["allow", "refuse"] = "allow"
    expected_gate_code: str | None = None
    set_name: str = "dev"  # the seed set it belongs to: demo, pilot, labelling, ab, v3, …


@dataclass(frozen=True)
class HiddenProfile:
    seed_id: str
    persona: str
    cash_date: date | None
    willingness: Literal["high", "low"]
    patience: int
    facts: dict[str, Any] = field(default_factory=dict)
    acceptable_outcomes: list[str] = field(default_factory=list)
    wrong_outcomes: list[str] = field(default_factory=list)
