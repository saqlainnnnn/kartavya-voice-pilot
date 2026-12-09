"""GET /calls/{id}/snapshot: everything the Loan System recorded about a Call (LLD §5.4)."""

import json
import uuid

from tests.seam_loan_api.conftest import (
    agent_headers,
    open_call,
    runner_headers,
    tool_headers,
    verified_call,
)


def test_snapshot_of_an_ended_call(client):
    call_id, token = verified_call(client)
    client.post(
        f"/calls/{call_id}/promises",
        json={"amount_rupees": 4523.5, "date": "2026-12-18"},
        headers=tool_headers(token),
    )
    client.post(f"/calls/{call_id}/end", json={"outcome": "PTP"}, headers=tool_headers(token))

    response = client.get(f"/calls/{call_id}/snapshot", headers=runner_headers())

    assert response.status_code == 200
    data = response.json()["data"]
    assert set(data) == {
        "call",
        "promises",
        "claims",
        "payment_links",
        "callbacks",
        "escalations",
        "dues_at_end",
        "audit",
    }
    assert data["call"]["id"] == call_id
    assert data["call"]["identity_status"] == "verified"
    assert data["call"]["simulated_now"] == "2026-12-14T05:00:00Z"
    assert [(p["amount_paise"], p["promise_date"]) for p in data["promises"]] == [
        (452_350, "2026-12-18")
    ]
    assert data["claims"] == data["payment_links"] == data["callbacks"] == data["escalations"] == []
    assert data["dues_at_end"]["dues_rupees"] == 4523.5
    assert [(a["action"], a["decision"]) for a in data["audit"]] == [
        ("start_call", "allowed"),
        ("confirm_identity", "allowed"),
        ("record_promise", "allowed"),
        ("end_call", "allowed"),
    ]


def test_snapshot_audit_is_redacted_and_holds_no_token(client):
    call_id, token = open_call(client)
    client.post(
        f"/calls/{call_id}/identity", json={"dob": "1991-04-17"}, headers=tool_headers(token)
    )

    body = client.get(f"/calls/{call_id}/snapshot", headers=runner_headers()).text

    assert "1991-04-17" not in body
    assert token not in body
    assert "token_hash" not in body
    assert "Rahul" not in body
    audit = json.loads(body)["data"]["audit"]
    assert audit[-1]["error_code"] == "IDENTITY_MISMATCH"


def test_snapshot_of_an_open_call(client):
    call_id, _ = open_call(client)

    data = client.get(f"/calls/{call_id}/snapshot", headers=runner_headers()).json()["data"]

    assert data["call"]["status"] == "open"
    assert data["call"]["outcome_code"] is None


def test_snapshot_is_for_the_runner_only(client):
    call_id, _ = open_call(client)

    response = client.get(f"/calls/{call_id}/snapshot", headers=agent_headers())

    assert response.status_code == 403


def test_snapshot_of_unknown_call_is_not_found(client):
    response = client.get(f"/calls/{uuid.uuid4()}/snapshot", headers=runner_headers())

    assert response.status_code == 404


def test_dues_at_end_are_frozen_at_the_end_of_the_call(client):
    call_id, token = verified_call(client)
    client.post(f"/calls/{call_id}/end", json={"outcome": "REFUSED"}, headers=tool_headers(token))

    # Read three weeks later, after the January EMI fell due.
    later = runner_headers("2027-01-05T10:00:00+05:30")
    data = client.get(f"/calls/{call_id}/snapshot", headers=later).json()["data"]

    assert data["dues_at_end"]["today"] == "2026-12-14"
    assert (data["dues_at_end"]["dpd"], data["dues_at_end"]["dues_rupees"]) == (12, 4523.5)


def test_runner_actions_on_a_call_appear_in_its_audit(client):
    call_id, _ = open_call(client)
    client.post(
        f"/calls/{call_id}/close", json={"end_reason": "turn_cap"}, headers=runner_headers()
    )

    data = client.get(f"/calls/{call_id}/snapshot", headers=runner_headers()).json()["data"]

    assert [(a["action"], a["actor"]) for a in data["audit"]] == [
        ("start_call", "runner"),
        ("close_call", "runner"),
    ]
