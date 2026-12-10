"""AI status route tests (app/api/v1/ai.py)."""

from app.ai import service as ai_service
from app.core.config import settings


def test_ai_status_reports_configuration(client):
    response = client.get("/api/v1/ai/status")
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["configured"], bool)
    assert "provider" in body
    assert "model" in body
    assert body["model_source"] in (None, "env", "provider-env", "default")


class FakeStatusClient:
    model = "gemini-3.6-flash"

    def capabilities(self):
        return {"gemini": ["text", "vision"], "groq": ["text"]}

    def tiers(self):
        return {"gemini": "production", "groq": "development"}

    def health(self):
        return {
            "gemini": {
                "circuitOpen": False,
                "calls": 3,
                "failures": 1,
                "lastFailure": "quota",
                "lastLatencyMs": 120.5,
                "lastError": "429 quota exceeded",
            },
            "groq": {"circuitOpen": True, "calls": 1, "failures": 1},
        }


def test_ai_status_exposes_provider_health_without_secrets(client, monkeypatch):
    monkeypatch.setattr("app.api.v1.ai.get_ai_client", lambda: FakeStatusClient())

    body = client.get("/api/v1/ai/status").json()

    assert body["configured"] is True
    assert body["provider"] == "gemini"
    assert body["fallbackOrder"] == ["gemini", "groq"]
    assert body["providers"][0]["name"] == "gemini"
    assert body["providers"][0]["capabilities"] == ["text", "vision"]
    assert body["providers"][0]["lastError"] == "429 quota exceeded"
    assert body["providers"][0]["tier"] == "production"
    assert body["providers"][1]["tier"] == "development"
    assert body["providers"][1]["circuitOpen"] is True
    assert "api_key" not in str(body).lower()


def test_resolve_model_prefers_explicit_env_over_default(monkeypatch):
    monkeypatch.setattr(settings, "ai_model", "gemini-3.6-flash")
    assert ai_service.resolve_model("gemini") == ("gemini-3.6-flash", "env")


def test_resolve_model_does_not_apply_the_primary_model_to_fallbacks(monkeypatch):
    """AI_MODEL names the preferred provider's model; other providers keep theirs."""
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "ai_model", "gemini-3.6-flash")

    assert ai_service.resolve_model("gemini") == ("gemini-3.6-flash", "env")
    assert ai_service.resolve_model("openai") == (ai_service._DEFAULT_MODELS["openai"], "default")


def test_resolve_model_falls_back_to_provider_default(monkeypatch):
    monkeypatch.setattr(settings, "ai_model", "")
    model, source = ai_service.resolve_model("gemini")
    assert source == "default"
    assert model == ai_service._DEFAULT_MODELS["gemini"]


def test_resolve_model_maps_retired_gemini_to_current_model(monkeypatch):
    """A stale AI_MODEL that Gemini retired must resolve to a working model."""
    monkeypatch.setattr(settings, "ai_model", "gemini-2.5-flash")
    assert ai_service.resolve_model("gemini") == ("gemini-3.6-flash", "env")


def test_resolve_model_keeps_valid_env_override(monkeypatch):
    monkeypatch.setattr(settings, "ai_model", "gemini-3.8-flash")
    assert ai_service.resolve_model("gemini") == ("gemini-3.8-flash", "env")


def test_describe_model_explains_a_retired_gemini_substitution(monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "ai_model", "gemini-2.5-flash")
    diagnostics = ai_service.describe_model("gemini")
    assert diagnostics == {
        "model": "gemini-3.6-flash",
        "source": "env",
        "requested": "gemini-2.5-flash",
        "note": (
            "The configured Gemini model gemini-2.5-flash is retired for new API keys; "
            "GrowthOS uses gemini-3.6-flash instead."
        ),
    }
