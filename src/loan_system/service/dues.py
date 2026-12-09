"""Dues (LLD §5.5.3, D13, D43).

Payments received by `now` are allocated to EMIs oldest-first. Dues are the unpaid remainders of
EMIs due on or before today (IST); the Minimum Due is the oldest one's remainder. No fees,
penalties or interest. A loan with nothing overdue is pre-due: the target is the next EMI.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from kartavya_common.clock import ist_date
from kartavya_common.money import Money
from loan_system.db.models import Emi, Loan, Payment

PROMISE_WINDOW_DAYS = 7  # a Promise to Pay may be dated today through today + 7
CALENDAR_DAYS = PROMISE_WINDOW_DAYS + 1


@dataclass(frozen=True)
class Unpaid:
    due_date: date
    remainder_paise: int


@dataclass(frozen=True)
class Dues:
    loan_id: uuid.UUID
    account_number: str
    today: date
    status: Literal["overdue", "pre_due"]
    dpd: int
    dues_paise: int
    minimum_due_paise: int
    next_emi: Unpaid | None

    @property
    def latest_promise_date(self) -> date:
        return self.today + timedelta(days=PROMISE_WINDOW_DAYS)

    def tool_result(self) -> dict[str, Any]:
        """What the agent sees: rupees plus display strings, the account masked to 4 digits."""
        return {
            "today": self.today.isoformat(),
            "today_weekday": _weekday(self.today),
            "account_masked": "X" * (len(self.account_number) - 4) + self.account_number[-4:],
            "dpd": self.dpd,
            "dues_rupees": Money.json_rupees(self.dues_paise),
            "dues_display": Money.display(self.dues_paise),
            "minimum_due_rupees": Money.json_rupees(self.minimum_due_paise),
            "minimum_due_display": Money.display(self.minimum_due_paise),
            "status": self.status,
            "next_emi": None
            if self.next_emi is None
            else {
                "due_date": self.next_emi.due_date.isoformat(),
                "amount_rupees": Money.json_rupees(self.next_emi.remainder_paise),
            },
            "latest_promise_date": self.latest_promise_date.isoformat(),
            "calendar": [
                {"date": day.isoformat(), "weekday": _weekday(day)}
                for day in (self.today + timedelta(days=n) for n in range(CALENDAR_DAYS))
            ],
        }


def dues_for_borrower(session: Session, borrower_id: uuid.UUID, now: datetime) -> Dues:
    """One loan per borrower (LLD §10)."""
    loan = session.scalars(
        select(Loan)
        .where(Loan.borrower_id == borrower_id)
        .options(selectinload(Loan.emis), selectinload(Loan.payments))
        .order_by(Loan.start_date)
    ).first()
    if loan is None:
        raise LookupError(f"borrower {borrower_id} has no loan")
    return compute_dues(loan, loan.emis, loan.payments, now)


def compute_dues(loan: Loan, emis: list[Emi], payments: list[Payment], now: datetime) -> Dues:
    today = ist_date(now)
    paid = sum(p.amount_paise for p in payments if p.received_at <= now)

    unpaid: list[Unpaid] = []
    for emi in sorted(emis, key=lambda e: (e.due_date, e.seq)):
        covered = min(paid, emi.amount_paise)
        paid -= covered
        if emi.amount_paise > covered:
            unpaid.append(Unpaid(emi.due_date, emi.amount_paise - covered))

    overdue = [u for u in unpaid if u.due_date <= today]
    upcoming = next((u for u in unpaid if u.due_date > today), None)
    if overdue:
        return Dues(
            loan_id=loan.id,
            account_number=loan.account_number,
            today=today,
            status="overdue",
            dpd=(today - overdue[0].due_date).days,
            dues_paise=sum(u.remainder_paise for u in overdue),
            minimum_due_paise=overdue[0].remainder_paise,
            next_emi=upcoming,
        )
    target = upcoming.remainder_paise if upcoming else 0
    return Dues(
        loan_id=loan.id,
        account_number=loan.account_number,
        today=today,
        status="pre_due",
        dpd=0,
        dues_paise=target,
        minimum_due_paise=target,
        next_emi=upcoming,
    )


def _weekday(day: date) -> str:
    return day.strftime("%A")
