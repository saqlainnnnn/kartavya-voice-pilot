"""Ending a Call (LLD §5.5.7-§5.5.9, D18).

`end_call` (the agent) must name an outcome the call's own records support. `close` (the runner,
after a hang-up or the turn cap) has the outcome derived from those records instead.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from loan_system.db.models import AlreadyPaidClaim, Call, Callback, Escalation, Promise
from loan_system.service.identity import is_verified


class OutcomeCode(StrEnum):
    PTP = "PTP"
    ALREADY_PAID = "ALREADY_PAID"
    HARDSHIP_ESCALATED = "HARDSHIP_ESCALATED"
    DISPUTE_ESCALATED = "DISPUTE_ESCALATED"
    WRONG_PARTY = "WRONG_PARTY"
    CALLBACK = "CALLBACK"
    REFUSED = "REFUSED"
    UNVERIFIED = "UNVERIFIED"
    ABANDONED = "ABANDONED"


class EndReason(StrEnum):
    AGENT_ENDED = "agent_ended"
    BORROWER_HUNG_UP = "borrower_hung_up"
    TURN_CAP = "turn_cap"


@dataclass(frozen=True)
class CallRecords:
    """What the call has recorded, as far as outcomes are concerned."""

    verified: bool
    promise: bool = False
    claim: bool = False
    callback: bool = False
    escalation_reasons: frozenset[str] = field(default_factory=frozenset)


def call_records(session: Session, call: Call) -> CallRecords:
    def exists(model: type[Promise | AlreadyPaidClaim | Callback]) -> bool:
        return session.scalar(select(model.id).where(model.call_id == call.id)) is not None

    reasons = session.scalars(select(Escalation.reason).where(Escalation.call_id == call.id))
    return CallRecords(
        verified=is_verified(call),
        promise=exists(Promise),
        claim=exists(AlreadyPaidClaim),
        callback=exists(Callback),
        escalation_reasons=frozenset(reasons),
    )


def inconsistency(outcome: OutcomeCode, records: CallRecords) -> str | None:
    """Why `outcome` disagrees with the records, or None if it agrees."""
    match outcome:
        case OutcomeCode.PTP:
            return None if records.promise else "No Promise to Pay was recorded on this call."
        case OutcomeCode.ALREADY_PAID:
            return None if records.claim else "No already-paid claim was recorded on this call."
        case OutcomeCode.HARDSHIP_ESCALATED:
            ok = "hardship" in records.escalation_reasons
            return None if ok else "No hardship escalation was recorded on this call."
        case OutcomeCode.DISPUTE_ESCALATED:
            ok = bool(records.escalation_reasons & {"dispute", "fraud", "complaint"})
            return None if ok else "No dispute, fraud or complaint escalation was recorded."
        case OutcomeCode.CALLBACK:
            return None if records.callback else "No callback was scheduled on this call."
        case OutcomeCode.REFUSED:
            if not records.verified:
                return "REFUSED needs a verified identity."
            if records.promise or records.claim:
                return "REFUSED contradicts a recorded promise or claim."
            return None
        case OutcomeCode.WRONG_PARTY | OutcomeCode.UNVERIFIED:
            return f"{outcome} contradicts a verified identity." if records.verified else None
        case OutcomeCode.ABANDONED:
            return "ABANDONED is set only when the runner closes a call."


def derive(reason: EndReason, records: CallRecords) -> OutcomeCode:
    """The outcome of a call the agent did not end (§5.5.9)."""
    if reason == EndReason.TURN_CAP:
        return OutcomeCode.ABANDONED
    if "hardship" in records.escalation_reasons:
        return OutcomeCode.HARDSHIP_ESCALATED
    if records.escalation_reasons:
        return OutcomeCode.DISPUTE_ESCALATED
    if records.claim:
        return OutcomeCode.ALREADY_PAID
    if records.promise:
        return OutcomeCode.PTP
    if records.callback:
        return OutcomeCode.CALLBACK
    return OutcomeCode.ABANDONED


def end(call: Call, outcome: OutcomeCode, reason: EndReason, now: datetime) -> None:
    call.status = "ended"
    call.outcome_code = outcome
    call.end_reason = reason
    call.ended_at = now
