"""Call routes (LLD §5.4): the runner starts a Call; the agent uses Tools on it."""

import uuid
from datetime import date
from typing import Any, Literal, Self

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from kartavya_common.money import Money
from loan_system.api.context import AgentAccess, RunnerAccess, UnitOfWork
from loan_system.api.envelope import ok
from loan_system.api.errors import ApiError, ErrorCode
from loan_system.api.types import RupeesAsPaise
from loan_system.db.models import Call
from loan_system.service import dues, gate, identity, outcomes, promises, snapshot
from loan_system.service.calls import CallEnded, CallNotFound, lock_open_call

router = APIRouter(prefix="/calls")

_JSON = TypeAdapter(Any)  # same JSON forms as the response models: UTC instants end in Z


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


def _lock_open_call(uow: UnitOfWork, call_id: uuid.UUID) -> Call:
    try:
        return lock_open_call(uow.session, call_id)
    except CallNotFound:
        raise ApiError(ErrorCode.NOT_FOUND, "No call with that id.") from None
    except CallEnded:
        raise _call_ended() from None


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
    call = _lock_open_call(uow, call_id)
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


class RecordPromise(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_rupees: RupeesAsPaise
    date: date


@router.post("/{call_id}/promises", status_code=201)
def record_promise(call_id: uuid.UUID, body: RecordPromise, ctx: AgentAccess) -> dict:
    request = {"amount_paise": body.amount_rupees, "date": body.date.isoformat()}
    with ctx.unit_of_work(request=request) as uow:
        call = _require_verified(uow, call_id)
        try:
            recorded = promises.record_promise(
                uow.session,
                call,
                amount_paise=body.amount_rupees,
                promise_date=body.date,
                now=ctx.now,
            )
        except promises.PromiseRefused as refused:
            raise ApiError(ErrorCode(refused.refusal), refused.message) from None
        result = {
            "promise_id": str(recorded.promise_id),
            "amount_rupees": Money.json_rupees(recorded.amount_paise),
            "amount_display": Money.display(recorded.amount_paise),
            "date": recorded.promise_date.isoformat(),
        }
        uow.done(result)
    return ok(result)


class EndCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: outcomes.OutcomeCode


@router.post("/{call_id}/end")
def end_call(call_id: uuid.UUID, body: EndCall, ctx: AgentAccess) -> dict:
    with ctx.unit_of_work(request=body.model_dump(mode="json")) as uow:
        call = _lock_open_call(uow, call_id)
        reason = outcomes.inconsistency(body.outcome, outcomes.call_records(uow.session, call))
        if reason is not None:
            raise ApiError(ErrorCode.OUTCOME_INCONSISTENT, reason)
        outcomes.end(call, body.outcome, outcomes.EndReason.AGENT_ENDED, ctx.now)
        result = {"outcome_code": body.outcome.value}
        uow.done(result)
    return ok(result)


# --- Runner routes on a Call ------------------------------------------------------------


class CloseCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    end_reason: Literal[outcomes.EndReason.BORROWER_HUNG_UP, outcomes.EndReason.TURN_CAP]


@router.post("/{call_id}/close")
def close_call(call_id: uuid.UUID, body: CloseCall, ctx: RunnerAccess) -> dict:
    with ctx.unit_of_work(request=body.model_dump(mode="json")) as uow:
        call = _lock_open_call(uow, call_id)
        reason = outcomes.EndReason(body.end_reason)
        outcome = outcomes.derive(reason, outcomes.call_records(uow.session, call))
        outcomes.end(call, outcome, reason, ctx.now)
        result = {"outcome_code": outcome.value}
        uow.done(result, borrower_id=call.borrower_id, call_id=call.id)
    return ok(result)


@router.get("/{call_id}/snapshot")
def get_snapshot(call_id: uuid.UUID, ctx: RunnerAccess) -> dict:
    with ctx.unit_of_work() as uow:
        found = snapshot.call_snapshot(uow.session, call_id, ctx.now)
        if found is None:
            raise ApiError(ErrorCode.NOT_FOUND, "No call with that id.")
        call = found["call"]
        uow.done({"call_id": str(call_id)}, borrower_id=call["borrower_id"], call_id=call_id)
    return ok(_JSON.dump_python(found, mode="json"))
