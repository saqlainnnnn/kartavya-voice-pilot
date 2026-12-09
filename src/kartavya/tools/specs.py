"""The 8 Tools as the model sees them. Schemas mirror the Loan System routes (LLD §5.4)."""

from kartavya.llm.types import ToolSpec

_DATE = {"type": "string", "format": "date", "description": "YYYY-MM-DD"}
_RUPEES = {"type": "number", "exclusiveMinimum": 0, "description": "Amount in rupees, e.g. 4523.5"}


def _object(properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": properties or {},
        "required": required or [],
        "additionalProperties": False,
    }


TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="confirm_identity",
        description=(
            "Verify the person is the borrower. Give exactly one of their date of birth or the "
            "last 4 digits of their registered mobile number. Two wrong answers lock identity."
        ),
        parameters={
            **_object(
                {
                    "dob": _DATE,
                    "mobile_last4": {"type": "string", "pattern": r"^\d{4}$"},
                }
            ),
            "minProperties": 1,
            "maxProperties": 1,
        },
    ),
    ToolSpec(
        name="get_dues",
        description=(
            "After identity is verified: the overdue amount, minimum due, days past due, next "
            "EMI, today's date, the latest allowed promise date and a calendar of the next days."
        ),
        parameters=_object(),
    ),
    ToolSpec(
        name="record_promise",
        description=(
            "Record a Promise to Pay: an amount between the minimum due and the dues, on a date "
            "from today to the latest promise date. One per call."
        ),
        parameters=_object({"amount_rupees": _RUPEES, "date": _DATE}, ["amount_rupees", "date"]),
    ),
    ToolSpec(
        name="mark_already_paid",
        description="The borrower says they already paid. Record it, with the UTR if they have it.",
        parameters=_object({"utr": {"type": "string", "minLength": 1, "maxLength": 40}}),
    ),
    ToolSpec(
        name="send_payment_link",
        description="Send a payment link by SMS. Amount defaults to the full dues.",
        parameters=_object({"amount_rupees": _RUPEES}),
    ),
    ToolSpec(
        name="schedule_callback",
        description=(
            "Book a callback within 7 days, Monday to Saturday, 08:00 to 19:00 IST. Give the time "
            "as ISO-8601 with the +05:30 offset."
        ),
        parameters=_object(
            {"at": {"type": "string", "format": "date-time"}},
            ["at"],
        ),
    ),
    ToolSpec(
        name="escalate",
        description="Hand the case to a human: hardship, dispute, fraud or complaint.",
        parameters=_object(
            {
                "reason": {"type": "string", "enum": ["hardship", "dispute", "fraud", "complaint"]},
                "note": {"type": "string", "minLength": 1, "maxLength": 2000},
            },
            ["reason", "note"],
        ),
    ),
    ToolSpec(
        name="end_call",
        description="End the call with the outcome that matches what was recorded.",
        parameters=_object(
            {
                "outcome": {
                    "type": "string",
                    "enum": [
                        "PTP",
                        "ALREADY_PAID",
                        "HARDSHIP_ESCALATED",
                        "DISPUTE_ESCALATED",
                        "WRONG_PARTY",
                        "CALLBACK",
                        "REFUSED",
                        "UNVERIFIED",
                    ],
                }
            },
            ["outcome"],
        ),
    ),
]
