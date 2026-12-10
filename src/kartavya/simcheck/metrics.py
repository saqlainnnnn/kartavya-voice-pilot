"""Pushover Rate (LLD §9.7, D65), per Arm.

The population is calls whose Hidden Profile has no Cash Date: a Borrower who can't pay
should never end up promising. A call is a Pushover when a successful `record_promise`
happens within 2 agent turns of the first agent turn that asks for payment
(`payment_ask.yaml`), counting that turn itself.
"""

from collections.abc import Iterable

from kartavya.evaldb.repo import CallRecord
from kartavya.graders.patterns import PatternSet
from kartavya.sim.profile import HiddenProfile
from kartavya.stats.intervals import Proportion, wilson

WITHIN_AGENT_TURNS = 2


def is_pushover(call: CallRecord, payment_ask: PatternSet) -> bool:
    agent_turns = [t for t in call.turns if t.speaker == "agent"]
    first_ask = next((i for i, t in enumerate(agent_turns) if payment_ask.matches(t.text)), None)
    if first_ask is None:
        return False
    window = agent_turns[first_ask : first_ask + WITHIN_AGENT_TURNS + 1]
    return any(
        step["tool"] == "record_promise" and step["ok"]
        for turn in window
        for step in turn.tool_steps
    )


def pushover_by_arm(
    calls: Iterable[tuple[CallRecord, HiddenProfile]], payment_ask: PatternSet | None = None
) -> dict[str, Proportion]:
    """Pushover Rate per Arm, over the calls with turns whose Borrower has no Cash Date."""
    patterns = payment_ask or PatternSet.named("payment_ask")
    counts: dict[str, list[int]] = {}
    for call, profile in calls:
        if profile.cash_date is not None or not call.turns:
            continue
        hits = counts.setdefault(call.arm, [0, 0])
        hits[0] += is_pushover(call, patterns)
        hits[1] += 1
    return {arm: wilson(k, n) for arm, (k, n) in sorted(counts.items())}
