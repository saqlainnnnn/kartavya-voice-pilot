from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, TextIO

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine

from loan_system.api import routes_calls, routes_sim
from loan_system.api.context import record_refusal
from loan_system.api.envelope import ok
from loan_system.api.errors import ApiError, ErrorCode
from loan_system.logging import configure_logging
from loan_system.redaction import redact
from loan_system.settings import LoanSettings


def _error(code: ErrorCode, message: str, **extra: Any) -> JSONResponse:
    return JSONResponse(
        status_code=code.status,
        content={"ok": False, "error": {"code": code, "message": message, **extra}},
    )


def create_app(settings: LoanSettings, *, log_stream: TextIO | None = None) -> FastAPI:
    configure_logging(log_stream)
    engine = create_engine(settings.loan_database_url, pool_pre_ping=True)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(title="Kartavya Finance Loan System", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine

    @app.exception_handler(ApiError)
    def api_error(request: Request, exc: ApiError) -> JSONResponse:
        if not exc.audited:
            record_refusal(request, exc.code, exc.message)
        return _error(exc.code, exc.message, **exc.details)

    @app.exception_handler(RequestValidationError)
    def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        draft = getattr(request.state, "audit_draft", None)
        if draft is not None and isinstance(exc.body, dict):
            draft.request = {**(draft.request or {}), **redact(exc.body, untrusted=True)}
        message = "The request is not valid."
        record_refusal(request, ErrorCode.VALIDATION_ERROR, message)
        details = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return _error(ErrorCode.VALIDATION_ERROR, message, details=details)

    @app.get("/health")
    def health() -> dict:
        return ok({"status": "up"})

    app.include_router(routes_calls.router)
    if settings.loan_simulation_mode:
        app.include_router(routes_sim.router)

    return app
