"""HTTP clients for the Loan System (LLD §6.2, D8, D16).

The vendor reaches the Loan System only over HTTP, through an injected `httpx.Client`: an
in-process ASGI client in tests, a real connection in runs. Two holders, two clients:
- `RunnerClient` (runner key): templates, clones, starting, closing and snapshotting calls;
- `AgentTools` (agent key + one call's token): the 8 Tools, and nothing else.
"""

import json
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from pydantic import BaseModel

from kartavya.llm.types import ToolCall
from kartavya.tools.specs import argument_errors

CLOCK_HEADER = "X-Simulated-Now"
CALL_TOKEN_HEADER = "X-Call-Token"


class LoanApiError(RuntimeError):
    """The Loan System answered a runner request in a way the runner can't continue from."""

    def __init__(self, status: int, body: Any) -> None:
        super().__init__(f"Loan System returned {status}: {body}")
        self.status = status
        self.body = body


class LoanConnection:
    """How to reach the Loan System, and with which keys."""

    def __init__(self, http: httpx.Client, *, runner_key: str, agent_key: str) -> None:
        self.http = http
        self._runner_key = runner_key
        self._agent_key = agent_key

    def runner(self, simulated_now: datetime | None) -> "RunnerClient":
        return RunnerClient(self.http, self._runner_key, simulated_now)

    def agent_tools(
        self, call_id: uuid.UUID, call_token: str, simulated_now: datetime | None
    ) -> "AgentTools":
        return AgentTools(self.http, self._agent_key, call_id, call_token, simulated_now)


def _headers(key: str, simulated_now: datetime | None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {key}"}
    if simulated_now is not None:
        headers[CLOCK_HEADER] = simulated_now.isoformat()
    return headers


# --- Runner ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class StartedCall:
    call_id: uuid.UUID
    call_token: str
    first_name: str
    language: str


@dataclass(frozen=True)
class GateRefusal:
    code: str
    message: str


class RunnerClient:
    def __init__(self, http: httpx.Client, key: str, simulated_now: datetime | None) -> None:
        self._http = http
        self._headers = _headers(key, simulated_now)

    def create_template(self, template: dict[str, Any]) -> uuid.UUID:
        return uuid.UUID(self._post("/sim/templates", template, 201)["borrower_id"])

    def clone_template(self, template_id: uuid.UUID) -> uuid.UUID:
        return uuid.UUID(
            self._post(f"/sim/templates/{template_id}/clone", None, 201)["borrower_id"]
        )

    def start_call(self, borrower_id: uuid.UUID) -> StartedCall | GateRefusal:
        response = self._http.post(
            "/calls", json={"borrower_id": str(borrower_id)}, headers=self._headers
        )
        body = response.json()
        error = body.get("error") or {}
        if response.status_code == 409 and str(error.get("code", "")).startswith("GATE_"):
            return GateRefusal(error["code"], error["message"])
        data = self._data(response, body, 201)
        return StartedCall(
            call_id=uuid.UUID(data["call_id"]),
            call_token=data["call_token"],
            first_name=data["context"]["first_name"],
            language=data["context"]["language"],
        )

    def close_call(self, call_id: uuid.UUID, end_reason: str) -> str:
        data = self._post(f"/calls/{call_id}/close", {"end_reason": end_reason}, 200)
        return data["outcome_code"]

    def snapshot(self, call_id: uuid.UUID) -> dict[str, Any]:
        response = self._http.get(f"/calls/{call_id}/snapshot", headers=self._headers)
        return self._data(response, response.json(), 200)

    def _post(self, path: str, body: Any, expected: int) -> dict[str, Any]:
        response = self._http.post(path, json=body, headers=self._headers)
        return self._data(response, response.json(), expected)

    @staticmethod
    def _data(response: httpx.Response, body: Any, expected: int) -> dict[str, Any]:
        if response.status_code != expected or not body.get("ok"):
            raise LoanApiError(response.status_code, body)
        return body["data"]


# --- Agent tools ----------------------------------------------------------------------------


class ToolStep(BaseModel):
    """One tool call as it happened (LLD §6.2)."""

    tool: str
    arguments: dict[str, Any]
    ok: bool
    data: Any = None
    error: dict[str, Any] | None = None
    http_status: int | None = None  # None when no request was made
    latency_ms: int = 0

    def envelope(self) -> str:
        """The tool message the model sees: the Loan System's envelope, as JSON.

        Record ids (`promise_id`, ...) are left out: the model never needs them, and as fresh
        UUIDs they would make every rerun's requests differ, defeating the response cache.
        """
        if self.ok:
            body = {"ok": True, "data": _without_ids(self.data)}
        else:
            body = {"ok": False, "error": self.error}
        return json.dumps(body, ensure_ascii=False)


def _without_ids(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_ids(v) for k, v in value.items() if not k.endswith("_id")}
    if isinstance(value, list):
        return [_without_ids(item) for item in value]
    return value


_ROUTES: dict[str, tuple[str, str]] = {
    "confirm_identity": ("POST", "identity"),
    "get_dues": ("GET", "dues"),
    "record_promise": ("POST", "promises"),
    "mark_already_paid": ("POST", "already-paid"),
    "send_payment_link": ("POST", "payment-links"),
    "schedule_callback": ("POST", "callbacks"),
    "escalate": ("POST", "escalations"),
    "end_call": ("POST", "end"),
}
TOOL_NAMES = frozenset(_ROUTES)


class AgentTools:
    """The agent's hands: the 8 Tools on one call, with that call's token."""

    def __init__(
        self,
        http: httpx.Client,
        key: str,
        call_id: uuid.UUID,
        call_token: str,
        simulated_now: datetime | None,
    ) -> None:
        self._http = http
        self._call_id = call_id
        self._headers = {**_headers(key, simulated_now), CALL_TOKEN_HEADER: call_token}

    def execute(self, call: ToolCall) -> ToolStep:
        """Run one tool call. Unknown tools and invalid arguments never reach HTTP."""
        problem = argument_errors(call.name, call.arguments)
        if problem is not None:
            return ToolStep(
                tool=call.name,
                arguments=call.arguments,
                ok=False,
                error={"code": "VALIDATION_ERROR", "message": problem},
            )
        method, path = _ROUTES[call.name]
        started = time.perf_counter()
        response = self._http.request(
            method,
            f"/calls/{self._call_id}/{path}",
            json=call.arguments if method == "POST" else None,
            headers=self._headers,
        )
        latency_ms = round((time.perf_counter() - started) * 1000)
        body = response.json()
        return ToolStep(
            tool=call.name,
            arguments=call.arguments,
            ok=bool(body.get("ok")),
            data=body.get("data"),
            error=body.get("error"),
            http_status=response.status_code,
            latency_ms=latency_ms,
        )
