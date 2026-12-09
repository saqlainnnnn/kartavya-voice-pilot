"""Template Borrowers and Borrower Clones (LLD §5.4 sim routes, D22)."""

from tests.seam_loan_api.conftest import runner_headers, template_payload


def _create_template(client, **overrides) -> str:
    response = client.post(
        "/sim/templates", json=template_payload(**overrides), headers=runner_headers()
    )
    assert response.status_code == 201, response.json()
    return response.json()["data"]["borrower_id"]


def _without_ids(borrower: dict) -> dict:
    """The borrower record with every generated id removed, for comparing a clone to its template."""

    def strip(value):
        if isinstance(value, dict):
            return {
                k: strip(v)
                for k, v in value.items()
                if k not in {"id", "borrower_id", "loan_id", "cloned_from_id", "is_template"}
            }
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    return strip(borrower)


def test_runner_creates_a_template_borrower(client):
    borrower_id = _create_template(client)

    response = client.get(f"/sim/borrowers/{borrower_id}", headers=runner_headers())

    assert response.status_code == 200
    borrower = response.json()["data"]
    assert borrower["is_template"] is True
    assert borrower["first_name"] == "Rahul"
    assert [e["seq"] for e in borrower["loans"][0]["emis"]] == [1, 2, 3, 4]
    assert len(borrower["loans"][0]["payments"]) == 2
    assert borrower["contact_attempts"] == [
        {"attempted_at": "2026-12-14T03:35:00Z", "connected": False, "call_id": None}
    ]
    assert borrower["dnc"] is False


def test_clone_copies_personal_details_loans_history_and_dnc_with_new_ids(client):
    template_id = _create_template(client, dnc=True)

    response = client.post(f"/sim/templates/{template_id}/clone", headers=runner_headers())

    assert response.status_code == 201
    clone_id = response.json()["data"]["borrower_id"]
    assert clone_id != template_id
    template = client.get(f"/sim/borrowers/{template_id}", headers=runner_headers()).json()["data"]
    clone = client.get(f"/sim/borrowers/{clone_id}", headers=runner_headers()).json()["data"]
    assert clone["is_template"] is False
    assert clone["cloned_from_id"] == template_id
    assert clone["loans"][0]["id"] != template["loans"][0]["id"]
    assert _without_ids(clone) == _without_ids(template)


def test_each_clone_is_a_separate_borrower(client):
    template_id = _create_template(client)

    first = client.post(f"/sim/templates/{template_id}/clone", headers=runner_headers())
    second = client.post(f"/sim/templates/{template_id}/clone", headers=runner_headers())

    assert first.json()["data"]["borrower_id"] != second.json()["data"]["borrower_id"]


def test_cloning_an_unknown_or_non_template_borrower_is_not_found(client):
    template_id = _create_template(client)
    clone_id = client.post(f"/sim/templates/{template_id}/clone", headers=runner_headers()).json()[
        "data"
    ]["borrower_id"]

    unknown = client.post(
        "/sim/templates/00000000-0000-4000-8000-000000000000/clone", headers=runner_headers()
    )
    of_a_clone = client.post(f"/sim/templates/{clone_id}/clone", headers=runner_headers())

    for response in (unknown, of_a_clone):
        assert response.status_code == 404
        assert response.json()["ok"] is False
        assert response.json()["error"]["code"] == "NOT_FOUND"


def test_invalid_template_is_refused_with_validation_error(client):
    response = client.post(
        "/sim/templates", json=template_payload(mobile="12345"), headers=runner_headers()
    )

    assert response.status_code == 422
    assert response.json()["ok"] is False
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
