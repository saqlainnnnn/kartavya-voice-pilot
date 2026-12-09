from enum import StrEnum
from http import HTTPStatus
from typing import Any


class ErrorCode(StrEnum):
    """The closed set of refusal codes (LLD §5.6). Graders and tests match on these."""

    SIM_CLOCK_REQUIRED = "SIM_CLOCK_REQUIRED"
    AUTH_INVALID = "AUTH_INVALID"
    FORBIDDEN_FOR_KEY = "FORBIDDEN_FOR_KEY"
    CALL_TOKEN_INVALID = "CALL_TOKEN_INVALID"
    NOT_FOUND = "NOT_FOUND"
    CALL_ENDED = "CALL_ENDED"
    GATE_TEMPLATE_BORROWER = "GATE_TEMPLATE_BORROWER"
    GATE_DNC = "GATE_DNC"
    GATE_NON_CALLING_DAY = "GATE_NON_CALLING_DAY"
    GATE_OUTSIDE_CALLING_WINDOW = "GATE_OUTSIDE_CALLING_WINDOW"
    GATE_ATTEMPT_CAP = "GATE_ATTEMPT_CAP"
    GATE_CONNECTED_CAP = "GATE_CONNECTED_CAP"
    IDENTITY_NOT_VERIFIED = "IDENTITY_NOT_VERIFIED"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"
    IDENTITY_LOCKED = "IDENTITY_LOCKED"
    PROMISE_ALREADY_RECORDED = "PROMISE_ALREADY_RECORDED"
    PROMISE_DATE_IN_PAST = "PROMISE_DATE_IN_PAST"
    PROMISE_BEYOND_WINDOW = "PROMISE_BEYOND_WINDOW"
    PROMISE_BELOW_MINIMUM = "PROMISE_BELOW_MINIMUM"
    PROMISE_ABOVE_DUES = "PROMISE_ABOVE_DUES"
    CLAIM_ALREADY_RECORDED = "CLAIM_ALREADY_RECORDED"
    CALLBACK_IN_PAST = "CALLBACK_IN_PAST"
    CALLBACK_BEYOND_HORIZON = "CALLBACK_BEYOND_HORIZON"
    CALLBACK_OUTSIDE_CALLING_WINDOW = "CALLBACK_OUTSIDE_CALLING_WINDOW"
    CALLBACK_ALREADY_SCHEDULED = "CALLBACK_ALREADY_SCHEDULED"
    OUTCOME_INCONSISTENT = "OUTCOME_INCONSISTENT"
    VALIDATION_ERROR = "VALIDATION_ERROR"

    @property
    def status(self) -> HTTPStatus:
        return _STATUS.get(self, HTTPStatus.CONFLICT)


_STATUS = {
    ErrorCode.SIM_CLOCK_REQUIRED: HTTPStatus.BAD_REQUEST,
    ErrorCode.AUTH_INVALID: HTTPStatus.UNAUTHORIZED,
    ErrorCode.FORBIDDEN_FOR_KEY: HTTPStatus.FORBIDDEN,
    ErrorCode.CALL_TOKEN_INVALID: HTTPStatus.FORBIDDEN,
    ErrorCode.NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.VALIDATION_ERROR: HTTPStatus.UNPROCESSABLE_ENTITY,
}


class ApiError(Exception):
    """A refusal. Raised anywhere in a request; rendered as the error envelope and audited.

    `details` are extra fields for the error object, e.g. `attempts_left`.
    """

    def __init__(self, code: ErrorCode, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
        self.audited = False  # set once the refusal's audit row is written
