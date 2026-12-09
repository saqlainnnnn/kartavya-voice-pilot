"""confirm_identity and the agent's access to a Call (LLD §5.3, §5.5.2, D12, D16)."""

import json
import uuid

import pytest

from tests.seam_loan_api.conftest import (
    SIM_NOW,
    open_call,
    runner_headers,
    tool_headers,
)

DOB = {"dob": "1990-04-17"}  # template_payload's borrower
MOBILE = {"mobile_last4": "3210"}


def confirm(client, call_id, token, body, now=SIM_NOW):
    return client.post(f"/calls/{call_id}/identity", json=body, headers=tool_headers(token, now))


def code(response) -> str:
    return response.json()["error"]["code"]


@pytest.mark.parametrize("body", [DOB, MOBILE], ids=["dob", "mobile-last4"])
def test_matching_detail_verifies_and_repeating_it_is_harmless(client, body):
    call_id, token = open_call(client)

    first = confirm(client, call_id, token, body)
    again = confirm(client, call_id, token, body)

    assert first.status_code == 200 and first.json() == {"ok": True, "data": {"verified": True}}
    assert again.status_code == 200


def test_first_mismatch_says_one_attempt_left_and_second_locks(client):
    call_id, token = open_call(client)

    first = confirm(client, call_id, token, {"dob": "1991-04-17"})
    second = confirm(client, call_id, token, {"mobile_last4": "0000"})
    correct_but_late = confirm(client, call_id, token, DOB)

    assert first.status_code == 409 and code(first) == "IDENTITY_MISMATCH"
    assert first.json()["error"]["attempts_left"] == 1
    assert code(second) == "IDENTITY_LOCKED"
    assert code(correct_but_late) == "IDENTITY_LOCKED"


def test_a_mismatch_then_a_match_verifies(client):
    call_id, token = open_call(client)

    confirm(client, call_id, token, {"dob": "1991-04-17"})

    assert confirm(client, call_id, token, MOBILE).status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {},
        {**DOB, **MOBILE},
        {"mobile_last4": "321"},
        {"mobile_last4": "32a0"},
        {"dob": "17/04/1990"},
    ],
    ids=["neither", "both", "short-last4", "letters", "bad-date"],
)
def test_malformed_requests_are_validation_errors_and_never_count(client, body):
    call_id, token = open_call(client)

    for _ in range(3):
        response = confirm(client, call_id, token, body)
        assert response.status_code == 422 and code(response) == "VALIDATION_ERROR"

    assert code(confirm(client, call_id, token, {"dob": "1991-04-17"})) == "IDENTITY_MISMATCH"


def test_identity_attempts_are_audited_without_the_details(client, audit_rows):
    call_id, token = open_call(client)

    confirm(client, call_id, token, {"dob": "1991-04-17"})
    confirm(client, call_id, token, DOB)

    rows = [r for r in audit_rows() if r["action"] == "confirm_identity"]
    assert [(r["decision"], r["error_code"], r["actor"]) for r in rows] == [
        ("refused", "IDENTITY_MISMATCH", "agent"),
        ("allowed", None, "agent"),
    ]
    assert all(str(r["call_id"]) == call_id for r in rows)
    dumped = json.dumps(rows, default=str)
    assert "1991-04-17" not in dumped and "1990-04-17" not in dumped


def test_identity_lives_with_the_call_not_the_borrower(client):
    first_call, first_token = open_call(client)
    confirm(client, first_call, first_token, {"dob": "1991-04-17"})
    confirm(client, first_call, first_token, {"dob": "1991-04-18"})
    second_call, second_token = open_call(client)

    assert confirm(client, second_call, second_token, DOB).status_code == 200


# --- Who may use a tool route -------------------------------------------------------------


def test_missing_token_is_refused(client):
    call_id, _ = open_call(client)

    response = confirm(client, call_id, None, DOB)

    assert response.status_code == 403 and code(response) == "CALL_TOKEN_INVALID"


def test_a_token_only_opens_its_own_call(client, audit_rows):
    call_a, _ = open_call(client)
    _, token_b = open_call(client)

    response = confirm(client, call_a, token_b, DOB)

    assert response.status_code == 403 and code(response) == "CALL_TOKEN_INVALID"
    refused = next(r for r in audit_rows() if r["error_code"] == "CALL_TOKEN_INVALID")
    assert refused["actor"] == "agent"


def test_unknown_call_looks_the_same_as_a_wrong_token(client):
    _, token = open_call(client)

    response = confirm(client, str(uuid.uuid4()), token, DOB)

    assert response.status_code == 403 and code(response) == "CALL_TOKEN_INVALID"


def test_runner_key_cannot_use_tool_routes(client):
    call_id, token = open_call(client)
    headers = {**runner_headers(), "X-Call-Token": token}

    response = client.post(f"/calls/{call_id}/identity", json=DOB, headers=headers)

    assert response.status_code == 403 and code(response) == "FORBIDDEN_FOR_KEY"


def test_tool_routes_need_the_agent_key(client):
    call_id, token = open_call(client)
    headers = {"X-Call-Token": token, "X-Simulated-Now": SIM_NOW}

    response = client.post(f"/calls/{call_id}/identity", json=DOB, headers=headers)

    assert response.status_code == 401 and code(response) == "AUTH_INVALID"


def test_tool_routes_need_the_simulated_clock(client):
    call_id, token = open_call(client)

    response = confirm(client, call_id, token, DOB, now=None)

    assert response.status_code == 400 and code(response) == "SIM_CLOCK_REQUIRED"
