"""Simulation Mode and runner-key auth (LLD §5.2, §5.3, D15, D16)."""

import pytest

from tests.seam_loan_api.conftest import (
    agent_headers,
    runner_headers,
    template_payload,
)


def _error_code(response) -> str:
    body = response.json()
    assert body["ok"] is False
    return body["error"]["code"]


def test_simulation_mode_requires_the_clock_header(client):
    response = client.post("/sim/templates", json=template_payload(), headers=runner_headers(None))

    assert response.status_code == 400
    assert _error_code(response) == "SIM_CLOCK_REQUIRED"


@pytest.mark.parametrize("bad_now", ["2026-12-14T10:30:00", "next tuesday", ""])
def test_clock_header_must_be_iso_8601_with_an_offset(client, bad_now):
    response = client.post(
        "/sim/templates", json=template_payload(), headers=runner_headers(bad_now)
    )

    assert response.status_code == 400
    assert _error_code(response) == "SIM_CLOCK_REQUIRED"


def test_sim_routes_do_not_exist_outside_simulation_mode(make_client):
    client = make_client(simulation_mode=False)

    response = client.post("/sim/templates", json=template_payload(), headers=runner_headers())

    assert response.status_code == 404


@pytest.mark.parametrize(
    "authorization",
    [None, "Bearer not-the-key", "runner-key-for-tests-0123456789"],
    ids=["missing", "wrong key", "no Bearer prefix"],
)
def test_requests_without_a_valid_key_are_unauthenticated(client, authorization):
    headers = runner_headers()
    del headers["Authorization"]
    if authorization is not None:
        headers["Authorization"] = authorization

    response = client.post("/sim/templates", json=template_payload(), headers=headers)

    assert response.status_code == 401
    assert _error_code(response) == "AUTH_INVALID"


def test_agent_key_cannot_use_runner_routes(client):
    response = client.post("/sim/templates", json=template_payload(), headers=agent_headers())

    assert response.status_code == 403
    assert _error_code(response) == "FORBIDDEN_FOR_KEY"


def test_keys_are_required_settings():
    from pydantic import ValidationError

    from loan_system.settings import LoanSettings

    with pytest.raises(ValidationError):
        LoanSettings(_env_file=None, loan_agent_key="", loan_runner_key="")
