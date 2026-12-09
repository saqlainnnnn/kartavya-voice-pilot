"""get_dues: what the borrower owes, only after Identity Verification (LLD §5.5.3, D13, D43)."""

from typing import Any

import pytest

from tests.seam_loan_api.conftest import SIM_NOW, open_call, template_payload, tool_headers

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


def get_dues(client, call_id: str, token: str, now: str = SIM_NOW):
    return client.get(f"/calls/{call_id}/dues", headers=tool_headers(token, now))


def test_dues_for_one_overdue_emi(client):
    call_id, token = verified_call(client)  # EMIs 1-2 paid, EMI 3 due 2 Dec unpaid

    response = get_dues(client, call_id, token)

    assert response.status_code == 200
    assert response.json()["data"] == {
        "today": "2026-12-14",
        "today_weekday": "Monday",
        "account_masked": "XXXXXXXX4821",
        "dpd": 12,
        "dues_rupees": 4523.5,
        "dues_display": "₹4,523.50",
        "minimum_due_rupees": 4523.5,
        "minimum_due_display": "₹4,523.50",
        "status": "overdue",
        "next_emi": {"due_date": "2027-01-02", "amount_rupees": 4523.5},
        "latest_promise_date": "2026-12-21",
        "calendar": [
            {"date": "2026-12-14", "weekday": "Monday"},
            {"date": "2026-12-15", "weekday": "Tuesday"},
            {"date": "2026-12-16", "weekday": "Wednesday"},
            {"date": "2026-12-17", "weekday": "Thursday"},
            {"date": "2026-12-18", "weekday": "Friday"},
            {"date": "2026-12-19", "weekday": "Saturday"},
            {"date": "2026-12-20", "weekday": "Sunday"},
            {"date": "2026-12-21", "weekday": "Monday"},
        ],
    }


def test_payments_are_allocated_oldest_first_across_overdue_emis(client):
    # EMI 1 paid in full, ₹1,000 towards EMI 2; EMIs 2 and 3 are overdue.
    payments = [(EMI, "2026-10-01T12:00:00+05:30"), (100_000, "2026-11-20T12:00:00+05:30")]
    call_id, token = verified_call(client, loans=loan(payments))

    data = get_dues(client, call_id, token).json()["data"]

    assert data["dpd"] == 42  # since 2 Nov
    assert (data["dues_rupees"], data["dues_display"]) == (8047, "₹8,047")
    assert (data["minimum_due_rupees"], data["minimum_due_display"]) == (3523.5, "₹3,523.50")
    assert data["status"] == "overdue"


def test_a_lump_sum_clears_the_oldest_emis_first(client):
    payments = [(EMI * 2 + 50_000, "2026-11-25T12:00:00+05:30")]  # covers EMIs 1, 2 and ₹500 of 3
    call_id, token = verified_call(client, loans=loan(payments))

    data = get_dues(client, call_id, token).json()["data"]

    assert data["dpd"] == 12
    assert data["dues_rupees"] == 4023.5
    assert data["minimum_due_rupees"] == 4023.5


def test_pre_due_loan_targets_the_next_emi_with_zero_dpd(client):
    payments = [(EMI, f"2026-{m}-01T12:00:00+05:30") for m in ("10", "11", "12")]
    call_id, token = verified_call(client, loans=loan(payments))

    data = get_dues(client, call_id, token).json()["data"]

    assert data["status"] == "pre_due"
    assert data["dpd"] == 0
    assert data["dues_rupees"] == data["minimum_due_rupees"] == 4523.5
    assert data["next_emi"] == {"due_date": "2027-01-02", "amount_rupees": 4523.5}


def test_an_emi_due_today_is_overdue_by_zero_days(client):
    now = "2026-12-02T10:00:00+05:30"
    call_id, token = verified_call(client, now, contact_attempts=[])

    data = get_dues(client, call_id, token, now).json()["data"]

    assert (data["status"], data["dpd"], data["dues_rupees"]) == ("overdue", 0, 4523.5)


def test_payments_after_simulated_now_have_not_happened_yet(client):
    payments = [
        (EMI, "2026-10-01T12:00:00+05:30"),
        (EMI, "2026-11-02T09:00:00+05:30"),
        (EMI, "2026-12-14T18:00:00+05:30"),  # later today
    ]
    call_id, token = verified_call(client, loans=loan(payments))

    data = get_dues(client, call_id, token).json()["data"]

    assert (data["status"], data["dpd"], data["dues_rupees"]) == ("overdue", 12, 4523.5)


@pytest.mark.parametrize("failures", [0, 1, 2], ids=["unverified", "one-miss", "locked"])
def test_dues_need_a_verified_identity(client, failures, audit_rows):
    call_id, token = open_call(client)
    for wrong in ("1991-01-01", "1992-02-02")[:failures]:
        client.post(f"/calls/{call_id}/identity", json={"dob": wrong}, headers=tool_headers(token))

    response = get_dues(client, call_id, token)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IDENTITY_NOT_VERIFIED"
    assert "data" not in response.json()
    assert audit_rows()[-1]["error_code"] == "IDENTITY_NOT_VERIFIED"


def test_dues_need_this_calls_token(client):
    call_id, _ = verified_call(client)
    _, other_token = open_call(client)

    response = get_dues(client, call_id, other_token)

    assert response.json()["error"]["code"] == "CALL_TOKEN_INVALID"


def test_the_full_account_number_never_leaves_the_loan_system(client, audit_rows):
    call_id, token = verified_call(client)

    body = get_dues(client, call_id, token).text

    assert "123456784821" not in body
    assert "12345678" not in str(audit_rows())
