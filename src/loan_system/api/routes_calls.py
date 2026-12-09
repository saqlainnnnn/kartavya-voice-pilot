"""Call routes. The runner starts a Call here (LLD §5.4); tool routes join in later tickets."""

import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from loan_system.api.context import RunnerAccess
from loan_system.api.envelope import ok
from loan_system.api.errors import ApiError, ErrorCode
from loan_system.service import gate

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
