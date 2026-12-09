"""Loading the call session a tool request acts on."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from loan_system.db.models import Call


class CallEnded(Exception):
    pass


def lock_open_call(session: Session, call_id: uuid.UUID) -> Call:
    """The call, row-locked for this transaction, so concurrent tools act one at a time."""
    call = session.scalars(select(Call).where(Call.id == call_id).with_for_update()).one()
    if call.status != "open":
        raise CallEnded(call_id)
    return call
