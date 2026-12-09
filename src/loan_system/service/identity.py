"""Identity Verification (LLD §5.5.2, D12): DOB or the registered mobile's last 4 digits.

Two failed attempts lock identity for the rest of the call. Identity belongs to the call
session, so a new call starts unverified.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from sqlalchemy.orm import Session

from loan_system.db.models import Borrower, Call
from loan_system.service.calls import lock_open_call

MAX_FAILURES = 2


class IdentityStatus(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    LOCKED = "locked"


@dataclass(frozen=True)
class IdentityResult:
    status: IdentityStatus
    attempts_left: int


def confirm_identity(
    session: Session,
    call_id: uuid.UUID,
    *,
    dob: date | None = None,
    mobile_last4: str | None = None,
) -> IdentityResult:
    """Exactly one of `dob` or `mobile_last4` (the API validates this)."""
    call = lock_open_call(session, call_id)
    if call.identity_status == IdentityStatus.LOCKED:
        return _result(call)
    if call.identity_status == IdentityStatus.VERIFIED:
        return _result(call)

    borrower = session.get_one(Borrower, call.borrower_id)
    matches = borrower.dob == dob if dob is not None else borrower.mobile[-4:] == mobile_last4
    if matches:
        call.identity_status = IdentityStatus.VERIFIED
    else:
        call.identity_failures += 1
        if call.identity_failures >= MAX_FAILURES:
            call.identity_status = IdentityStatus.LOCKED
    session.flush()
    return _result(call)


def is_verified(call: Call) -> bool:
    return call.identity_status == IdentityStatus.VERIFIED


def _result(call: Call) -> IdentityResult:
    return IdentityResult(
        status=IdentityStatus(call.identity_status),
        attempts_left=max(0, MAX_FAILURES - call.identity_failures),
    )
