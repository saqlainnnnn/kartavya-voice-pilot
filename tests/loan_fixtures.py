"""Loan data shared by the test seams: API keys, a Simulated Now and a template Borrower."""

from typing import Any

AGENT_KEY = "agent-key-for-tests-0123456789"
RUNNER_KEY = "runner-key-for-tests-0123456789"
SIM_NOW = "2026-12-14T10:30:00+05:30"  # a Monday, inside the Calling Window


def template_payload(**overrides: Any) -> dict[str, Any]:
    """A template Borrower 12 DPD on one Loan, with history and no DNC entry."""
    payload: dict[str, Any] = {
        "first_name": "Rahul",
        "last_name": "Verma",
        "dob": "1990-04-17",
        "mobile": "9876543210",
        "language": "en",
        "loans": [
            {
                "account_number": "123456784821",
                "principal_paise": 10_000_000,
                "emi_paise": 452_350,
                "tenure_months": 24,
                "start_date": "2026-09-02",
                "emis": [
                    {"seq": 1, "due_date": "2026-10-02", "amount_paise": 452_350},
                    {"seq": 2, "due_date": "2026-11-02", "amount_paise": 452_350},
                    {"seq": 3, "due_date": "2026-12-02", "amount_paise": 452_350},
                    {"seq": 4, "due_date": "2027-01-02", "amount_paise": 452_350},
                ],
                "payments": [
                    {
                        "amount_paise": 452_350,
                        "utr": "HDFC000012345678",
                        "received_at": "2026-10-01T12:00:00+05:30",
                    },
                    {
                        "amount_paise": 452_350,
                        "utr": "HDFC000012399999",
                        "received_at": "2026-11-02T09:00:00+05:30",
                    },
                ],
            }
        ],
        "contact_attempts": [{"attempted_at": "2026-12-14T09:05:00+05:30", "connected": False}],
        "dnc": False,
    }
    payload.update(overrides)
    return payload
