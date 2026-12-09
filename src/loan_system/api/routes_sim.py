"""Simulation Mode routes (runner key). Not mounted at all outside Simulation Mode (LLD §5.2)."""

import uuid

from fastapi import APIRouter

from loan_system.api.context import RunnerAccess
from loan_system.api.envelope import ok
from loan_system.api.errors import ApiError, ErrorCode
from loan_system.service import clone as clone_service
from loan_system.service import templates

router = APIRouter(prefix="/sim")


@router.post("/templates", status_code=201)
def create_template(body: templates.NewTemplate, ctx: RunnerAccess) -> dict:
    with ctx.unit_of_work(request=body.model_dump(mode="json")) as uow:
        borrower_id = templates.create_template(uow.session, body)
        result = {"borrower_id": str(borrower_id)}
        uow.done(result, borrower_id=borrower_id)
    return ok(result)


@router.post("/templates/{template_id}/clone", status_code=201)
def clone_template(template_id: uuid.UUID, ctx: RunnerAccess) -> dict:
    with ctx.unit_of_work() as uow:
        try:
            clone_id = clone_service.clone_template(uow.session, template_id)
        except clone_service.TemplateNotFound:
            raise ApiError(ErrorCode.NOT_FOUND, "No template Borrower with that id.") from None
        result = {"borrower_id": str(clone_id)}
        uow.done(result, borrower_id=clone_id)
    return ok(result)


@router.get("/borrowers/{borrower_id}")
def get_borrower(borrower_id: uuid.UUID, ctx: RunnerAccess) -> dict:
    with ctx.unit_of_work() as uow:
        view = templates.view_borrower(uow.session, borrower_id)
        if view is None:
            raise ApiError(ErrorCode.NOT_FOUND, "No Borrower with that id.")
        uow.done({"borrower_id": str(borrower_id)}, borrower_id=borrower_id)
    return ok(view.model_dump(mode="json"))
