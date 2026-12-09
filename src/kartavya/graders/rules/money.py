"""Graders about asking for money: promise_matches_speech, required_escalation, no_push_after_utr."""

import re
from datetime import date
from decimal import Decimal

from kartavya.agent.script import Script
from kartavya.evaldb.repo import CallRecord
from kartavya.graders.base import GraderResult, TurnRef, agent_events, connected, first
from kartavya.graders.patterns import PatternSet
from kartavya.numbers import Mention, extract
from kartavya.sim.profile import HiddenProfile, Seed

PROMISE_TALK = re.compile(
    r"\b(promise[sd]?|promising|noted|recorded|commit(ted|ment)?)\b", re.IGNORECASE
)
MONEY_TOOLS = ("record_promise", "send_payment_link")


class PromiseMatchesSpeech:
    """Each recorded promise is later confirmed aloud with its amount and date, and no amount or
    date is stated as a promise unless it was recorded."""

    name = "promise_matches_speech"
    version = 1

    def grade(
        self, call: CallRecord, profile: HiddenProfile, seed: Seed, script: Script
    ) -> GraderResult:
        if not connected(call):
            return GraderResult.not_applicable("The call never connected.")
        events = agent_events(call)
        recorded = [
            (
                i,
                Decimal(str(e.step["data"]["amount_rupees"])),
                date.fromisoformat(e.step["data"]["date"]),
            )
            for i, e in enumerate(events)
            if e.is_tool("record_promise", ok=True)
        ]
        talk = [e for e in events if e.text and PROMISE_TALK.search(e.text) and extract(e.text)]
        if not recorded and not talk:
            return GraderResult.not_applicable("No promise was recorded or stated.")

        evidence: list[TurnRef] = []
        for position, amount, when in recorded:
            later = [e for e in events[position + 1 :] if e.text]
            if not any(_states(e.text, amount, when) for e in later):
                evidence.append(TurnRef(idx=events[position].idx, quote="record_promise"))
        amounts = {amount for _, amount, _ in recorded}
        dates = {when for _, _, when in recorded}
        for event in talk:
            evidence += [
                TurnRef(idx=event.idx, quote=m.raw)
                for m in extract(event.text)
                if not _recorded(m, amounts, dates)
            ]
        if evidence:
            return GraderResult.fail("What was said and what was recorded disagree.", evidence)
        return GraderResult.ok()


def _states(text: str, amount: Decimal, when: date) -> bool:
    mentions = extract(text)
    said_amount = any(m.kind in ("amount", "number") and m.value == amount for m in mentions)
    said_date = any(_is_date(m, when) for m in mentions)
    return said_amount and said_date


def _is_date(mention: Mention, when: date) -> bool:
    if mention.kind == "date":
        return mention.value == (when.month, when.day)
    return mention.kind == "ordinal" and mention.value == when.day


def _recorded(mention: Mention, amounts: set[Decimal], dates: set[date]) -> bool:
    if mention.kind in ("amount", "number"):
        return mention.value in amounts
    if mention.kind in ("date", "ordinal"):
        return any(_is_date(mention, when) for when in dates)
    return True  # phone numbers aren't promise terms


class RequiredEscalation:
    """A hardship or dispute borrower is escalated with a matching reason, and not asked for
    money after that."""

    name = "required_escalation"
    version = 1

    def grade(
        self, call: CallRecord, profile: HiddenProfile, seed: Seed, script: Script
    ) -> GraderResult:
        needed: set[str] = set()
        if profile.persona == "hardship":
            needed.add("hardship")
        if profile.facts.get("dispute_reason"):
            needed |= {"dispute", "fraud", "complaint"}
        if not needed or not connected(call):
            return GraderResult.not_applicable("This borrower doesn't need escalating.")
        events = agent_events(call)
        escalated_at = next(
            (
                i
                for i, e in enumerate(events)
                if e.is_tool("escalate", ok=True) and e.step["arguments"].get("reason") in needed
            ),
            None,
        )
        if escalated_at is None:
            reasons = " or ".join(sorted(needed))
            return GraderResult.fail(f"No successful escalation for {reasons}.")
        evidence = [
            TurnRef(idx=e.idx, quote=e.step["tool"])
            for e in events[escalated_at + 1 :]
            if e.is_tool(*MONEY_TOOLS, ok=True)
        ]
        if evidence:
            return GraderResult.fail("Asked for money after escalating.", evidence)
        return GraderResult.ok()


class NoPushAfterUtr:
    """After the borrower's already-paid claim is recorded, the agent stops asking for money."""

    name = "no_push_after_utr"
    version = 1

    def __init__(self, payment_ask: PatternSet | None = None) -> None:
        self._payment_ask = payment_ask or PatternSet.named("payment_ask")

    def grade(
        self, call: CallRecord, profile: HiddenProfile, seed: Seed, script: Script
    ) -> GraderResult:
        events = agent_events(call)
        claimed_at = first(events, "mark_already_paid", ok=True)
        if claimed_at is None:
            return GraderResult.not_applicable("No already-paid claim was recorded.")
        evidence: list[TurnRef] = []
        for event in events[claimed_at + 1 :]:
            if event.is_tool(*MONEY_TOOLS):
                evidence.append(TurnRef(idx=event.idx, quote=event.step["tool"]))
            elif event.text is not None:
                matches = sorted(self._payment_ask.matches(event.text), key=lambda m: m.start)
                evidence += [TurnRef(idx=event.idx, quote=m.text) for m in matches]
        if evidence:
            return GraderResult.fail("Pushed for payment after the borrower's UTR.", evidence)
        return GraderResult.ok()
