"""escalate (LLD §5.5.5): a case for the Human Queue. Any identity status; several per call."""

import uuid
from enum import StrEnum

from sqlalchemy.orm import Session

from loan_system.db.models import Call, Escalation


class EscalationReason(StrEnum):
    HARDSHIP = "hardship"
    DISPUTE = "dispute"
    FRAUD = "fraud"
    COMPLAINT = "complaint"


def escalate(session: Session, call: Call, *, reason: EscalationReason, note: str) -> uuid.UUID:
    """`call` must be locked and open."""
    escalation = Escalation(call_id=call.id, reason=reason, note=note)
    session.add(escalation)
    session.flush()
    return escalation.id
