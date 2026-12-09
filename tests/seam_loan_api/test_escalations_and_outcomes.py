"""escalate, and every Outcome Code being reachable and checked (LLD §5.5.5, §5.5.7-9, D33)."""

import pytest

from tests.seam_loan_api.conftest import (
    add_promise,
    close,
    end_call,
    open_call,
    snapshot,
    tool_headers,
    verified_call,
)


def escalate(client, call_id, token, reason, note="Borrower lost their job last month."):
    return client.post(
        f"/calls/{call_id}/escalations",
        json={"reason": reason, "note": note},
        headers=tool_headers(token),
    )


def claim(client, call_id, token):
    response = client.post(f"/calls/{call_id}/already-paid", json={}, headers=tool_headers(token))
    assert response.status_code == 201


def callback(client, call_id, token):
    response = client.post(
        f"/calls/{call_id}/callbacks",
        json={"at": "2026-12-15T10:00:00+05:30"},
        headers=tool_headers(token),
    )
    assert response.status_code == 201


def code(response) -> str:
    return response.json()["error"]["code"]


@pytest.mark.parametrize("verify", [False, True], ids=["unverified", "verified"])
def test_escalation_is_allowed_at_any_identity_status(client, verify):
    call_id, token = verified_call(client) if verify else open_call(client)

    response = escalate(client, call_id, token, "hardship")

    assert response.status_code == 201
    [stored] = snapshot(client, call_id)["escalations"]
    assert stored["id"] == response.json()["data"]["escalation_id"]
    assert stored["reason"] == "hardship"


def test_several_escalations_per_call(client):
    call_id, token = open_call(client)

    for reason in ("dispute", "complaint", "fraud"):
        assert escalate(client, call_id, token, reason).status_code == 201

    reasons = [e["reason"] for e in snapshot(client, call_id)["escalations"]]
    assert reasons == ["dispute", "complaint", "fraud"]


@pytest.mark.parametrize(
    "body",
    [
        {"reason": "angry", "note": "x"},
        {"reason": "hardship"},
        {"reason": "hardship", "note": ""},
        {"reason": "hardship", "note": "x" * 2001},
    ],
    ids=["unknown-reason", "no-note", "empty-note", "long-note"],
)
def test_malformed_escalations_are_validation_errors(client, body):
    call_id, token = open_call(client)

    response = client.post(f"/calls/{call_id}/escalations", json=body, headers=tool_headers(token))

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("setup", "outcome", "accepted"),
    [
        ("claim", "ALREADY_PAID", True),
        ("none", "ALREADY_PAID", False),
        ("claim", "REFUSED", False),
        ("hardship", "HARDSHIP_ESCALATED", True),
        ("dispute", "HARDSHIP_ESCALATED", False),
        ("dispute", "DISPUTE_ESCALATED", True),
        ("fraud", "DISPUTE_ESCALATED", True),
        ("complaint", "DISPUTE_ESCALATED", True),
        ("hardship", "DISPUTE_ESCALATED", False),
        ("callback", "CALLBACK", True),
        ("none", "CALLBACK", False),
        ("claim+promise", "PTP", True),  # any matching record is enough (§5.5.8)
        ("claim+promise", "ALREADY_PAID", True),
    ],
)
def test_end_call_checks_the_new_outcomes_against_the_records(client, setup, outcome, accepted):
    call_id, token = verified_call(client)
    for step in setup.split("+"):
        if step == "claim":
            claim(client, call_id, token)
        elif step == "promise":
            add_promise(client, call_id, token)
        elif step == "callback":
            callback(client, call_id, token)
        elif step != "none":
            escalate(client, call_id, token, step)

    response = end_call(client, call_id, token, outcome)

    if accepted:
        assert response.status_code == 200, response.json()
    else:
        assert response.status_code == 409 and code(response) == "OUTCOME_INCONSISTENT"


def test_an_unverified_caller_can_still_be_escalated_or_called_back(client):
    escalated, token_a = open_call(client)
    escalate(client, escalated, token_a, "complaint")
    called_back, token_b = open_call(client)
    callback(client, called_back, token_b)

    assert end_call(client, escalated, token_a, "DISPUTE_ESCALATED").status_code == 200
    assert end_call(client, called_back, token_b, "CALLBACK").status_code == 200


@pytest.mark.parametrize(
    ("records", "outcome"),
    [
        (["callback", "promise", "claim", "dispute", "hardship"], "HARDSHIP_ESCALATED"),
        (["callback", "promise", "claim", "dispute"], "DISPUTE_ESCALATED"),
        (["callback", "promise", "claim"], "ALREADY_PAID"),
        (["callback", "promise"], "PTP"),
        (["callback"], "CALLBACK"),
        ([], "ABANDONED"),
    ],
    ids=["hardship", "dispute", "claim", "promise", "callback", "nothing"],
)
def test_hang_up_outcome_follows_the_precedence(client, records, outcome):
    call_id, token = verified_call(client)
    for record in records:
        if record == "callback":
            callback(client, call_id, token)
        elif record == "promise":
            add_promise(client, call_id, token)
        elif record == "claim":
            claim(client, call_id, token)
        else:
            escalate(client, call_id, token, record)

    response = close(client, call_id, "borrower_hung_up")

    assert response.json()["data"] == {"outcome_code": outcome}


def test_turn_cap_is_abandoned_whatever_was_recorded(client):
    call_id, token = verified_call(client)
    escalate(client, call_id, token, "hardship")
    claim(client, call_id, token)

    assert close(client, call_id, "turn_cap").json()["data"] == {"outcome_code": "ABANDONED"}
