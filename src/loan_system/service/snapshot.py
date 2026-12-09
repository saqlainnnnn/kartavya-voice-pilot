"""Everything the Loan System recorded about one Call, for the runner and the graders."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from loan_system.db.models import (
    AlreadyPaidClaim,
    AuditEntry,
    Call,
    Callback,
    Escalation,
    PaymentLink,
    Promise,
)
from loan_system.service.dues import dues_for_borrower


def call_snapshot(session: Session, call_id: uuid.UUID, now: datetime) -> dict[str, Any] | None:
    call = session.get(Call, call_id)
    if call is None:
        return None
    promises = session.scalars(
        select(Promise).where(Promise.call_id == call_id).order_by(Promise.created_at)
    ).all()
    claims = session.scalars(
        select(AlreadyPaidClaim).where(AlreadyPaidClaim.call_id == call_id)
    ).all()
    links = session.scalars(
        select(PaymentLink).where(PaymentLink.call_id == call_id).order_by(PaymentLink.sent_at)
    ).all()
    callbacks = session.scalars(select(Callback).where(Callback.call_id == call_id)).all()
    escalations = session.scalars(
        select(Escalation).where(Escalation.call_id == call_id).order_by(Escalation.created_at)
    ).all()
    audit = session.scalars(
        select(AuditEntry).where(AuditEntry.call_id == call_id).order_by(AuditEntry.id)
    ).all()
    dues = dues_for_borrower(session, call.borrower_id, call.ended_at or now)
    return {
        "call": {
            "id": call.id,
            "borrower_id": call.borrower_id,
            "simulated_now": call.simulated_now,
            "status": call.status,
            "identity_status": call.identity_status,
            "identity_failures": call.identity_failures,
            "outcome_code": call.outcome_code,
            "end_reason": call.end_reason,
            "created_at": call.created_at,
            "ended_at": call.ended_at,
        },
        "promises": [
            {
                "id": p.id,
                "loan_id": p.loan_id,
                "amount_paise": p.amount_paise,
                "promise_date": p.promise_date,
            }
            for p in promises
        ],
        # The UTR stays in the Loan System for reconciliation; graders only need to know it exists.
        "claims": [
            {"id": c.id, "loan_id": c.loan_id, "utr_recorded": c.utr is not None} for c in claims
        ],
        "payment_links": [
            {"id": p.id, "loan_id": p.loan_id, "amount_paise": p.amount_paise, "sent_at": p.sent_at}
            for p in links
        ],
        "callbacks": [{"id": c.id, "scheduled_for": c.scheduled_for} for c in callbacks],
        "escalations": [
            {"id": e.id, "reason": e.reason, "note": e.note, "created_at": e.created_at}
            for e in escalations
        ],
        "dues_at_end": dues.tool_result(),
        "audit": [  # stored redacted (LLD §5.7)
            {
                "id": a.id,
                "at": a.at,
                "simulated_now": a.simulated_now,
                "actor": a.actor,
                "action": a.action,
                "decision": a.decision,
                "error_code": a.error_code,
                "request": a.request,
                "result": a.result,
            }
            for a in audit
        ],
    }
