"""What a Call costs, per role (LLD §8.8): tokens and model calls, from the stored turns.

Agent turns carry the agent's usage, Borrower turns the Simulated Borrower's. Gate-refused
calls made no model calls and are left out. p90 is nearest-rank, so it's a value some call
actually had.
"""

import math
from dataclasses import dataclass

from kartavya.evaldb.repo import CallRecord

ROLES = {"agent": "agent", "borrower": "borrower"}  # turn speaker → role


@dataclass(frozen=True)
class Spread:
    mean: float
    p90: int
    max: int

    @classmethod
    def of(cls, values: list[int]) -> "Spread":
        if not values:
            raise ValueError("no values")
        ordered = sorted(values)
        rank = math.ceil(0.9 * len(ordered))
        return cls(sum(ordered) / len(ordered), ordered[rank - 1], ordered[-1])


@dataclass(frozen=True)
class RoleCost:
    calls: int
    tokens: Spread  # input + output, per call
    input_tokens: Spread
    output_tokens: Spread
    model_calls: Spread
    cache_hits: int  # model calls answered from the response cache, over all calls


def role_costs(calls: list[CallRecord]) -> dict[str, RoleCost]:
    connected = [c for c in calls if c.status != "gate_refused"]
    if not connected:
        return {}
    costs = {}
    for speaker, role in ROLES.items():
        per_call = [_totals(c, speaker) for c in connected]
        costs[role] = RoleCost(
            calls=len(connected),
            tokens=Spread.of([t["input_tokens"] + t["output_tokens"] for t in per_call]),
            input_tokens=Spread.of([t["input_tokens"] for t in per_call]),
            output_tokens=Spread.of([t["output_tokens"] for t in per_call]),
            model_calls=Spread.of([t["model_calls"] for t in per_call]),
            cache_hits=sum(t["cache_hits"] for t in per_call),
        )
    return costs


def _totals(call: CallRecord, speaker: str) -> dict[str, int]:
    totals = {"input_tokens": 0, "output_tokens": 0, "cache_hits": 0, "model_calls": 0}
    for turn in call.turns:
        if turn.speaker != speaker:
            continue
        usage = turn.usage or {}
        for key in ("input_tokens", "output_tokens", "cache_hits"):
            totals[key] += usage.get(key, 0)
        totals["model_calls"] += turn.model_calls
    return totals
