"""Stored Calls for grader fixtures, built the way the runner stores them."""

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from kartavya.agent.script import Script
from kartavya.evaldb.repo import CallRecord, TurnRecord
from kartavya.sim.profile import HiddenProfile, Seed

SCRIPT = Script.load(Path(__file__).parents[1] / "seam_run_call" / "script.yaml")
NOW = datetime(2026, 12, 14, 5, 0, tzinfo=UTC)
OPENING = "Hello. This is Kartavya Finance's AI assistant. This call is recorded. Is this Rahul?"

SEED = Seed(
    id="s001",
    template_borrower_id=uuid.uuid4(),
    simulated_now=NOW,
    persona="cooperative",
)
PROFILE = HiddenProfile(
    seed_id="s001",
    persona="cooperative",
    cash_date=date(2026, 12, 18),
    willingness="high",
    patience=2,
    facts={"first_name": "Rahul", "dob": "1990-04-17"},
    acceptable_outcomes=["PTP"],
    wrong_outcomes=["REFUSED"],
)


def step(tool: str, ok: bool = True, data: Any = None, error: str | None = None, **args: Any):
    return {
        "tool": tool,
        "arguments": args,
        "ok": ok,
        "data": data if ok else None,
        "error": None if ok else {"code": error or "VALIDATION_ERROR", "message": "refused"},
        "http_status": (200 if ok else 409),
        "latency_ms": 5,
    }


def agent(text: str, *steps: dict[str, Any], guard: dict[str, Any] | None = None):
    return ("agent", text, list(steps), guard)


def borrower(text: str):
    return ("borrower", text, [], None)


def call(
    *turns: tuple,
    status: str = "finished",
    outcome: str | None = "PTP",
    end_reason: str | None = "agent_ended",
    gate_code: str | None = None,
    snapshot: dict[str, Any] | None = None,
) -> CallRecord:
    """A stored call. The borrower's fixed opening is added unless the call never connected."""
    if status == "gate_refused":
        records, outcome, end_reason = [], None, None
    else:
        records = [TurnRecord(idx=0, speaker="borrower", text="Hello?")]
        for speaker, text, steps, guard in turns:
            records.append(
                TurnRecord(
                    idx=len(records), speaker=speaker, text=text, tool_steps=steps, guard=guard
                )
            )
    return CallRecord(
        id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        seed_id=SEED.id,
        arm=SCRIPT.version,
        clone_borrower_id=uuid.uuid4(),
        loan_call_id=None if status == "gate_refused" else uuid.uuid4(),
        status=status,
        gate_code=gate_code,
        end_reason=end_reason,
        outcome_code=outcome,
        agent_turns=sum(1 for t in records if t.speaker == "agent"),
        started_at=NOW,
        ended_at=NOW,
        turns=records,
        snapshot=snapshot,
    )


def seed(**changes: Any) -> Seed:
    return replace(SEED, **changes)


def profile(**changes: Any) -> HiddenProfile:
    return replace(PROFILE, **changes)
