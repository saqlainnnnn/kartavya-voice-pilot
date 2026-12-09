def test_health_answers_with_the_envelope_through_http(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"ok": True, "data": {"status": "up"}}
