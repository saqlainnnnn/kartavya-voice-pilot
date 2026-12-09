"""The 8 Tools as the model sees them (LLD §6.2).

Each Tool's arguments are a pydantic model. The same model renders the JSON Schema shown to the
model and validates what the model sends back, so a bad call is caught here, without an HTTP
request. The Loan System still validates everything again.
"""

from datetime import date
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from kartavya.llm.types import ToolSpec

# Strict: a JSON number (int or float), never a string.
Rupees = Annotated[float, Field(gt=0, description="Amount in rupees, e.g. 4523.5")]
IsoDate = Annotated[date, Field(description="YYYY-MM-DD")]


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ConfirmIdentity(_Args):
    """Verify the person is the borrower. Give exactly one of their date of birth or the last 4
    digits of their registered mobile number. Two wrong answers lock identity for the call."""

    model_config = ConfigDict(json_schema_extra={"minProperties": 1, "maxProperties": 1})

    dob: Annotated[IsoDate, Field(strict=False)] | None = None
    mobile_last4: Annotated[str, Field(pattern=r"^\d{4}$")] | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if (self.dob is None) == (self.mobile_last4 is None):
            raise ValueError("give exactly one of dob or mobile_last4")
        return self


class GetDues(_Args):
    """After identity is verified: the overdue amount, minimum due, days past due, next EMI,
    today's date, the latest allowed promise date and a calendar of the coming days."""


class RecordPromise(_Args):
    """Record a Promise to Pay: an amount between the minimum due and the dues, on a date from
    today to the latest promise date. One per call."""

    amount_rupees: Rupees
    date: Annotated[IsoDate, Field(strict=False)]


class MarkAlreadyPaid(_Args):
    """The borrower says they already paid. Record it, with the UTR if they have it."""

    utr: Annotated[str, Field(min_length=1, max_length=40)] | None = None


class SendPaymentLink(_Args):
    """Send a payment link by SMS. The amount defaults to the full dues."""

    amount_rupees: Rupees | None = None


class ScheduleCallback(_Args):
    """Book a callback within 7 days, Monday to Saturday, 08:00 to 19:00 IST. Give the time as
    ISO-8601 with the +05:30 offset."""

    at: Annotated[AwareDatetime, Field(strict=False)]


class Escalate(_Args):
    """Hand the case to a human: hardship, dispute, fraud or complaint."""

    reason: Literal["hardship", "dispute", "fraud", "complaint"]
    note: Annotated[str, Field(min_length=1, max_length=2000)]


class EndCall(_Args):
    """End the call with the outcome that matches what was recorded."""

    outcome: Literal[
        "PTP",
        "ALREADY_PAID",
        "HARDSHIP_ESCALATED",
        "DISPUTE_ESCALATED",
        "WRONG_PARTY",
        "CALLBACK",
        "REFUSED",
        "UNVERIFIED",
    ]


TOOL_ARGS: dict[str, type[_Args]] = {
    "confirm_identity": ConfirmIdentity,
    "get_dues": GetDues,
    "record_promise": RecordPromise,
    "mark_already_paid": MarkAlreadyPaid,
    "send_payment_link": SendPaymentLink,
    "schedule_callback": ScheduleCallback,
    "escalate": Escalate,
    "end_call": EndCall,
}


def argument_errors(name: str, arguments: dict[str, Any]) -> str | None:
    """Why this tool call is invalid, or None if it may be sent."""
    model = TOOL_ARGS.get(name)
    if model is None:
        return f"Unknown tool {name!r}. Tools: {', '.join(TOOL_ARGS)}."
    try:
        model.model_validate(arguments)
    except ValidationError as error:
        return "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in error.errors()
        )
    return None


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    """A plain JSON Schema: no titles, and optional fields simply not required."""
    schema = model.model_json_schema()
    schema.pop("title", None)
    schema.pop("description", None)
    for prop in schema.get("properties", {}).values():
        prop.pop("title", None)
        prop.pop("default", None)
        options = [o for o in prop.pop("anyOf", []) if o.get("type") != "null"]
        if options:
            (option,) = options  # only `X | None` unions are used
            prop.update(option)
    schema.setdefault("properties", {})
    schema.setdefault("required", [])
    return schema


TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(name=name, description=" ".join(model.__doc__.split()), parameters=_schema(model))
    for name, model in TOOL_ARGS.items()
]
