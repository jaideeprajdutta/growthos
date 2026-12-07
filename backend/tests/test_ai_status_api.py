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
    assert body["model_source"] in (None, "env", "default")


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
