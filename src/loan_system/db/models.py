"""Loan database tables (LLD §5.1). Relationships raise on lazy load: every query says what it loads."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Timestamp = DateTime(timezone=True)


class Base(DeclarativeBase):
    """Declarative base for the loan database's tables."""


class Borrower(Base):
    __tablename__ = "borrowers"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    first_name: Mapped[str]
    last_name: Mapped[str]
    dob: Mapped[date]
    mobile: Mapped[str] = mapped_column(String(10))
    language: Mapped[str] = mapped_column(default="en")
    is_template: Mapped[bool]
    cloned_from_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("borrowers.id"))
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())

    loans: Mapped[list["Loan"]] = relationship(
        back_populates="borrower", lazy="raise", order_by="Loan.start_date"
    )
    contact_attempts: Mapped[list["ContactAttempt"]] = relationship(
        lazy="raise", order_by="ContactAttempt.attempted_at"
    )
    dnc: Mapped["DncEntry | None"] = relationship(lazy="raise")


class Loan(Base):
    __tablename__ = "loans"
    __table_args__ = (
        CheckConstraint("principal_paise > 0"),
        CheckConstraint("emi_paise > 0"),
        CheckConstraint("tenure_months > 0"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    borrower_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("borrowers.id"), index=True)
    account_number: Mapped[str] = mapped_column(String(12))
    principal_paise: Mapped[int] = mapped_column(BigInteger)
    emi_paise: Mapped[int] = mapped_column(BigInteger)
    tenure_months: Mapped[int]
    start_date: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())

    borrower: Mapped[Borrower] = relationship(back_populates="loans", lazy="raise")
    emis: Mapped[list["Emi"]] = relationship(lazy="raise", order_by="Emi.seq")
    payments: Mapped[list["Payment"]] = relationship(lazy="raise", order_by="Payment.received_at")


class Emi(Base):
    __tablename__ = "emis"
    __table_args__ = (UniqueConstraint("loan_id", "seq"), CheckConstraint("amount_paise > 0"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    loan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loans.id"))
    seq: Mapped[int]
    due_date: Mapped[date]
    amount_paise: Mapped[int] = mapped_column(BigInteger)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("amount_paise > 0"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    loan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loans.id"), index=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    utr: Mapped[str]
    received_at: Mapped[datetime] = mapped_column(Timestamp)


class DncEntry(Base):
    __tablename__ = "dnc"

    borrower_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("borrowers.id"), primary_key=True)
    added_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())
    source: Mapped[str]


class Call(Base):
    """A call session (D9). Only POST /calls creates one, after the Pre-Dial Gate allows it."""

    __tablename__ = "calls"
    __table_args__ = (
        CheckConstraint("identity_status IN ('unverified', 'verified', 'locked')"),
        CheckConstraint("status IN ('open', 'ended')"),
        CheckConstraint("identity_failures >= 0"),
        CheckConstraint(
            "outcome_code IN ('PTP', 'ALREADY_PAID', 'HARDSHIP_ESCALATED', 'DISPUTE_ESCALATED', "
            "'WRONG_PARTY', 'CALLBACK', 'REFUSED', 'UNVERIFIED', 'ABANDONED')",
            name="calls_outcome_code_check",
        ),
        CheckConstraint(
            "end_reason IN ('agent_ended', 'borrower_hung_up', 'turn_cap')",
            name="calls_end_reason_check",
        ),
        CheckConstraint(
            "(status = 'open') = (outcome_code IS NULL AND end_reason IS NULL AND ended_at IS NULL)",
            name="calls_ended_iff_outcome",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    borrower_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("borrowers.id"), index=True)
    simulated_now: Mapped[datetime | None] = mapped_column(Timestamp)
    token_hash: Mapped[str] = mapped_column(String(64))  # SHA-256 hex; the token is never stored
    identity_status: Mapped[str] = mapped_column(default="unverified")
    identity_failures: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="open")
    outcome_code: Mapped[str | None]
    end_reason: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(Timestamp)


class Promise(Base):
    """A Promise to Pay. At most one per call (unique on call_id)."""

    __tablename__ = "promises"
    __table_args__ = (CheckConstraint("amount_paise > 0"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"), unique=True)
    loan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loans.id"))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    promise_date: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class AlreadyPaidClaim(Base):
    """A borrower's claim to have paid, awaiting reconciliation. At most one per call."""

    __tablename__ = "already_paid_claims"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"), unique=True)
    loan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loans.id"))
    utr: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class PaymentLink(Base):
    """The messaging stub: a link that would have been sent. Nothing is sent."""

    __tablename__ = "payment_links"
    __table_args__ = (
        CheckConstraint("amount_paise > 0"),
        Index("ix_payment_links_call_id", "call_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"))
    loan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loans.id"))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    sent_at: Mapped[datetime] = mapped_column(Timestamp)


class Callback(Base):
    """A booked callback slot. At most one per call; it loosens the gate's day and time checks."""

    __tablename__ = "callbacks"
    __table_args__ = (Index("ix_callbacks_borrower_time", "borrower_id", "scheduled_for"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"), unique=True)
    borrower_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("borrowers.id"))
    scheduled_for: Mapped[datetime] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class Escalation(Base):
    """A case for the Human Queue. Several per call are allowed."""

    __tablename__ = "escalations"
    __table_args__ = (
        CheckConstraint("reason IN ('hardship', 'dispute', 'fraud', 'complaint')"),
        Index("ix_escalations_call_id", "call_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calls.id"))
    reason: Mapped[str]
    note: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())


class ContactAttempt(Base):
    """The Contact Cap ledger. Preloaded history has no call."""

    __tablename__ = "contact_attempts"
    __table_args__ = (Index("ix_contact_attempts_borrower_time", "borrower_id", "attempted_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    borrower_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("borrowers.id"))
    attempted_at: Mapped[datetime] = mapped_column(Timestamp)
    connected: Mapped[bool]
    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id"))


class AuditEntry(Base):
    """Append-only: the app role may only INSERT and SELECT (granted in the migration)."""

    __tablename__ = "audit_log"
    __table_args__ = (
        CheckConstraint("actor IN ('agent', 'runner', 'system', 'unauthenticated')"),
        CheckConstraint("decision IN ('allowed', 'refused')"),
        Index("ix_audit_log_call_id", "call_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())
    simulated_now: Mapped[datetime | None] = mapped_column(Timestamp)
    actor: Mapped[str]
    call_id: Mapped[uuid.UUID | None]
    borrower_id: Mapped[uuid.UUID | None]
    action: Mapped[str]
    decision: Mapped[str]
    error_code: Mapped[str | None]
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
