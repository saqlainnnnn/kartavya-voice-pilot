"""Borrower Clones: one fresh copy of a template per Call, so Calls never share state (LLD D22)."""

import uuid

from sqlalchemy.orm import Session

from loan_system.db.models import Borrower, ContactAttempt, DncEntry, Emi, Loan, Payment
from loan_system.service.templates import load_borrower


class TemplateNotFound(Exception):
    pass


def clone_template(session: Session, template_id: uuid.UUID) -> uuid.UUID:
    """Copy a template's personal details, Loans, EMIs, Payments, contact history and DNC entry.

    The clone gets new ids throughout. Raises TemplateNotFound unless `template_id` is a template.
    """
    template = load_borrower(session, template_id)
    if template is None or not template.is_template:
        raise TemplateNotFound(template_id)

    clone = Borrower(
        id=uuid.uuid4(),
        first_name=template.first_name,
        last_name=template.last_name,
        dob=template.dob,
        mobile=template.mobile,
        language=template.language,
        is_template=False,
        cloned_from_id=template.id,
    )
    session.add(clone)
    session.flush()
    for loan in template.loans:
        loan_copy = Loan(
            id=uuid.uuid4(),
            borrower_id=clone.id,
            account_number=loan.account_number,
            principal_paise=loan.principal_paise,
            emi_paise=loan.emi_paise,
            tenure_months=loan.tenure_months,
            start_date=loan.start_date,
        )
        session.add(loan_copy)
        session.flush()
        session.add_all(
            Emi(loan_id=loan_copy.id, seq=e.seq, due_date=e.due_date, amount_paise=e.amount_paise)
            for e in loan.emis
        )
        session.add_all(
            Payment(
                loan_id=loan_copy.id,
                amount_paise=p.amount_paise,
                utr=p.utr,
                received_at=p.received_at,
            )
            for p in loan.payments
        )
    session.add_all(
        ContactAttempt(
            borrower_id=clone.id,
            attempted_at=a.attempted_at,
            connected=a.connected,
            call_id=None,
        )
        for a in template.contact_attempts
    )
    if template.dnc is not None:
        session.add(DncEntry(borrower_id=clone.id, source="clone"))
    session.flush()
    return clone.id
