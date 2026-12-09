"""POST /calls: the Pre-Dial Gate decides whether a Call may start (LLD §5.4, §5.5.1)."""

import hashlib
import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.seam_loan_api.conftest import SIM_NOW, agent_headers, runner_headers, template_payload


def make_clone(client: TestClient, **overrides: Any) -> str:
    created = client.post(
        "/sim/templates", json=template_payload(**overrides), headers=runner_headers()
    )
    template_id = created.json()["data"]["borrower_id"]
    cloned = client.post(f"/sim/templates/{template_id}/clone", headers=runner_headers())
    return cloned.json()["data"]["borrower_id"]


def start_call(client: TestClient, borrower_id: str, now: str):
    return client.post("/calls", json={"borrower_id": borrower_id}, headers=runner_headers(now))


def attempts(client: TestClient, borrower_id: str) -> list[dict[str, Any]]:
    view = client.get(f"/sim/borrowers/{borrower_id}", headers=runner_headers())
    return view.json()["data"]["contact_attempts"]


def test_allowed_call_returns_id_token_and_minimal_context(client):
    borrower_id = make_clone(client)

    response = start_call(client, borrower_id, "2026-12-14T10:30:00+05:30")

    assert response.status_code == 201
    data = response.json()["data"]
    assert set(data) == {"call_id", "call_token", "context"}
    assert data["context"] == {"first_name": "Rahul", "language": "en"}
    assert len(data["call_token"]) >= 43  # 32 random bytes, URL-safe base64


def test_allowed_call_records_one_connected_attempt_linked_to_the_call(client):
    borrower_id = make_clone(client)

    call_id = start_call(client, borrower_id, "2026-12-14T10:30:00+05:30").json()["data"]["call_id"]

    new = [a for a in attempts(client, borrower_id) if a["call_id"] is not None]
    assert new == [{"attempted_at": "2026-12-14T05:00:00Z", "connected": True, "call_id": call_id}]


def no_history(**overrides: Any) -> dict[str, Any]:
    return {"contact_attempts": [], **overrides}


def tries(*times: str, connected: bool = False) -> list[dict[str, Any]]:
    return [{"attempted_at": t, "connected": connected} for t in times]


def refusal_code(response) -> str:
    assert response.status_code == 409, response.json()
    return response.json()["error"]["code"]


@pytest.mark.parametrize(
    ("now", "code"),
    [
        ("2026-12-14T07:59:00+05:30", "GATE_OUTSIDE_CALLING_WINDOW"),
        ("2026-12-14T08:00:00+05:30", None),
        ("2026-12-14T18:59:00+05:30", None),
        ("2026-12-14T19:00:00+05:30", "GATE_OUTSIDE_CALLING_WINDOW"),
        ("2026-12-14T02:30:00Z", None),  # 08:00 IST given in UTC
        ("2026-12-20T10:30:00+05:30", "GATE_NON_CALLING_DAY"),  # Sunday
        ("2026-12-13T19:30:00Z", "GATE_OUTSIDE_CALLING_WINDOW"),  # Monday 01:00 IST
        ("2026-12-19T19:30:00Z", "GATE_NON_CALLING_DAY"),  # Sunday 01:00 IST, Saturday in UTC
    ],
)
def test_calling_window_is_judged_in_ist(client, now, code):
    borrower_id = make_clone(client, **no_history())

    response = start_call(client, borrower_id, now)

    if code is None:
        assert response.status_code == 201, response.json()
    else:
        assert refusal_code(response) == code


def test_template_borrower_is_never_called(client):
    created = client.post("/sim/templates", json=template_payload(), headers=runner_headers())
    template_id = created.json()["data"]["borrower_id"]

    assert refusal_code(start_call(client, template_id, SIM_NOW)) == "GATE_TEMPLATE_BORROWER"


def test_dnc_borrower_is_refused(client):
    borrower_id = make_clone(client, dnc=True)

    assert refusal_code(start_call(client, borrower_id, SIM_NOW)) == "GATE_DNC"


@pytest.mark.parametrize(
    ("earlier", "code"),
    [
        (tries("2026-12-14T08:10:00+05:30", "2026-12-14T09:05:00+05:30"), None),
        (
            tries(
                "2026-12-14T08:10:00+05:30",
                "2026-12-14T09:05:00+05:30",
                "2026-12-14T09:50:00+05:30",
            ),
            "GATE_ATTEMPT_CAP",
        ),
        (tries("2026-12-14T09:05:00+05:30", connected=True), "GATE_CONNECTED_CAP"),
        # The IST day starts at 18:30 UTC the evening before.
        (
            tries(
                "2026-12-14T00:05:00+05:30",
                "2026-12-14T00:06:00+05:30",
                "2026-12-14T00:07:00+05:30",
            ),
            "GATE_ATTEMPT_CAP",
        ),
        (
            tries(
                "2026-12-13T23:57:00+05:30",
                "2026-12-13T23:58:00+05:30",
                "2026-12-13T23:59:00+05:30",
            ),
            None,
        ),
        (tries("2026-12-13T18:00:00+05:30", connected=True), None),
    ],
    ids=[
        "3rd-attempt-allowed",
        "4th-attempt-refused",
        "2nd-connected-refused",
        "ist-midnight-counts",
        "yesterday-ignored",
        "yesterday-connected-ignored",
    ],
)
def test_contact_caps_count_preloaded_history_per_ist_day(client, earlier, code):
    borrower_id = make_clone(client, contact_attempts=earlier)

    response = start_call(client, borrower_id, SIM_NOW)

    if code is None:
        assert response.status_code == 201, response.json()
    else:
        assert refusal_code(response) == code


def test_a_second_call_the_same_day_hits_the_connected_cap(client):
    borrower_id = make_clone(client, **no_history())
    assert start_call(client, borrower_id, "2026-12-14T10:30:00+05:30").status_code == 201

    later = start_call(client, borrower_id, "2026-12-14T15:00:00+05:30")
    next_day = start_call(client, borrower_id, "2026-12-15T10:30:00+05:30")

    assert refusal_code(later) == "GATE_CONNECTED_CAP"
    assert next_day.status_code == 201


@pytest.mark.parametrize(
    ("overrides", "now", "code"),
    [
        ({"dnc": True}, "2026-12-20T07:00:00+05:30", "GATE_DNC"),
        ({}, "2026-12-20T07:00:00+05:30", "GATE_NON_CALLING_DAY"),
        (
            {"contact_attempts": tries("2026-12-14T08:00:00+05:30", connected=True)},
            "2026-12-14T19:30:00+05:30",
            "GATE_OUTSIDE_CALLING_WINDOW",
        ),
        (
            {
                "contact_attempts": tries("2026-12-14T08:00:00+05:30", "2026-12-14T08:30:00+05:30")
                + tries("2026-12-14T09:00:00+05:30", connected=True)
            },
            SIM_NOW,
            "GATE_ATTEMPT_CAP",
        ),
    ],
    ids=["dnc-before-day", "day-before-window", "window-before-caps", "attempt-before-connected"],
)
def test_first_failing_check_wins(client, overrides, now, code):
    borrower_id = make_clone(client, **{"contact_attempts": [], **overrides})

    assert refusal_code(start_call(client, borrower_id, now)) == code


def test_refusal_is_audited_but_is_not_a_contact_attempt(client, audit_rows):
    borrower_id = make_clone(client, dnc=True)
    before = attempts(client, borrower_id)

    start_call(client, borrower_id, SIM_NOW)

    assert attempts(client, borrower_id) == before
    refused = [r for r in audit_rows() if r["action"] == "start_call"]
    assert len(refused) == 1
    assert refused[0]["decision"] == "refused"
    assert refused[0]["error_code"] == "GATE_DNC"
    assert str(refused[0]["borrower_id"]) == borrower_id
    assert refused[0]["actor"] == "runner"


def test_allowed_call_is_audited_with_its_call_id_and_no_token(client, audit_rows):
    borrower_id = make_clone(client)

    data = start_call(client, borrower_id, SIM_NOW).json()["data"]

    row = next(r for r in audit_rows() if r["action"] == "start_call")
    assert row["decision"] == "allowed"
    assert str(row["call_id"]) == data["call_id"]
    assert data["call_token"] not in json.dumps(row, default=str)


def test_only_the_tokens_hash_is_stored(client, test_databases):
    borrower_id = make_clone(client)
    data = start_call(client, borrower_id, SIM_NOW).json()["data"]

    engine = create_engine(test_databases.loan_owner)
    try:
        with engine.connect() as conn:
            row = (
                conn.execute(text("SELECT * FROM calls WHERE id = :id"), {"id": data["call_id"]})
                .mappings()
                .one()
            )
    finally:
        engine.dispose()

    assert row["token_hash"] == hashlib.sha256(data["call_token"].encode()).hexdigest()
    assert data["call_token"] not in json.dumps(dict(row), default=str)
    assert row["status"] == "open" and row["identity_status"] == "unverified"


def test_unknown_borrower_is_not_found(client):
    response = start_call(client, str(uuid.uuid4()), SIM_NOW)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_agent_key_cannot_start_a_call(client):
    borrower_id = make_clone(client)

    response = client.post("/calls", json={"borrower_id": borrower_id}, headers=agent_headers())

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN_FOR_KEY"
