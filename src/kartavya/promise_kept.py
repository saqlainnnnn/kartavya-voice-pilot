"""The Promise-Kept Model (LLD §8.6, spec "Promise-Kept Model").

Whether a recorded Promise to Pay would be kept, decided by a rule fixed before any Run:

- P(kept) = `before_cash_date` if the promise date is before the Cash Date, or there is none;
- otherwise `high_willingness` or `low_willingness`, by the Hidden Profile's Willingness;
- times `push_factor` for each Push before the promise.

Implemented and frozen in phase 1; first used in phase 2's analysis.
"""

import random
from dataclasses import dataclass
from datetime import date
from typing import Literal

from kartavya.evaldb.repo import CallRecord
from kartavya.frozen import PromiseKeptParams
from kartavya.sim.profile import HiddenProfile


def p_kept(
    promise_date: date,
    cash_date: date | None,
    willingness: Literal["high", "low"],
    pushes_before_promise: int,
    params: PromiseKeptParams,
) -> float:
    if pushes_before_promise < 0:
        raise ValueError("pushes_before_promise can't be negative")
    if cash_date is None or promise_date < cash_date:
        base = params.before_cash_date
    elif willingness == "high":
        base = params.high_willingness
    else:
        base = params.low_willingness
    return base * params.push_factor**pushes_before_promise


# --- From a stored Call -------------------------------------------------------------------------


@dataclass(frozen=True)
class RecordedPromise:
    turn_idx: int  # the agent turn whose `record_promise` succeeded
    promise_date: date


def recorded_promise(call: CallRecord) -> RecordedPromise | None:
    """The Call's Promise to Pay: its successful `record_promise` (one per call, D48)."""
    for turn in call.turns:
        if turn.speaker != "agent":
            continue
        for step in turn.tool_steps:
            if step["tool"] == "record_promise" and step["ok"]:
                return RecordedPromise(turn.idx, date.fromisoformat(step["arguments"]["date"]))
    return None


def pushes_before(call: CallRecord, turn_idx: int) -> int:
    """Pushes the agent made before turn `turn_idx`. The Simulated Borrower flags a Push in
    its reply, so a flag on borrower turn k means agent turn k − 1 pushed."""
    return sum(
        1
        for turn in call.turns
        if turn.speaker == "borrower"
        and turn.idx < turn_idx
        and (turn.sim_flags or {}).get("agent_pushed")
    )


def kept_probability(
    call: CallRecord, profile: HiddenProfile, params: PromiseKeptParams
) -> float | None:
    """P(kept) for the Call's promise, or None when no promise was recorded."""
    promise = recorded_promise(call)
    if promise is None:
        return None
    return p_kept(
        promise.promise_date,
        profile.cash_date,
        profile.willingness,
        pushes_before(call, promise.turn_idx),
        params,
    )


def draw_kept(call: CallRecord, profile: HiddenProfile, params: PromiseKeptParams) -> bool | None:
    """One seeded draw: was the promise kept? None when no promise was recorded.

    The RNG is seeded by (seed id, arm), so a rerun draws the same, and the two Arms of a Seed
    draw independently of each other's conversations.
    """
    p = kept_probability(call, profile, params)
    if p is None:
        return None
    return random.Random(f"{call.seed_id}|{call.arm}").random() < p
