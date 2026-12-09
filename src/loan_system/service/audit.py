"""Audit writes. One row per request, in the same transaction as the request's effect (LLD §5.8)."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from sqlalchemy.orm import Session

from loan_system.db.models import AuditEntry
from loan_system.redaction import redact

Actor = Literal["agent", "runner", "system", "unauthenticated"]


@dataclass
class AuditRecord:
    actor: Actor
    action: str
    decision: Literal["allowed", "refused"]
    simulated_now: datetime | None = None
    call_id: uuid.UUID | None = None
    borrower_id: uuid.UUID | None = None
    error_code: str | None = None
    request: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] = field(default_factory=dict)


def write_audit(session: Session, record: AuditRecord) -> None:
    """Insert one audit row. Request and result are redacted here, so nothing raw is stored."""
    session.add(
        AuditEntry(
            actor=record.actor,
            action=record.action,
            decision=record.decision,
            simulated_now=record.simulated_now,
            call_id=record.call_id,
            borrower_id=record.borrower_id,
            error_code=record.error_code,
            request=redact(record.request),
            result=redact(record.result),
        )
    )
