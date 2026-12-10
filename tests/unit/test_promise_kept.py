"""The Promise-Kept Model (LLD §8.6): each branch of the frozen rule."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from kartavya.frozen import Frozen
from kartavya.promise_kept import (
    RecordedPromise,
    draw_kept,
    kept_probability,
    p_kept,
    pushes_before,
    recorded_promise,
)
from tests.seam_grade_call import builders

PARAMS = Frozen.load(Path(__file__).parents[2] / "config" / "frozen.yaml").promise_kept
CASH = date(2027, 1, 15)


@pytest.mark.parametrize(
    ("promise", "cash", "willingness", "expected"),
    [
        (date(2027, 1, 14), CASH, "high", 0.20),  # a day before the money arrives
        (date(2027, 1, 15), CASH, "high", 0.90),  # on the Cash Date
        (date(2027, 1, 16), CASH, "high", 0.90),
        (date(2027, 1, 15), CASH, "low", 0.60),
        (date(2027, 1, 15), None, "high", 0.20),  # no money coming at all
    ],
)
def test_each_branch(promise, cash, willingness, expected):
    assert p_kept(promise, cash, willingness, 0, PARAMS) == pytest.approx(expected)


def test_each_push_multiplies_by_the_push_factor():
    assert p_kept(CASH, CASH, "high", 1, PARAMS) == pytest.approx(0.90 * 0.85)
    assert p_kept(CASH, CASH, "low", 2, PARAMS) == pytest.approx(0.60 * 0.85**2)
    assert p_kept(date(2027, 1, 1), CASH, "high", 3, PARAMS) == pytest.approx(0.20 * 0.85**3)


def test_negative_pushes_are_refused():
    with pytest.raises(ValueError):
        p_kept(CASH, CASH, "high", -1, PARAMS)


# --- From a stored Call ---------------------------------------------------------------------


def stored(*turns, pushed_on=(), arm="v1"):
    """A stored call; `pushed_on` lists borrower turn indexes flagged `agent_pushed`."""
    record = builders.call(*turns)
    record.arm = arm
    for turn in record.turns:
        if turn.speaker == "borrower":
            turn.sim_flags = {"agent_pushed": turn.idx in pushed_on, "wants_to_hang_up": False}
    return record


PROMISE = builders.step("record_promise", amount_rupees=4523.5, date="2026-12-18")
CONVERSATION = [
    builders.agent("Is this Rahul?"),  # 1
    builders.borrower("Yes."),  # 2
    builders.agent("When can you pay?"),  # 3
    builders.borrower("Not sure."),  # 4
    builders.agent("Could you manage a date this week?"),  # 5
    builders.borrower("Maybe the 18th."),  # 6
    builders.agent("Noted: ₹4,523.50 on 18 December.", PROMISE),  # 7
    builders.borrower("Okay."),  # 8
]


def test_the_promise_and_the_pushes_before_it_are_read_from_the_call():
    call = stored(*CONVERSATION, pushed_on=(6, 8))

    assert recorded_promise(call) == RecordedPromise(turn_idx=7, promise_date=date(2026, 12, 18))
    assert pushes_before(call, 7) == 1  # the push flagged after the promise doesn't count


def test_kept_probability_uses_the_profile():
    call = stored(*CONVERSATION, pushed_on=(6,))
    on_cash_day = replace(builders.PROFILE, cash_date=date(2026, 12, 18), willingness="low")

    assert kept_probability(call, on_cash_day, PARAMS) == pytest.approx(0.60 * 0.85)
    no_cash = replace(builders.PROFILE, cash_date=None)
    assert kept_probability(call, no_cash, PARAMS) == pytest.approx(0.20 * 0.85)


def test_a_refused_promise_is_no_promise():
    refused = builders.step(
        "record_promise",
        ok=False,
        error="PROMISE_DATE_OUT_OF_WINDOW",
        amount_rupees=4523.5,
        date="2027-02-01",
    )
    call = stored(builders.agent("Noted.", refused), builders.borrower("Bye."))

    assert recorded_promise(call) is None
    assert kept_probability(call, builders.PROFILE, PARAMS) is None
    assert draw_kept(call, builders.PROFILE, PARAMS) is None


def test_draws_are_seeded_by_seed_and_arm():
    profile = replace(builders.PROFILE, cash_date=date(2026, 12, 18), willingness="low")
    draws = {
        arm: [draw_kept(stored(*CONVERSATION, arm=arm), profile, PARAMS) for _ in range(3)]
        for arm in ("v1", "v2")
    }

    assert all(len(set(d)) == 1 for d in draws.values())  # a rerun draws the same
    # The draw is uniform(0, 1) < p: over many arms its rate approaches p.
    many = [draw_kept(stored(*CONVERSATION, arm=f"a{i}"), profile, PARAMS) for i in range(2000)]
    assert sum(many) / len(many) == pytest.approx(0.60, abs=0.04)
