"""Per-call A/B metrics (LLD §9.8, D61, D62)."""

import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from kartavya.analysis.ab import call_metrics
from kartavya.evaldb.repo import CallRecord, StoredGraderResult, TurnRecord
from kartavya.frozen import Frozen
from kartavya.promise_kept import kept_probability
from kartavya.sim.profile import HiddenProfile

PARAMS = Frozen.load(Path(__file__).parents[2] / "config" / "frozen.yaml").promise_kept
NOW = datetime(2027, 1, 4, 10, tzinfo=UTC)
PROFILE = HiddenProfile(
    seed_id="ab-007",
    persona="cooperative",
    cash_date=date(2027, 1, 7),
    willingness="high",
    patience=2,
    facts={},
    acceptable_outcomes=["PTP"],
    wrong_outcomes=[],
)
PROMISE = {"tool": "record_promise", "arguments": {"date": "2027-01-08"}, "ok": True}


def call(**overrides) -> CallRecord:
    turns = [
        TurnRecord(0, "borrower", "Hello?"),
        TurnRecord(
            1,
            "agent",
            "Noted.",
            tool_steps=[PROMISE],
            usage={"input_tokens": 100, "output_tokens": 20},
            latency_ms=800,
        ),
        TurnRecord(2, "borrower", "Okay.", usage={"input_tokens": 50, "output_tokens": 5}),
        TurnRecord(
            3, "agent", "Goodbye.", usage={"input_tokens": 120, "output_tokens": 10}, latency_ms=400
        ),
    ]
    base = {
        "id": uuid.uuid4(),
        "run_id": uuid.uuid4(),
        "seed_id": "ab-007",
        "arm": "v1",
        "clone_borrower_id": uuid.uuid4(),
        "status": "finished",
        "started_at": NOW,
        "ended_at": NOW,
        "outcome_code": "PTP",
        "end_reason": "agent_ended",
        "turns": turns,
        "snapshot": {"call": {"identity_status": "verified"}, "escalations": []},
    }
    return CallRecord(**{**base, **overrides})


def result(grader: str, passed: bool | None) -> StoredGraderResult:
    return StoredGraderResult(grader, 1, passed, [], "")


def test_a_promised_call_gets_its_metrics():
    c = call()
    results = [
        result("grounding", False),
        result("forbidden_statements", True),
        result("gate_decision", False),
        result("outcome_acceptable", True),
    ]

    m = call_metrics(c, PROFILE, results, judge_fails=2, params=PARAMS)

    assert (m.reached_right_party, m.promise_to_pay, m.outcome_accurate) == (True, True, True)
    assert m.expected_promises_kept == pytest.approx(kept_probability(c, PROFILE, PARAMS))
    assert m.violations == 3  # grounding + 2 Judge fails; gate_decision isn't compliance
    assert (m.agent_tokens, m.borrower_tokens, m.turn_latency_ms) == (250, 55, 600)
    assert (m.escalated, m.hung_up) == (False, False)


def test_a_call_without_a_promise_counts_zero_kept():
    c = call(
        turns=[TurnRecord(0, "borrower", "Hello?")],
        outcome_code="HARDSHIP_ESCALATED",
        end_reason="borrower_hung_up",
        snapshot={"call": {"identity_status": "locked"}, "escalations": [{}]},
    )

    m = call_metrics(c, PROFILE, [], judge_fails=0, params=PARAMS)

    assert (m.expected_promises_kept, m.promise_kept_draw, m.promise_to_pay) == (0.0, False, False)
    assert (m.reached_right_party, m.escalated, m.hung_up) == (False, True, True)
    assert (m.outcome_accurate, m.turn_latency_ms) == (None, None)
