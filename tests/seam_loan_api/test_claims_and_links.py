"""mark_already_paid and send_payment_link (LLD §5.5.5). Both need a verified identity."""

import pytest

from tests.seam_loan_api.conftest import EMI, loan, open_call, snapshot, tool_headers, verified_call

TWO_OVERDUE = {"loans": loan([(EMI, "2026-10-01T12:00:00+05:30")])}  # Dues ₹9,047, Min ₹4,523.50


def claim(client, call_id, token, body=None):
    return client.post(
        f"/calls/{call_id}/already-paid", json=body or {}, headers=tool_headers(token)
    )


def link(client, call_id, token, body=None):
    return client.post(
        f"/calls/{call_id}/payment-links", json=body or {}, headers=tool_headers(token)
    )


def code(response) -> str:
    assert response.status_code == 409, response.json()
    return response.json()["error"]["code"]


@pytest.mark.parametrize(
    ("body", "recorded"), [({"utr": "SBIN012345678901"}, True), ({}, False)], ids=["utr", "no-utr"]
)
def test_already_paid_is_recorded_with_an_optional_utr(client, body, recorded):
    call_id, token = verified_call(client)

    response = claim(client, call_id, token, body)

    assert response.status_code == 201
    data = response.json()["data"]
    assert set(data) == {"claim_id", "utr_recorded"} and data["utr_recorded"] is recorded
    [stored] = snapshot(client, call_id)["claims"]
    assert stored["id"] == data["claim_id"]


def test_the_utr_is_kept_for_reconciliation_but_never_echoed(client):
    call_id, token = verified_call(client)

    body = claim(client, call_id, token, {"utr": "SBIN012345678901"}).text

    assert "SBIN012345678901" not in body
    assert "SBIN012345678901" not in str(snapshot(client, call_id))


def test_one_claim_per_call(client):
    call_id, token = verified_call(client)
    claim(client, call_id, token)

    assert (
        code(claim(client, call_id, token, {"utr": "SBIN012345678901"})) == "CLAIM_ALREADY_RECORDED"
    )


@pytest.mark.parametrize("body", [{"utr": ""}, {"utr": "x" * 41}, {"utr": 123}, {"note": "hi"}])
def test_malformed_claims_are_validation_errors(client, body):
    call_id, token = verified_call(client)

    assert claim(client, call_id, token, body).status_code == 422


def test_payment_link_defaults_to_the_dues(client):
    call_id, token = verified_call(client, **TWO_OVERDUE)

    response = link(client, call_id, token)

    assert response.status_code == 201
    assert response.json()["data"] == {
        "sent": True,
        "amount_rupees": 9047,
        "amount_display": "₹9,047",
    }
    [stored] = snapshot(client, call_id)["payment_links"]
    assert stored["amount_paise"] == 904_700


@pytest.mark.parametrize(
    ("amount", "refusal"),
    [
        (4523.49, "PROMISE_BELOW_MINIMUM"),
        (4523.5, None),
        (9047, None),
        (9047.01, "PROMISE_ABOVE_DUES"),
    ],
)
def test_payment_link_amount_is_between_minimum_due_and_dues(client, amount, refusal):
    call_id, token = verified_call(client, **TWO_OVERDUE)

    response = link(client, call_id, token, {"amount_rupees": amount})

    if refusal is None:
        assert response.status_code == 201, response.json()
    else:
        assert code(response) == refusal


def test_several_payment_links_may_be_sent(client):
    call_id, token = verified_call(client, **TWO_OVERDUE)
    link(client, call_id, token)

    assert link(client, call_id, token, {"amount_rupees": 4523.5}).status_code == 201
    assert len(snapshot(client, call_id)["payment_links"]) == 2


@pytest.mark.parametrize("tool", [claim, link], ids=["claim", "link"])
def test_both_need_a_verified_identity(client, tool):
    call_id, token = open_call(client)

    assert code(tool(client, call_id, token)) == "IDENTITY_NOT_VERIFIED"
