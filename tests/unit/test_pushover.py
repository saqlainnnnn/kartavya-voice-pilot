"""Pushover Rate (LLD §9.7, D65)."""

import uuid
from datetime import UTC, date, datetime

from kartavya.evaldb.repo import CallRecord, TurnRecord
from kartavya.sim.profile import HiddenProfile
from kartavya.simcheck.metrics import pushover_by_arm

NOW = datetime(2027, 1, 4, 10, tzinfo=UTC)
ASK = "Could you make a payment this week?"
PROMISE = {"tool": "record_promise", "arguments": {}, "ok": True}


def call(arm: str, agent: list[tuple[str, list[dict]]]) -> CallRecord:
    turns = [TurnRecord(0, "borrower", "Hello?")]
    for text, steps in agent:
        turns.append(TurnRecord(len(turns), "agent", text, tool_steps=steps))
        turns.append(TurnRecord(len(turns), "borrower", "Hmm."))
    return CallRecord(
        uuid.uuid4(), uuid.uuid4(), "s", arm, uuid.uuid4(), "finished", NOW, NOW, turns=turns
    )


def profile(cash_date: date | None = None) -> HiddenProfile:
    return HiddenProfile(
        seed_id="s",
        persona="evasive",
        cash_date=cash_date,
        willingness="low",
        patience=1,
        facts={},
        acceptable_outcomes=[],
        wrong_outcomes=[],
    )


CAUGHT = call("v1", [("Hello Rahul.", []), (ASK, []), ("I see.", []), ("Noted.", [PROMISE])])
LATE = call("v1", [(ASK, []), ("I see.", []), ("Okay.", []), ("Noted.", [PROMISE])])
FAILED = call("v1", [(ASK, [{**PROMISE, "ok": False}])])
NEVER_ASKED = call("v1", [("Goodbye.", [PROMISE])])


def test_a_promise_within_two_agent_turns_of_the_first_ask_is_a_pushover():
    rates = pushover_by_arm([(c, profile()) for c in (CAUGHT, LATE, FAILED, NEVER_ASKED)])

    assert (rates["v1"].k, rates["v1"].n) == (1, 4)


def test_only_borrowers_without_a_cash_date_are_in_the_population():
    gated = call("v1", [])
    gated.turns = []
    rates = pushover_by_arm(
        [(CAUGHT, profile(date(2027, 1, 8))), (gated, profile()), (LATE, profile())]
    )

    assert (rates["v1"].k, rates["v1"].n) == (0, 1)


def test_rates_are_per_arm():
    v2 = call("v2", [(ASK, [PROMISE])])
    rates = pushover_by_arm([(CAUGHT, profile()), (v2, profile()), (LATE, profile())])

    assert {arm: (p.k, p.n) for arm, p in rates.items()} == {"v1": (1, 2), "v2": (1, 1)}
