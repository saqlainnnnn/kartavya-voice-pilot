"""Append-only audit and redaction (LLD §5.7, §5.8, D26)."""

import json

import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from tests.seam_loan_api.conftest import (
    agent_headers,
    runner_headers,
    template_payload,
)

PLANTED = {
    "first_name": "Zorawar",
    "last_name": "Quixotic",
    "dob": "1983-07-29",
    "mobile": "9123987654",
    "account_number": "998877665544",
    "utr": "ICIC000077771111",
}


def _planted_template() -> dict:
    payload = template_payload(
        first_name=PLANTED["first_name"],
        last_name=PLANTED["last_name"],
        dob=PLANTED["dob"],
        mobile=PLANTED["mobile"],
    )
    payload["loans"][0]["account_number"] = PLANTED["account_number"]
    payload["loans"][0]["payments"][0]["utr"] = PLANTED["utr"]
    return payload


def test_every_request_writes_exactly_one_audit_row(client, audit_rows):
    created = client.post("/sim/templates", json=template_payload(), headers=runner_headers())
    template_id = created.json()["data"]["borrower_id"]
    client.post(f"/sim/templates/{template_id}/clone", headers=runner_headers())
    client.post("/sim/templates", json=template_payload(), headers=agent_headers())  # 403
    client.post("/sim/templates", json=template_payload(), headers=runner_headers(None))  # 400
    client.post(
        "/sim/templates", json=template_payload(mobile="1"), headers=runner_headers()
    )  # 422

    rows = audit_rows()

    assert [(r["actor"], r["action"], r["decision"], r["error_code"]) for r in rows] == [
        ("runner", "create_template", "allowed", None),
        ("runner", "clone_template", "allowed", None),
        ("agent", "create_template", "refused", "FORBIDDEN_FOR_KEY"),
        ("runner", "create_template", "refused", "SIM_CLOCK_REQUIRED"),
        ("runner", "create_template", "refused", "VALIDATION_ERROR"),
    ]
    assert rows[0]["borrower_id"] is not None
    assert rows[0]["simulated_now"].isoformat() == "2026-12-14T05:00:00+00:00"


def test_unauthenticated_requests_are_audited(client, audit_rows):
    client.post("/sim/templates", json=template_payload(), headers={"X-Simulated-Now": "x"})

    [row] = audit_rows()

    assert (row["actor"], row["decision"], row["error_code"]) == (
        "unauthenticated",
        "refused",
        "AUTH_INVALID",
    )


def test_app_role_cannot_update_or_delete_audit_rows(client, audit_rows, test_databases):
    client.post("/sim/templates", json=template_payload(), headers=runner_headers())
    assert len(audit_rows()) == 1

    engine = create_engine(test_databases.loan_app)
    try:
        for statement in (
            "UPDATE audit_log SET decision = 'refused'",
            "DELETE FROM audit_log",
            "TRUNCATE audit_log",
        ):
            with engine.begin() as conn, pytest.raises(ProgrammingError) as excinfo:
                conn.execute(text(statement))
            assert isinstance(excinfo.value.orig, psycopg.errors.InsufficientPrivilege)
    finally:
        engine.dispose()
    assert len(audit_rows()) == 1


def test_personal_data_never_reaches_the_audit_log_or_logs(client, audit_rows, capsys):
    created = client.post("/sim/templates", json=_planted_template(), headers=runner_headers())
    template_id = created.json()["data"]["borrower_id"]
    client.post(f"/sim/templates/{template_id}/clone", headers=runner_headers())
    client.post(  # refused: the invalid mobile must not leak through the validation error either
        "/sim/templates",
        json=_planted_template() | {"mobile": "0123987654"},
        headers=runner_headers(),
    )

    audit_text = json.dumps([[r["request"], r["result"]] for r in audit_rows()], default=str)
    log_text = capsys.readouterr().out

    assert "create_template" in log_text  # logs were actually captured
    for field, value in PLANTED.items() | {("mobile", "0123987654")}:
        assert value not in audit_text, f"{field} leaked into audit_log"
        assert value not in log_text, f"{field} leaked into logs"
    assert "[REDACTED:dob]" in audit_text
