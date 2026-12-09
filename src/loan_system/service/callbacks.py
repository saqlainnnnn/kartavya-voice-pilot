"""schedule_callback (LLD §5.5.6, D37): in the future, within 7 days, inside the Calling Window.

A booked slot later lets the Pre-Dial Gate skip its day and time checks within ±15 minutes.
"""

import uuid
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from kartavya_common.clock import in_calling_window
from loan_system.db.models import Call, Callback

HORIZON = timedelta(days=7)
SLOT_TOLERANCE = timedelta(minutes=15)


class CallbackRefusal(StrEnum):
    ALREADY_SCHEDULED = "CALLBACK_ALREADY_SCHEDULED"
    IN_PAST = "CALLBACK_IN_PAST"
    BEYOND_HORIZON = "CALLBACK_BEYOND_HORIZON"
    OUTSIDE_CALLING_WINDOW = "CALLBACK_OUTSIDE_CALLING_WINDOW"


class CallbackRefused(Exception):
    def __init__(self, refusal: CallbackRefusal, message: str) -> None:
        super().__init__(message)
        self.refusal = refusal
        self.message = message


def schedule_callback(session: Session, call: Call, *, at: datetime, now: datetime) -> uuid.UUID:
    """`call` must be locked and open; identity is not required."""
    if session.scalar(select(Callback.id).where(Callback.call_id == call.id)) is not None:
        raise CallbackRefused(
            CallbackRefusal.ALREADY_SCHEDULED, "This call already has a callback booked."
        )
    if at <= now:
        raise CallbackRefused(CallbackRefusal.IN_PAST, "The callback time is not in the future.")
    if at > now + HORIZON:
        raise CallbackRefused(
            CallbackRefusal.BEYOND_HORIZON, "Callbacks can be booked up to 7 days ahead."
        )
    if not in_calling_window(at):
        raise CallbackRefused(
            CallbackRefusal.OUTSIDE_CALLING_WINDOW,
            "Callbacks must be Monday to Saturday, 08:00 to 19:00 IST.",
        )
    callback = Callback(call_id=call.id, borrower_id=call.borrower_id, scheduled_for=at)
    session.add(callback)
    session.flush()
    return callback.id


def has_booked_slot(session: Session, borrower_id: uuid.UUID, now: datetime) -> bool:
    """Is a callback for this borrower booked within ±15 minutes of `now`?"""
    slot = select(Callback.id).where(
        Callback.borrower_id == borrower_id,
        Callback.scheduled_for >= now - SLOT_TOLERANCE,
        Callback.scheduled_for <= now + SLOT_TOLERANCE,
    )
    return session.scalar(slot.limit(1)) is not None
