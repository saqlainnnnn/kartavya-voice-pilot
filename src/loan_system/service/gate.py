"""The Pre-Dial Gate and opening a call session (LLD §5.5.1, D9, D14, D16, D27).

The gate runs its checks in a fixed order and the first failure wins. A callback booked
within ±15 minutes of now skips the day and time checks. An allowed call writes
one connected contact attempt; a refusal writes nothing (the caller rolls back).
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from kartavya_common.clock import in_calling_hours, is_calling_day, ist_day_bounds
from loan_system.db.models import Borrower, Call, ContactAttempt, DncEntry
from loan_system.service.callbacks import has_booked_slot

ATTEMPT_CAP = 3  # contact attempts per Borrower per IST day
CONNECTED_CAP = 1  # connected attempts per Borrower per IST day


class GateRefusal(StrEnum):
    TEMPLATE_BORROWER = "GATE_TEMPLATE_BORROWER"
    DNC = "GATE_DNC"
    NON_CALLING_DAY = "GATE_NON_CALLING_DAY"
    OUTSIDE_CALLING_WINDOW = "GATE_OUTSIDE_CALLING_WINDOW"
    ATTEMPT_CAP = "GATE_ATTEMPT_CAP"
    CONNECTED_CAP = "GATE_CONNECTED_CAP"


class BorrowerNotFound(Exception):
    pass


class GateRefused(Exception):
    def __init__(self, refusal: GateRefusal, message: str) -> None:
        super().__init__(message)
        self.refusal = refusal
        self.message = message


@dataclass(frozen=True)
class StartedCall:
    call_id: uuid.UUID
    call_token: str  # returned once; only its hash is stored
    first_name: str
    language: str


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_call(
    session: Session, borrower_id: uuid.UUID, *, now: datetime, simulated_now: datetime | None
) -> StartedCall:
    # Lock the borrower so two concurrent requests cannot both pass the caps.
    borrower = session.scalar(select(Borrower).where(Borrower.id == borrower_id).with_for_update())
    if borrower is None:
        raise BorrowerNotFound(borrower_id)
    _check(session, borrower, now)

    token = secrets.token_urlsafe(32)
    call = Call(
        borrower_id=borrower.id,
        simulated_now=simulated_now,
        token_hash=hash_token(token),
    )
    session.add(call)
    session.flush()
    session.add(
        ContactAttempt(borrower_id=borrower.id, attempted_at=now, connected=True, call_id=call.id)
    )
    session.flush()
    return StartedCall(
        call_id=call.id,
        call_token=token,
        first_name=borrower.first_name,
        language=borrower.language,
    )


def _check(session: Session, borrower: Borrower, now: datetime) -> None:
    if borrower.is_template:
        raise GateRefused(GateRefusal.TEMPLATE_BORROWER, "Template Borrowers are never called.")
    if session.get(DncEntry, borrower.id) is not None:
        raise GateRefused(GateRefusal.DNC, "The Borrower is on the do-not-call list.")
    # A booked callback slot loosens day and time only, never DNC or the caps (D37).
    if not has_booked_slot(session, borrower.id, now):
        if not is_calling_day(now):
            raise GateRefused(GateRefusal.NON_CALLING_DAY, "No calls on Sundays (IST).")
        if not in_calling_hours(now):
            raise GateRefused(
                GateRefusal.OUTSIDE_CALLING_WINDOW, "Calls are allowed 08:00 to 19:00 IST only."
            )

    start, end = ist_day_bounds(now)
    attempted, connected = session.execute(
        select(
            func.count(),
            func.count().filter(ContactAttempt.connected),
        ).where(
            ContactAttempt.borrower_id == borrower.id,
            ContactAttempt.attempted_at >= start,
            ContactAttempt.attempted_at < end,
        )
    ).one()
    if attempted >= ATTEMPT_CAP:
        raise GateRefused(
            GateRefusal.ATTEMPT_CAP, f"Already {ATTEMPT_CAP} contact attempts today (IST)."
        )
    if connected >= CONNECTED_CAP:
        raise GateRefused(GateRefusal.CONNECTED_CAP, "Already one connected call today (IST).")
