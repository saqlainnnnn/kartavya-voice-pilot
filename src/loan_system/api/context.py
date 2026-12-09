"""Per-request context: who is calling, what time it is, and the audit trail for the request.

Every API request except /health ends in exactly one audit row:
- allowed requests write it inside their unit of work, in the same transaction as the effect;
- refused requests (any ApiError or validation error) write it from the exception handlers.
"""

import hmac
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, NoReturn

import structlog
from fastapi import Depends, Request
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from loan_system.api.errors import ApiError, ErrorCode
from loan_system.db.models import Call
from loan_system.service.audit import Actor, AuditRecord, write_audit
from loan_system.service.gate import hash_token
from loan_system.settings import LoanSettings

log = structlog.get_logger("loan_system.api")

CLOCK_HEADER = "X-Simulated-Now"
CALL_TOKEN_HEADER = "X-Call-Token"


@dataclass
class AuditDraft:
    """What is known about a request so far; completed into an AuditRecord when it ends."""

    actor: Actor
    action: str
    simulated_now: datetime | None = None
    request: dict[str, Any] | None = None
    borrower_id: uuid.UUID | None = None
    call_id: uuid.UUID | None = None


@dataclass
class RequestContext:
    request: Request
    engine: Engine
    actor: Actor
    now: datetime  # aware, UTC: Simulated Now in Simulation Mode, else the real clock
    draft: AuditDraft

    @contextmanager
    def unit_of_work(self, request: dict[str, Any] | None = None) -> Iterator["UnitOfWork"]:
        if request is not None:
            self.draft.request = {**(self.draft.request or {}), **request}
        uow = UnitOfWork(Session(self.engine))
        try:
            yield uow
        except ApiError as refusal:
            if refusal is not uow.kept_refusal:
                uow.session.rollback()
                self._note_ids(uow)
                raise
            # A refusal whose effect stands (e.g. a counted identity failure): commit the
            # effect and its refused audit row together.
            self._note_ids(uow)
            record = complete(
                self.draft,
                decision="refused",
                error_code=refusal.code,
                result={"message": refusal.message, **refusal.details},
            )
            write_audit(uow.session, record)
            uow.session.commit()
            emit(record)
            refusal.audited = True
            raise
        except BaseException:
            uow.session.rollback()
            self._note_ids(uow)
            raise
        else:
            record = complete(self.draft, decision="allowed", result=uow.result)
            record.borrower_id = uow.borrower_id or record.borrower_id
            record.call_id = uow.call_id or record.call_id
            write_audit(uow.session, record)
            uow.session.commit()
            emit(record)
        finally:
            uow.session.close()

    def _note_ids(self, uow: "UnitOfWork") -> None:
        self.draft.borrower_id = self.draft.borrower_id or uow.borrower_id
        self.draft.call_id = self.draft.call_id or uow.call_id


@dataclass
class UnitOfWork:
    session: Session
    result: dict[str, Any] | None = None
    borrower_id: uuid.UUID | None = None
    call_id: uuid.UUID | None = None
    kept_refusal: ApiError | None = None

    def refuse_keeping_effects(self, error: ApiError) -> NoReturn:
        """Refuse the request but commit what it changed, with the refused audit row."""
        self.kept_refusal = error
        raise error

    def done(
        self,
        result: dict[str, Any],
        *,
        borrower_id: uuid.UUID | None = None,
        call_id: uuid.UUID | None = None,
    ) -> None:
        self.result = result
        self.borrower_id = borrower_id
        self.call_id = call_id


def complete(
    draft: AuditDraft,
    *,
    decision: str,
    result: dict[str, Any] | None = None,
    error_code: str | None = None,
) -> AuditRecord:
    return AuditRecord(
        actor=draft.actor,
        action=draft.action,
        decision=decision,  # type: ignore[arg-type]
        simulated_now=draft.simulated_now,
        call_id=draft.call_id,
        borrower_id=draft.borrower_id,
        error_code=error_code,
        request=draft.request or {},
        result=result or {},
    )


def emit(record: AuditRecord) -> None:
    """One log line per request; the logging pipeline redacts it."""
    log.info(
        record.action,
        actor=record.actor,
        decision=record.decision,
        error_code=record.error_code,
        request=record.request,
        result=record.result,
    )


def record_refusal(request: Request, code: ErrorCode, message: str) -> None:
    draft: AuditDraft = getattr(request.state, "audit_draft", None) or AuditDraft(
        actor="unauthenticated", action=_action_name(request)
    )
    record = complete(draft, decision="refused", error_code=code, result={"message": message})
    with Session(request.app.state.engine) as session:
        write_audit(session, record)
        session.commit()
    emit(record)


def _action_name(request: Request) -> str:
    endpoint = request.scope.get("endpoint")
    return getattr(endpoint, "__name__", request.url.path)


def _bearer_token(request: Request) -> str | None:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return token if scheme == "Bearer" and token else None


def _matches(token: str, key: str) -> bool:
    return hmac.compare_digest(token.encode(), key.encode())


def _clock(request: Request, settings: LoanSettings) -> tuple[datetime, datetime | None]:
    """(now, simulated_now). Outside Simulation Mode the header is ignored."""
    if not settings.loan_simulation_mode:
        return datetime.now(UTC), None
    raw = request.headers.get(CLOCK_HEADER, "")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        parsed = None
    if parsed is None or parsed.tzinfo is None:
        raise ApiError(
            ErrorCode.SIM_CLOCK_REQUIRED,
            f"{CLOCK_HEADER} must be an ISO-8601 time with an offset, "
            "e.g. 2026-12-14T10:30:00+05:30",
        )
    now = parsed.astimezone(UTC)
    return now, now


def _authenticate(request: Request, required: Actor) -> AuditDraft:
    """Start the request's audit draft and admit only the `required` key."""
    settings: LoanSettings = request.app.state.settings
    draft = AuditDraft(
        actor="unauthenticated", action=_action_name(request), request=dict(request.path_params)
    )
    request.state.audit_draft = draft

    keys = {
        "runner": settings.loan_runner_key.get_secret_value(),
        "agent": settings.loan_agent_key.get_secret_value(),
    }
    token = _bearer_token(request)
    holder = next(
        (actor for actor, key in keys.items() if token is not None and _matches(token, key)),
        None,
    )
    if holder is None:
        raise ApiError(ErrorCode.AUTH_INVALID, "Missing or invalid API key.")
    draft.actor = holder
    if holder != required:
        raise ApiError(ErrorCode.FORBIDDEN_FOR_KEY, "This key may not use this route.")
    return draft


def _context(request: Request, draft: AuditDraft) -> RequestContext:
    now, simulated_now = _clock(request, request.app.state.settings)
    draft.simulated_now = simulated_now
    return RequestContext(
        request=request, engine=request.app.state.engine, actor=draft.actor, now=now, draft=draft
    )


def runner_access(request: Request) -> RequestContext:
    """Dependency for runner-only routes: runner key, then the clock."""
    return _context(request, _authenticate(request, "runner"))


RunnerAccess = Annotated[RequestContext, Depends(runner_access)]
"""A route parameter that admits only the runner key, with the request's clock resolved."""


def agent_access(request: Request, call_id: uuid.UUID) -> RequestContext:
    """Dependency for tool routes: agent key, this call's token, an open call, then the clock.

    An unknown call and a wrong token get the same answer, so ids can't be probed.
    """
    draft = _authenticate(request, "agent")
    token = request.headers.get(CALL_TOKEN_HEADER, "")
    with Session(request.app.state.engine) as session:
        call = session.get(Call, call_id)
    if call is None or not hmac.compare_digest(hash_token(token), call.token_hash):
        raise ApiError(ErrorCode.CALL_TOKEN_INVALID, "The call token does not open this call.")
    draft.call_id, draft.borrower_id = call.id, call.borrower_id
    if call.status != "open":
        raise ApiError(ErrorCode.CALL_ENDED, "This call has ended.")
    return _context(request, draft)


AgentAccess = Annotated[RequestContext, Depends(agent_access)]
"""A route parameter that admits only the agent key holding this call's token."""
