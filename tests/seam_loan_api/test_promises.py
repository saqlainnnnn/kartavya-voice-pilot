"""record_promise: inside the Promise Window, between Minimum Due and Dues (LLD §5.5.4)."""

import pytest

from tests.seam_loan_api.conftest import EMI, loan, open_call, tool_headers, verified_call

# Only EMI 1 is paid: EMIs 2 and 3 are overdue. Dues ₹9,047, Minimum Due ₹4,523.50.
TWO_OVERDUE = {"loans": loan([(EMI, "2026-10-01T12:00:00+05:30")])}


def promise(client, call_id, token, amount, on):
    return client.post(
        f"/calls/{call_id}/promises",
        json={"amount_rupees": amount, "date": on},
        headers=tool_headers(token),
    )


def code(response) -> str:
    assert response.status_code == 409, response.json()
    return response.json()["error"]["code"]


def test_promise_is_recorded_and_echoed_in_rupees(client):
    call_id, token = verified_call(client, **TWO_OVERDUE)

    response = promise(client, call_id, token, 9047, "2026-12-18")

    assert response.status_code == 201
    data = response.json()["data"]
    assert set(data) == {"promise_id", "amount_rupees", "amount_display", "date"}
    assert (data["amount_rupees"], data["amount_display"], data["date"]) == (
        9047,
        "₹9,047",
        "2026-12-18",
    )


@pytest.mark.parametrize(
    ("on", "refusal"),
    [
        ("2026-12-13", "PROMISE_DATE_IN_PAST"),
        ("2026-12-14", None),  # today
        ("2026-12-21", None),  # today + 7
        ("2026-12-22", "PROMISE_BEYOND_WINDOW"),
    ],
)
def test_promise_date_must_be_inside_the_promise_window(client, on, refusal):
    call_id, token = verified_call(client, **TWO_OVERDUE)

    response = promise(client, call_id, token, 4523.5, on)

    if refusal is None:
        assert response.status_code == 201, response.json()
    else:
        assert code(response) == refusal


@pytest.mark.parametrize(
    ("amount", "refusal"),
    [
        (4523.49, "PROMISE_BELOW_MINIMUM"),
        (4523.5, None),  # exactly the Minimum Due
        (6000, None),
        (9047, None),  # exactly the Dues
        (9047.01, "PROMISE_ABOVE_DUES"),
    ],
)
def test_promise_amount_is_between_minimum_due_and_dues(client, amount, refusal):
    call_id, token = verified_call(client, **TWO_OVERDUE)

    response = promise(client, call_id, token, amount, "2026-12-18")

    if refusal is None:
        assert response.status_code == 201, response.json()
    else:
        assert code(response) == refusal


def test_one_promise_per_call(client):
    call_id, token = verified_call(client, **TWO_OVERDUE)
    promise(client, call_id, token, 4523.5, "2026-12-18")

    second = promise(client, call_id, token, 9047, "2026-12-19")

    assert code(second) == "PROMISE_ALREADY_RECORDED"


def test_refusals_are_checked_in_order(client):
    call_id, token = verified_call(client, **TWO_OVERDUE)

    assert code(promise(client, call_id, token, 1, "2026-12-01")) == "PROMISE_DATE_IN_PAST"
    assert code(promise(client, call_id, token, 1, "2027-01-30")) == "PROMISE_BEYOND_WINDOW"
    promise(client, call_id, token, 4523.5, "2026-12-18")
    assert code(promise(client, call_id, token, 1, "2026-12-01")) == "PROMISE_ALREADY_RECORDED"


def test_a_refused_promise_leaves_room_for_a_valid_one(client):
    call_id, token = verified_call(client, **TWO_OVERDUE)
    promise(client, call_id, token, 100, "2026-12-18")

    assert promise(client, call_id, token, 4523.5, "2026-12-18").status_code == 201


def test_promise_needs_a_verified_identity(client):
    call_id, token = open_call(client)

    assert code(promise(client, call_id, token, 4523.5, "2026-12-18")) == "IDENTITY_NOT_VERIFIED"


@pytest.mark.parametrize(
    "body",
    [
        {"amount_rupees": 4523.505, "date": "2026-12-18"},
        {"amount_rupees": "4523.50", "date": "2026-12-18"},
        {"amount_rupees": 0, "date": "2026-12-18"},
        {"amount_rupees": -5, "date": "2026-12-18"},
        {"amount_rupees": 4523.5},
        {"amount_rupees": 4523.5, "date": "18/12/2026"},
    ],
    ids=["sub-paisa", "string", "zero", "negative", "no-date", "bad-date"],
)
def test_malformed_promises_are_validation_errors(client, body):
    call_id, token = verified_call(client, **TWO_OVERDUE)

    response = client.post(f"/calls/{call_id}/promises", json=body, headers=tool_headers(token))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
