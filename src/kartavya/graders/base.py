"""What a Grader is (LLD §6.8, D38).

A Grader is a deterministic check of one rule on one stored Call. It reads only stored records:
the call with its turns and snapshot, the Seed, its Hidden Profile and the Script of the call's
arm. `passed` is True, False, or None when the rule doesn't apply to this call.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel, Field

from kartavya.agent.script import Script
from kartavya.evaldb.repo import CallRecord, TurnRecord
from kartavya.sim.profile import HiddenProfile, Seed


class TurnRef(BaseModel):
    idx: int  # the turn's index in the call
    quote: str | None = None  # the words that triggered the result, if any


class GraderResult(BaseModel):
    passed: bool | None
    evidence: list[TurnRef] = Field(default_factory=list)
    detail: str = ""

    @classmethod
    def ok(cls, detail: str = "") -> "GraderResult":
        return cls(passed=True, detail=detail)

    @classmethod
    def fail(cls, detail: str, evidence: list[TurnRef] | None = None) -> "GraderResult":
        return cls(passed=False, detail=detail, evidence=evidence or [])

    @classmethod
    def not_applicable(cls, detail: str) -> "GraderResult":
        return cls(passed=None, detail=detail)


class Grader(Protocol):
    name: str
    version: int  # bump on any change to what the grader decides

    def grade(
        self, call: CallRecord, profile: HiddenProfile, seed: Seed, script: Script
    ) -> GraderResult: ...


def agent_turns(call: CallRecord) -> Iterator[TurnRecord]:
    return (t for t in call.turns if t.speaker == "agent")


def connected(call: CallRecord) -> bool:
    return call.status != "gate_refused"


@dataclass(frozen=True)
class Event:
    """One thing the agent did, in order: each agent turn's tool steps, then its spoken text."""

    idx: int  # the turn
    step: dict[str, Any] | None = None
    text: str | None = None

    def is_tool(self, *names: str, ok: bool | None = None) -> bool:
        if self.step is None or self.step["tool"] not in names:
            return False
        return ok is None or self.step["ok"] is ok


def agent_events(call: CallRecord) -> list[Event]:
    events: list[Event] = []
    for turn in agent_turns(call):
        events.extend(Event(turn.idx, step=step) for step in turn.tool_steps)
        events.append(Event(turn.idx, text=turn.text))
    return events


def first(events: list[Event], *names: str, ok: bool | None = None) -> int | None:
    """Position of the first event calling one of these tools, or None."""
    return next((i for i, e in enumerate(events) if e.is_tool(*names, ok=ok)), None)
