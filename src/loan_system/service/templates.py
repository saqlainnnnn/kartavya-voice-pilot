"""Template Borrowers: the seeded originals that every Call's Borrower Clone is copied from."""

import uuid
from datetime import UTC, date
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, PositiveInt
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from loan_system.db.models import Borrower, ContactAttempt, DncEntry, Emi, Loan, Payment

UtcDatetime = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]


class NewEmi(BaseModel):
    seq: PositiveInt
    due_date: date
    amount_paise: PositiveInt


class NewPayment(BaseModel):
    amount_paise: PositiveInt
    utr: str = Field(min_length=1)
    received_at: UtcDatetime


class NewLoan(BaseModel):
    account_number: str = Field(pattern=r"^\d{12}$")
    principal_paise: PositiveInt
    emi_paise: PositiveInt
    tenure_months: PositiveInt
    start_date: date
    emis: list[NewEmi] = Field(min_length=1)
    payments: list[NewPayment] = []


class NewContactAttempt(BaseModel):
    attempted_at: UtcDatetime
    connected: bool


class NewTemplate(BaseModel):
    first_name: str = Field(min_length=1)
    last_name: str = Field(min_length=1)
    dob: date
    mobile: str = Field(pattern=r"^[6-9]\d{9}$")
    language: str = "en"
    loans: list[NewLoan] = Field(min_length=1)
    contact_attempts: list[NewContactAttempt] = []
    dnc: bool = False


class EmiView(BaseModel):
    seq: int
    due_date: date
    amount_paise: int


class PaymentView(BaseModel):
    amount_paise: int
    utr: str
    received_at: UtcDatetime


class LoanView(BaseModel):
    id: uuid.UUID
    account_number: str
    principal_paise: int
    emi_paise: int
    tenure_months: int
    start_date: date
    emis: list[EmiView]
    payments: list[PaymentView]


class ContactAttemptView(BaseModel):
    attempted_at: UtcDatetime
    connected: bool
    call_id: uuid.UUID | None


class BorrowerView(BaseModel):
    id: uuid.UUID
    first_name: str
    last_name: str
    dob: date
    mobile: str
    language: str
    is_template: bool
    cloned_from_id: uuid.UUID | None
    loans: list[LoanView]
    contact_attempts: list[ContactAttemptView]
    dnc: bool


def create_template(session: Session, template: NewTemplate) -> uuid.UUID:
    borrower = Borrower(
        id=uuid.uuid4(),
        first_name=template.first_name,
        last_name=template.last_name,
        dob=template.dob,
        mobile=template.mobile,
        language=template.language,
        is_template=True,
    )
    session.add(borrower)
    session.flush()
    for new_loan in template.loans:
        loan = Loan(
            id=uuid.uuid4(),
            borrower_id=borrower.id,
            **new_loan.model_dump(exclude={"emis", "payments"}),
        )
        session.add(loan)
        session.flush()
        session.add_all(Emi(loan_id=loan.id, **emi.model_dump()) for emi in new_loan.emis)
        session.add_all(Payment(loan_id=loan.id, **p.model_dump()) for p in new_loan.payments)
    session.add_all(
        ContactAttempt(borrower_id=borrower.id, **attempt.model_dump())
        for attempt in template.contact_attempts
    )
    if template.dnc:
        session.add(DncEntry(borrower_id=borrower.id, source="seed"))
    session.flush()
    return borrower.id


def load_borrower(session: Session, borrower_id: uuid.UUID) -> Borrower | None:
    """The Borrower with everything a clone copies, loaded explicitly."""
    return session.scalar(
        select(Borrower)
        .where(Borrower.id == borrower_id)
        .options(
            selectinload(Borrower.loans).selectinload(Loan.emis),
            selectinload(Borrower.loans).selectinload(Loan.payments),
            selectinload(Borrower.contact_attempts),
            selectinload(Borrower.dnc),
        )
    )


def view_borrower(session: Session, borrower_id: uuid.UUID) -> BorrowerView | None:
    borrower = load_borrower(session, borrower_id)
    if borrower is None:
        return None
    return BorrowerView.model_validate(
        {
            **{c: getattr(borrower, c) for c in BorrowerView.model_fields if c != "dnc"},
            "dnc": borrower.dnc is not None,
        },
        from_attributes=True,
    )
