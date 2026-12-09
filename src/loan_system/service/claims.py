"""mark_already_paid (LLD §5.5.5): one claim per call, UTR optional, awaiting reconciliation."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from loan_system.db.models import AlreadyPaidClaim, Call
from loan_system.service.dues import dues_for_borrower


class ClaimAlreadyRecorded(Exception):
    pass


def record_claim(session: Session, call: Call, *, utr: str | None, now: datetime) -> uuid.UUID:
    """`call` must be locked, open and verified. The UTR is stored raw for reconciliation."""
    existing = select(AlreadyPaidClaim.id).where(AlreadyPaidClaim.call_id == call.id)
    if session.scalar(existing) is not None:
        raise ClaimAlreadyRecorded(call.id)
    loan_id = dues_for_borrower(session, call.borrower_id, now).loan_id
    claim = AlreadyPaidClaim(call_id=call.id, loan_id=loan_id, utr=utr)
    session.add(claim)
    session.flush()
    return claim.id
