from fastapi.testclient import TestClient

from loan_system.app import create_app
from loan_system.settings import LoanSettings


def test_health_answers_with_the_envelope_through_http():
    client = TestClient(create_app(LoanSettings()))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"ok": True, "data": {"status": "up"}}
