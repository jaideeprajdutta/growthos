"""Global error-handling, request-id and secret-sanitisation tests."""

from unittest.mock import patch

from app.ai.client import AIError
from app.ai.registry import AIUnavailableError


def _company(client):
    return client.post("/api/v1/companies", json={"name": "Error Co"}).json()


def test_api_responses_carry_a_request_id_and_are_not_cacheable(client):
    response = client.get("/api/v1/companies")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"]


def test_authentication_error_includes_request_id(client):
    client.app.dependency_overrides.clear()
    response = client.get("/api/v1/companies")
    assert response.status_code == 401
    body = response.json()
    assert body["detail"] == "Authentication required"
    assert body["requestId"] == response.headers["X-Request-ID"]


def test_ai_provider_error_is_not_exposed_to_users(client):
    company = _company(client)
    secret = "Groq API error 401: sk-verysecret123 Bearer abc.def"
    with patch("app.intelligence.report.generate_structured", side_effect=AIError(secret, 401)):
        response = client.post(f"/api/v1/companies/{company['id']}/intelligence/generate")
    assert response.status_code == 503
    body = response.json()
    assert body["detail"] == "The AI request could not be completed. Please try again."
    assert "sk-" not in body["detail"]
    assert "Groq" not in body["detail"]
    assert body["requestId"] == response.headers["X-Request-ID"]


def test_safe_unavailable_message_is_preserved(client):
    company = _company(client)
    with patch(
        "app.intelligence.report.generate_structured",
        side_effect=AIUnavailableError("AI is temporarily unavailable. Please try again later."),
    ):
        response = client.post(f"/api/v1/companies/{company['id']}/intelligence/generate")
    assert response.status_code == 503
    assert response.json()["detail"] == "AI is temporarily unavailable. Please try again later."


def test_provider_error_sanitiser_redacts_credentials():
    from app.ai.client import sanitize_provider_error

    cleaned = sanitize_provider_error("key sk-abc123456789 token Bearer xyz.123 secret=topvalue")
    assert "sk-abc" not in cleaned
    assert "xyz.123" not in cleaned
    assert "topvalue" not in cleaned
    assert "[redacted]" in cleaned


def test_unhandled_exception_is_generic_and_traceable(client, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    def explode(*args, **kwargs):
        raise RuntimeError("internal path C:/secret and token sk-leak123456")

    monkeypatch.setattr("app.api.v1.companies.company_repository.list_companies", explode)
    # The fixture's dependency overrides remain on the app; this client just
    # lets the exception handler produce a response instead of re-raising.
    safe_client = TestClient(app, raise_server_exceptions=False)
    response = safe_client.get("/api/v1/companies")
    assert response.status_code == 500
    body = response.json()
    assert body["detail"] == "Something went wrong. Please try again."
    assert body["requestId"] == response.headers["X-Request-ID"]
    assert "secret" not in response.text
    assert "sk-leak" not in response.text
