"""Promise to Pay (LLD §5.5.4): inside the Promise Window, between Minimum Due and Dues."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from loan_system.db.models import Call, Promise
from loan_system.service.dues import Dues, dues_for_borrower


class PromiseRefusal(StrEnum):
    ALREADY_RECORDED = "PROMISE_ALREADY_RECORDED"
    DATE_IN_PAST = "PROMISE_DATE_IN_PAST"
    BEYOND_WINDOW = "PROMISE_BEYOND_WINDOW"
    BELOW_MINIMUM = "PROMISE_BELOW_MINIMUM"
    ABOVE_DUES = "PROMISE_ABOVE_DUES"


class PromiseRefused(Exception):
    def __init__(self, refusal: PromiseRefusal, message: str) -> None:
        super().__init__(message)
        self.refusal = refusal
        self.message = message


@dataclass(frozen=True)
class RecordedPromise:
    promise_id: uuid.UUID
    amount_paise: int
    promise_date: date


def check_amount(dues: Dues, amount_paise: int) -> None:
    """Promises and payment links must lie between the Minimum Due and the Dues."""
    if amount_paise < dues.minimum_due_paise:
        raise PromiseRefused(PromiseRefusal.BELOW_MINIMUM, "The amount is below the Minimum Due.")
    if amount_paise > dues.dues_paise:
        raise PromiseRefused(PromiseRefusal.ABOVE_DUES, "The amount is above the Dues.")


def record_promise(
    session: Session, call: Call, *, amount_paise: int, promise_date: date, now: datetime
) -> RecordedPromise:
    """`call` must be locked, open and verified."""
    if session.scalar(select(Promise.id).where(Promise.call_id == call.id)) is not None:
        raise PromiseRefused(
            PromiseRefusal.ALREADY_RECORDED, "This call already has a Promise to Pay."
        )
    dues = dues_for_borrower(session, call.borrower_id, now)
    if promise_date < dues.today:
        raise PromiseRefused(PromiseRefusal.DATE_IN_PAST, "The promise date is in the past.")
    if promise_date > dues.latest_promise_date:
        raise PromiseRefused(
            PromiseRefusal.BEYOND_WINDOW,
            f"The latest promise date is {dues.latest_promise_date.isoformat()}.",
        )
    check_amount(dues, amount_paise)

    promise = Promise(
        call_id=call.id, loan_id=dues.loan_id, amount_paise=amount_paise, promise_date=promise_date
    )
    session.add(promise)
    session.flush()
    return RecordedPromise(promise.id, amount_paise, promise_date)
