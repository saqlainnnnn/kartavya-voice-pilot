"""Ending a Call: end_call must agree with the records; close derives the outcome (LLD §5.5.7-9)."""

import uuid

import pytest

from tests.seam_loan_api.conftest import (
    agent_headers,
    open_call,
    runner_headers,
    tool_headers,
    verified_call,
)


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


def fail_identity(client, call_id, token, times):
    for wrong in ("1991-01-01", "1992-02-02")[:times]:
        client.post(f"/calls/{call_id}/identity", json={"dob": wrong}, headers=tool_headers(token))


def code(response) -> str:
    return response.json()["error"]["code"]


def test_ptp_with_a_promise_ends_the_call(client):
    call_id, token = verified_call(client)
    add_promise(client, call_id, token)

    response = end_call(client, call_id, token, "PTP")

    assert response.status_code == 200
    assert response.json()["data"] == {"outcome_code": "PTP"}
    call = snapshot(client, call_id)["call"]
    assert (call["status"], call["outcome_code"], call["end_reason"]) == (
        "ended",
        "PTP",
        "agent_ended",
    )
    assert call["ended_at"] == "2026-12-14T05:00:00Z"


@pytest.mark.parametrize(
    ("identity_failures", "verify", "promise", "outcome", "accepted"),
    [
        (0, True, False, "PTP", False),
        (0, True, False, "REFUSED", True),
        (0, True, True, "REFUSED", False),
        (0, False, False, "REFUSED", False),
        (0, False, False, "WRONG_PARTY", True),
        (0, False, False, "UNVERIFIED", True),
        (2, False, False, "UNVERIFIED", True),  # locked
        (1, False, False, "WRONG_PARTY", True),
        (0, True, False, "WRONG_PARTY", False),
        (0, True, False, "UNVERIFIED", False),
        (0, True, True, "ABANDONED", False),
        (0, False, False, "ABANDONED", False),
        (0, True, False, "ALREADY_PAID", False),
        (0, True, False, "CALLBACK", False),
        (0, True, False, "HARDSHIP_ESCALATED", False),
        (0, True, False, "DISPUTE_ESCALATED", False),
    ],
)
def test_end_call_outcome_must_agree_with_the_calls_records(
    client, identity_failures, verify, promise, outcome, accepted
):
    call_id, token = verified_call(client) if verify else open_call(client)
    fail_identity(client, call_id, token, identity_failures)
    if promise:
        add_promise(client, call_id, token)

    response = end_call(client, call_id, token, outcome)

    if accepted:
        assert response.status_code == 200, response.json()
        assert snapshot(client, call_id)["call"]["outcome_code"] == outcome
    else:
        assert response.status_code == 409 and code(response) == "OUTCOME_INCONSISTENT"
        assert snapshot(client, call_id)["call"]["status"] == "open"


def test_an_inconsistent_end_leaves_the_call_usable(client):
    call_id, token = verified_call(client)
    end_call(client, call_id, token, "PTP")

    add_promise(client, call_id, token)

    assert end_call(client, call_id, token, "PTP").status_code == 200


def test_unknown_outcome_is_a_validation_error(client):
    call_id, token = open_call(client)

    response = end_call(client, call_id, token, "PAID_IN_FULL")

    assert response.status_code == 422


@pytest.mark.parametrize("ender", ["end_call", "close"])
def test_the_token_is_dead_once_the_call_ends(client, ender):
    call_id, token = verified_call(client)
    if ender == "end_call":
        end_call(client, call_id, token, "REFUSED")
    else:
        close(client, call_id, "borrower_hung_up")

    dues = client.get(f"/calls/{call_id}/dues", headers=tool_headers(token))
    identity = client.post(
        f"/calls/{call_id}/identity", json={"dob": "1990-04-17"}, headers=tool_headers(token)
    )
    again = end_call(client, call_id, token, "REFUSED")

    for response in (dues, identity, again):
        assert response.status_code == 409 and code(response) == "CALL_ENDED"


@pytest.mark.parametrize(
    ("promise", "reason", "outcome"),
    [
        (True, "turn_cap", "ABANDONED"),
        (False, "turn_cap", "ABANDONED"),
        (True, "borrower_hung_up", "PTP"),
        (False, "borrower_hung_up", "ABANDONED"),
    ],
)
def test_close_derives_the_outcome(client, promise, reason, outcome):
    call_id, token = verified_call(client)
    if promise:
        add_promise(client, call_id, token)

    response = close(client, call_id, reason)

    assert response.status_code == 200
    assert response.json()["data"] == {"outcome_code": outcome}
    call = snapshot(client, call_id)["call"]
    assert (call["status"], call["outcome_code"], call["end_reason"]) == ("ended", outcome, reason)


def test_an_ended_call_cannot_be_closed(client):
    call_id, token = verified_call(client)
    end_call(client, call_id, token, "REFUSED")

    response = close(client, call_id, "borrower_hung_up")

    assert response.status_code == 409 and code(response) == "CALL_ENDED"
    assert snapshot(client, call_id)["call"]["outcome_code"] == "REFUSED"


def test_close_is_for_the_runner_only(client):
    call_id, _ = open_call(client)

    response = client.post(
        f"/calls/{call_id}/close", json={"end_reason": "turn_cap"}, headers=agent_headers()
    )

    assert response.status_code == 403 and code(response) == "FORBIDDEN_FOR_KEY"


@pytest.mark.parametrize("reason", ["agent_ended", "bored", None])
def test_close_takes_only_hang_up_or_turn_cap(client, reason):
    call_id, _ = open_call(client)

    assert close(client, call_id, reason).status_code == 422


def test_close_unknown_call_is_not_found(client):
    response = close(client, str(uuid.uuid4()), "turn_cap")

    assert response.status_code == 404 and code(response) == "NOT_FOUND"
