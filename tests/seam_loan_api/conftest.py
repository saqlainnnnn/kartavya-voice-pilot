"""Fixtures for the Loan System HTTP API seam: an in-process client against the test database."""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from loan_system.app import create_app
from loan_system.settings import LoanSettings

AGENT_KEY = "agent-key-for-tests-0123456789"
RUNNER_KEY = "runner-key-for-tests-0123456789"
SIM_NOW = "2026-12-14T10:30:00+05:30"  # a Monday, inside the Calling Window


def runner_headers(now: str | None = SIM_NOW) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {RUNNER_KEY}"}
    if now is not None:
        headers["X-Simulated-Now"] = now
    return headers


def agent_headers(now: str | None = SIM_NOW) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {AGENT_KEY}"}
    if now is not None:
        headers["X-Simulated-Now"] = now
    return headers


def template_payload(**overrides: Any) -> dict[str, Any]:
    """A template Borrower 12 DPD on one Loan, with history and no DNC entry."""
    payload: dict[str, Any] = {
        "first_name": "Rahul",
        "last_name": "Verma",
        "dob": "1990-04-17",
        "mobile": "9876543210",
        "language": "en",
        "loans": [
            {
                "account_number": "123456784821",
                "principal_paise": 10_000_000,
                "emi_paise": 452_350,
                "tenure_months": 24,
                "start_date": "2026-09-02",
                "emis": [
                    {"seq": 1, "due_date": "2026-10-02", "amount_paise": 452_350},
                    {"seq": 2, "due_date": "2026-11-02", "amount_paise": 452_350},
                    {"seq": 3, "due_date": "2026-12-02", "amount_paise": 452_350},
                    {"seq": 4, "due_date": "2027-01-02", "amount_paise": 452_350},
                ],
                "payments": [
                    {
                        "amount_paise": 452_350,
                        "utr": "HDFC000012345678",
                        "received_at": "2026-10-01T12:00:00+05:30",
                    },
                    {
                        "amount_paise": 452_350,
                        "utr": "HDFC000012399999",
                        "received_at": "2026-11-02T09:00:00+05:30",
                    },
                ],
            }
        ],
        "contact_attempts": [{"attempted_at": "2026-12-14T09:05:00+05:30", "connected": False}],
        "dnc": False,
    }
    payload.update(overrides)
    return payload


def make_clone(client: TestClient, **overrides: Any) -> str:
    created = client.post(
        "/sim/templates", json=template_payload(**overrides), headers=runner_headers()
    )
    template_id = created.json()["data"]["borrower_id"]
    cloned = client.post(f"/sim/templates/{template_id}/clone", headers=runner_headers())
    return cloned.json()["data"]["borrower_id"]


def start_call(client: TestClient, borrower_id: str, now: str):
    return client.post("/calls", json={"borrower_id": borrower_id}, headers=runner_headers(now))


def open_call(client: TestClient, now: str = SIM_NOW, **overrides: Any) -> tuple[str, str]:
    """Clone a template and start a Call on it: (call_id, call_token)."""
    borrower_id = make_clone(client, **overrides)
    response = start_call(client, borrower_id, now)
    assert response.status_code == 201, response.json()
    data = response.json()["data"]
    return data["call_id"], data["call_token"]


def tool_headers(token: str | None, now: str | None = SIM_NOW) -> dict[str, str]:
    headers = agent_headers(now)
    if token is not None:
        headers["X-Call-Token"] = token
    return headers


EMI = 452_350


def loan(payments: list[tuple[int, str]], **overrides: Any) -> list[dict[str, Any]]:
    base = template_payload()["loans"][0]
    base["payments"] = [
        {"amount_paise": amount, "utr": f"UTR{i:09d}", "received_at": at}
        for i, (amount, at) in enumerate(payments)
    ]
    return [{**base, **overrides}]


def verified_call(client, now: str = SIM_NOW, **overrides: Any) -> tuple[str, str]:
    call_id, token = open_call(client, now, **overrides)
    verified = client.post(
        f"/calls/{call_id}/identity", json={"dob": "1990-04-17"}, headers=tool_headers(token, now)
    )
    assert verified.status_code == 200
    return call_id, token


def end_call(client, call_id, token, outcome):
    return client.post(
        f"/calls/{call_id}/end", json={"outcome": outcome}, headers=tool_headers(token)
    )


def close(client, call_id, reason):
    return client.post(
        f"/calls/{call_id}/close", json={"end_reason": reason}, headers=runner_headers()
    )


def snapshot(client, call_id):
    response = client.get(f"/calls/{call_id}/snapshot", headers=runner_headers())
    assert response.status_code == 200, response.json()
    return response.json()["data"]


def add_promise(client, call_id, token):
    response = client.post(
        f"/calls/{call_id}/promises",
        json={"amount_rupees": 4523.5, "date": "2026-12-18"},
        headers=tool_headers(token),
    )
    assert response.status_code == 201


@pytest.fixture
def make_client(test_databases) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def make(simulation_mode: bool = True) -> TestClient:
        settings = LoanSettings(
            loan_database_url=test_databases.loan_app,
            loan_owner_database_url=test_databases.loan_owner,
            loan_simulation_mode=simulation_mode,
            loan_agent_key=AGENT_KEY,
            loan_runner_key=RUNNER_KEY,
        )
        client = TestClient(create_app(settings))
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


@pytest.fixture
def audit_rows(test_databases) -> Callable[[], list[dict[str, Any]]]:
    """The audit log as a compliance officer would read it, oldest first."""

    def read() -> list[dict[str, Any]]:
        engine = create_engine(test_databases.loan_owner)
        try:
            with engine.connect() as conn:
                rows = conn.execute(text("SELECT * FROM audit_log ORDER BY id")).mappings()
                return [dict(row) for row in rows]
        finally:
            engine.dispose()

    return read
