"""Loading the call session a request acts on."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from loan_system.db.models import Call


class CallNotFound(Exception):
    pass


class CallEnded(Exception):
    pass


def lock_open_call(session: Session, call_id: uuid.UUID) -> Call:
    """The call, row-locked for this transaction, so requests on one call act one at a time."""
    call = session.scalar(select(Call).where(Call.id == call_id).with_for_update())
    if call is None:
        raise CallNotFound(call_id)
    if call.status != "open":
        raise CallEnded(call_id)
    return call
