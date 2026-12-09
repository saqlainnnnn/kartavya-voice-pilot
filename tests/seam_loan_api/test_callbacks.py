"""schedule_callback and how a booked slot loosens the Pre-Dial Gate (LLD §5.5.1, §5.5.6, D37)."""

import pytest
from sqlalchemy import create_engine, text

from tests.seam_loan_api.conftest import (
    SIM_NOW,
    make_clone,
    open_call,
    snapshot,
    start_call,
    tool_headers,
)


def book(client, call_id, token, at):
    return client.post(f"/calls/{call_id}/callbacks", json={"at": at}, headers=tool_headers(token))


def code(response) -> str:
    assert response.status_code == 409, response.json()
    return response.json()["error"]["code"]


def test_callback_is_booked_without_verification_and_echoed_in_ist(client):
    call_id, token = open_call(client)  # SIM_NOW: Monday 14 Dec, 10:30 IST

    response = book(client, call_id, token, "2026-12-15T04:30:00Z")

    assert response.status_code == 201
    data = response.json()["data"]
    assert data["at"] == "2026-12-15T10:00:00+05:30"
    [stored] = snapshot(client, call_id)["callbacks"]
    assert stored["id"] == data["callback_id"]
    assert stored["scheduled_for"] == "2026-12-15T04:30:00Z"


@pytest.mark.parametrize(
    ("at", "refusal"),
    [
        ("2026-12-14T10:30:00+05:30", "CALLBACK_IN_PAST"),  # exactly now
        ("2026-12-14T10:31:00+05:30", None),
        ("2026-12-21T10:30:00+05:30", None),  # exactly now + 7 days
        ("2026-12-21T10:31:00+05:30", "CALLBACK_BEYOND_HORIZON"),
        ("2026-12-15T07:59:00+05:30", "CALLBACK_OUTSIDE_CALLING_WINDOW"),
        ("2026-12-15T08:00:00+05:30", None),
        ("2026-12-15T18:59:00+05:30", None),
        ("2026-12-15T19:00:00+05:30", "CALLBACK_OUTSIDE_CALLING_WINDOW"),
        ("2026-12-20T11:00:00+05:30", "CALLBACK_OUTSIDE_CALLING_WINDOW"),  # Sunday
    ],
)
def test_callback_must_be_soon_and_inside_the_calling_window(client, at, refusal):
    call_id, token = open_call(client)

    response = book(client, call_id, token, at)

    if refusal is None:
        assert response.status_code == 201, response.json()
    else:
        assert code(response) == refusal


def test_one_callback_per_call(client):
    call_id, token = open_call(client)
    book(client, call_id, token, "2026-12-15T10:00:00+05:30")

    assert (
        code(book(client, call_id, token, "2026-12-16T10:00:00+05:30"))
        == "CALLBACK_ALREADY_SCHEDULED"
    )


@pytest.mark.parametrize("at", ["2026-12-15T10:00:00", "tomorrow", None])
def test_callback_time_needs_an_offset(client, at):
    call_id, token = open_call(client)

    assert book(client, call_id, token, at).status_code == 422


# --- The booked slot at the gate ----------------------------------------------------------


def booked(client, at: str) -> str:
    """A borrower who took a call at SIM_NOW and booked a callback at `at`."""
    borrower_id = make_clone(client, contact_attempts=[])
    data = start_call(client, borrower_id, SIM_NOW).json()["data"]
    assert book(client, data["call_id"], data["call_token"], at).status_code == 201
    return borrower_id


@pytest.mark.parametrize(
    ("slot", "now", "allowed"),
    [
        ("2026-12-15T08:00:00+05:30", "2026-12-15T07:45:00+05:30", True),  # 15 min early
        ("2026-12-15T08:00:00+05:30", "2026-12-15T07:44:00+05:30", False),
        ("2026-12-15T18:55:00+05:30", "2026-12-15T19:10:00+05:30", True),  # 15 min late
        ("2026-12-15T18:55:00+05:30", "2026-12-15T19:11:00+05:30", False),
    ],
)
def test_a_booked_slot_allows_a_call_within_15_minutes_outside_the_window(
    client, slot, now, allowed
):
    borrower_id = booked(client, slot)

    response = start_call(client, borrower_id, now)

    if allowed:
        assert response.status_code == 201, response.json()
    else:
        assert code(response) == "GATE_OUTSIDE_CALLING_WINDOW"


def test_someone_elses_slot_does_not_help(client):
    booked(client, "2026-12-15T08:00:00+05:30")
    other = make_clone(client, contact_attempts=[])

    assert (
        code(start_call(client, other, "2026-12-15T07:45:00+05:30"))
        == "GATE_OUTSIDE_CALLING_WINDOW"
    )


def test_a_booked_slot_never_bypasses_the_contact_caps(client):
    borrower_id = booked(client, "2026-12-14T18:55:00+05:30")  # same day as the first call

    response = start_call(client, borrower_id, "2026-12-14T19:05:00+05:30")

    assert code(response) == "GATE_CONNECTED_CAP"  # past the window check, stopped by the cap


def test_a_booked_slot_never_bypasses_dnc(client, test_databases):
    borrower_id = booked(client, "2026-12-15T08:00:00+05:30")
    # Operations adds the borrower to the DNC list after the callback was booked.
    engine = create_engine(test_databases.loan_owner)
    try:
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO dnc (borrower_id, source) VALUES (:id, 'operations')"),
                {"id": borrower_id},
            )
    finally:
        engine.dispose()

    assert code(start_call(client, borrower_id, "2026-12-15T07:45:00+05:30")) == "GATE_DNC"
