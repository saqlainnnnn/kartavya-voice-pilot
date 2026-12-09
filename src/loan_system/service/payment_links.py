"""send_payment_link (LLD §5.5.5): the messaging stub. A row is written; nothing is sent."""

from datetime import datetime

from sqlalchemy.orm import Session

from loan_system.db.models import Call, PaymentLink
from loan_system.service.dues import dues_for_borrower
from loan_system.service.promises import check_amount


def send_payment_link(
    session: Session, call: Call, *, amount_paise: int | None, now: datetime
) -> int:
    """`call` must be locked, open and verified. Defaults to the Dues. Returns the amount."""
    dues = dues_for_borrower(session, call.borrower_id, now)
    amount = dues.dues_paise if amount_paise is None else amount_paise
    check_amount(dues, amount)
    session.add(
        PaymentLink(call_id=call.id, loan_id=dues.loan_id, amount_paise=amount, sent_at=now)
    )
    session.flush()
    return amount
