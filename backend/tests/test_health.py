def test_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert "commit" in payload


def test_readiness_reports_schema_state(client):
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    # Tests build the schema without Alembic, so the revision is unknown here.
    assert payload["migration"] == "unknown"
    assert "commit" in payload
