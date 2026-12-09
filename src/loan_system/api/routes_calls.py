"""Call routes (LLD §5.4): the runner starts a Call; the agent uses Tools on it."""

import uuid
from datetime import date
from typing import Self

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, model_validator

from loan_system.api.context import AgentAccess, RunnerAccess, UnitOfWork
from loan_system.api.envelope import ok
from loan_system.api.errors import ApiError, ErrorCode
from loan_system.db.models import Call
from loan_system.service import dues, gate, identity
from loan_system.service.calls import CallEnded, lock_open_call

router = APIRouter(prefix="/calls")


class StartCall(BaseModel):
    borrower_id: uuid.UUID


@router.post("", status_code=201)
def start_call(body: StartCall, ctx: RunnerAccess) -> dict:
    with ctx.unit_of_work(request=body.model_dump(mode="json")) as uow:
        uow.borrower_id = body.borrower_id
        try:
            started = gate.start_call(
                uow.session,
                body.borrower_id,
                now=ctx.now,
                simulated_now=ctx.draft.simulated_now,
            )
        except gate.BorrowerNotFound:
            raise ApiError(ErrorCode.NOT_FOUND, "No Borrower with that id.") from None
        except gate.GateRefused as refused:
            raise ApiError(ErrorCode(refused.refusal), refused.message) from None
        result = {
            "call_id": str(started.call_id),
            "call_token": started.call_token,
            "context": {"first_name": started.first_name, "language": started.language},
        }
        uow.done(result, borrower_id=body.borrower_id, call_id=started.call_id)
    return ok(result)


# --- Tools (agent key + call token) -----------------------------------------------------


def _call_ended() -> ApiError:
    return ApiError(ErrorCode.CALL_ENDED, "This call has ended.")


class ConfirmIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dob: date | None = None
    mobile_last4: str | None = Field(default=None, pattern=r"^\d{4}$")

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if (self.dob is None) == (self.mobile_last4 is None):
            raise ValueError("give exactly one of dob or mobile_last4")
        return self


@router.post("/{call_id}/identity")
def confirm_identity(call_id: uuid.UUID, body: ConfirmIdentity, ctx: AgentAccess) -> dict:
    with ctx.unit_of_work(request=body.model_dump(mode="json", exclude_none=True)) as uow:
        try:
            outcome = identity.confirm_identity(
                uow.session, call_id, dob=body.dob, mobile_last4=body.mobile_last4
            )
        except CallEnded:
            raise _call_ended() from None
        _refuse_unless_verified(uow, outcome)
        result = {"verified": True}
        uow.done(result)
    return ok(result)


def _refuse_unless_verified(uow: UnitOfWork, outcome: identity.IdentityResult) -> None:
    if outcome.status == identity.IdentityStatus.LOCKED:
        uow.refuse_keeping_effects(
            ApiError(
                ErrorCode.IDENTITY_LOCKED,
                "Identity is locked for this call after two failed attempts.",
            )
        )
    if outcome.status == identity.IdentityStatus.UNVERIFIED:
        uow.refuse_keeping_effects(
            ApiError(
                ErrorCode.IDENTITY_MISMATCH,
                "That detail does not match our records.",
                attempts_left=outcome.attempts_left,
            )
        )


def _require_verified(uow: UnitOfWork, call_id: uuid.UUID) -> Call:
    try:
        call = lock_open_call(uow.session, call_id)
    except CallEnded:
        raise _call_ended() from None
    if not identity.is_verified(call):
        raise ApiError(
            ErrorCode.IDENTITY_NOT_VERIFIED, "Confirm the borrower's identity before this tool."
        )
    return call


@router.get("/{call_id}/dues")
def get_dues(call_id: uuid.UUID, ctx: AgentAccess) -> dict:
    with ctx.unit_of_work() as uow:
        call = _require_verified(uow, call_id)
        result = dues.dues_for_borrower(uow.session, call.borrower_id, ctx.now).tool_result()
        uow.done(result)
    return ok(result)
