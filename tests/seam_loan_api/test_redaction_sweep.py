"""Redaction sweep: personal data planted in every route's input never reaches audit or logs.

Covers both layers of LLD §5.7: field names for structured data, patterns for free text
(an escalation note, and whatever junk an invalid request body carries).
"""

import json

import pytest

from tests.seam_loan_api.conftest import runner_headers, start_call, template_payload, tool_headers

PLANTED = {
    "first_name": "Zorawar",
    "last_name": "Quixotic",
    "dob": "1983-07-29",
    "dob_slashed": "29/07/1983",
    "mobile": "9123987654",
    "account_number": "998877665544",
    "utr": "ICIC000077771111",
    "claimed_utr": "SBIN000099992222",
    "pan": "BQZPK4821M",
}
NOTE = (
    f"Says DOB is {PLANTED['dob_slashed']} ({PLANTED['dob']}), PAN {PLANTED['pan']}, "
    f"alternate number {PLANTED['mobile']}, account {PLANTED['account_number']}, "
    f"paid with UTR {PLANTED['utr']}."
)
JUNK = {"comment": NOTE}  # an unknown field: refused, and must not leak through the refusal


def planted_template() -> dict:
    payload = template_payload(
        first_name=PLANTED["first_name"],
        last_name=PLANTED["last_name"],
        dob=PLANTED["dob"],
        mobile=PLANTED["mobile"],
    )
    payload["loans"][0]["account_number"] = PLANTED["account_number"]
    payload["loans"][0]["payments"][0]["utr"] = PLANTED["utr"]
    return payload


@pytest.fixture
def full_call(client):
    """Drive every route once with valid input and once with planted junk."""
    created = client.post("/sim/templates", json=planted_template(), headers=runner_headers())
    template_id = created.json()["data"]["borrower_id"]
    borrower_id = client.post(
        f"/sim/templates/{template_id}/clone", headers=runner_headers()
    ).json()["data"]["borrower_id"]
    client.get(f"/sim/borrowers/{borrower_id}", headers=runner_headers())
    data = start_call(client, borrower_id, "2026-12-14T10:30:00+05:30").json()["data"]
    call, headers = f"/calls/{data['call_id']}", tool_headers(data["call_token"])

    requests = [
        ("post", "/identity", {"dob": PLANTED["dob"]}),
        ("get", "/dues", None),
        ("post", "/promises", {"amount_rupees": 4523.5, "date": "2026-12-18"}),
        ("post", "/already-paid", {"utr": PLANTED["claimed_utr"]}),
        ("post", "/payment-links", {}),
        ("post", "/callbacks", {"at": "2026-12-15T10:00:00+05:30"}),
        ("post", "/escalations", {"reason": "dispute", "note": NOTE}),
    ]
    for method, path, body in requests:
        response = client.request(method, call + path, json=body, headers=headers)
        assert response.status_code in (200, 201), (path, response.json())
        if body is not None:  # the same route with junk riding along: a 422
            junk = client.request(method, call + path, json=body | JUNK, headers=headers)
            assert junk.status_code == 422, path
    client.post(f"{call}/identity", json={"dob": PLANTED["dob_slashed"]}, headers=headers)  # 422
    client.post(f"{call}/end", json={"outcome": "PTP"} | JUNK, headers=headers)  # 422
    client.post(f"{call}/end", json={"outcome": "PTP"}, headers=headers)
    client.get(f"{call}/snapshot", headers=runner_headers())
    client.post("/sim/templates", json=planted_template() | JUNK, headers=runner_headers())  # 422
    return data["call_id"]


def test_planted_personal_data_never_reaches_audit_or_logs(capsys, full_call, audit_rows):
    audit_text = json.dumps(audit_rows(), default=str)
    log_text = capsys.readouterr().out

    assert "escalate" in log_text and "record_promise" in log_text  # logs were captured
    for name, value in PLANTED.items():
        assert value not in audit_text, f"{name} leaked into audit_log"
        assert value not in log_text, f"{name} leaked into logs"


def test_redaction_keeps_the_audit_useful(full_call, audit_rows):
    by_action = {}
    for row in audit_rows():
        if row["decision"] == "allowed":
            by_action[row["action"]] = row

    promise = by_action["record_promise"]["request"]
    assert (promise["amount_paise"], promise["date"]) == (452_350, "2026-12-18")
    assert by_action["escalate"]["request"]["reason"] == "dispute"
    assert "[REDACTED:pan]" in by_action["escalate"]["request"]["note"]
    assert by_action["schedule_callback"]["request"]["at"].startswith("2026-12-15")
