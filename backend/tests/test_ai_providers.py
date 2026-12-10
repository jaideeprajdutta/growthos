"""Multi-provider AI adapters and provider-chain configuration."""

from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from app.ai.client import (
    AIError,
    CloudflareClient,
    CohereClient,
    GroqClient,
    NvidiaClient,
    SambaNovaClient,
    parse_json_content,
)
from app.ai.service import (
    describe_model,
    get_ai_client,
    provider_eligible,
    provider_tier,
)
from app.core.config import settings


class Strict(BaseModel):
    answer: int


def _fake_response(payload, status_code=200):
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = payload
    response.text = "provider error"
    return response


OPENAI_COMPATIBLE_OK = {
    "choices": [{"message": {"content": '{"answer": 3}'}}],
    "usage": {"prompt_tokens": 5, "completion_tokens": 2},
    "model": "served-model",
}


@pytest.mark.parametrize(
    ("factory", "expected_url"),
    [
        (
            lambda http: GroqClient(api_key="k", model="groq-model", httpx_client=http),
            "https://api.groq.com/openai/v1/chat/completions",
        ),
        (
            lambda http: SambaNovaClient(api_key="k", model="samba-model", httpx_client=http),
            "https://api.sambanova.ai/v1/chat/completions",
        ),
        (
            lambda http: NvidiaClient(api_key="k", model="nvidia-model", httpx_client=http),
            "https://integrate.api.nvidia.com/v1/chat/completions",
        ),
        (
            lambda http: CloudflareClient(
                api_key="k", model="cf-model", account_id="acct-123", httpx_client=http
            ),
            "https://api.cloudflare.com/client/v4/accounts/acct-123/ai/v1/chat/completions",
        ),
    ],
)
def test_openai_compatible_providers_use_their_endpoint_and_json_mode(factory, expected_url):
    http = MagicMock()
    http.post.return_value = _fake_response(OPENAI_COMPATIBLE_OK)
    client = factory(http)

    raw, usage = client.generate_json(Strict, "prompt")

    assert raw == {"answer": 3}
    assert usage.input_tokens == 5
    assert http.post.call_args.args[0] == expected_url
    sent = http.post.call_args.kwargs["json"]
    # JSON mode + schema in the prompt, never a fabricated json_schema mode.
    assert sent["response_format"] == {"type": "json_object"}
    assert "JSON schema" in sent["messages"][1]["content"]


def test_prompt_structured_mode_omits_response_format():
    http = MagicMock()
    http.post.return_value = _fake_response(OPENAI_COMPATIBLE_OK)
    client = GroqClient(api_key="k", model="groq-model", httpx_client=http, structured_mode="prompt")

    client.generate_json(Strict, "prompt")

    sent = http.post.call_args.kwargs["json"]
    assert "response_format" not in sent
    assert "JSON schema" in sent["messages"][1]["content"]


def test_cohere_client_parses_v2_chat_response():
    http = MagicMock()
    http.post.return_value = _fake_response(
        {
            "message": {"content": [{"type": "text", "text": '{"answer": 4}'}]},
            "usage": {"tokens": {"input_tokens": 3, "output_tokens": 2}},
            "model": "cohere-model",
        }
    )
    client = CohereClient(api_key="k", model="cohere-model", httpx_client=http)

    raw, usage = client.generate_json(Strict, "prompt")

    assert raw == {"answer": 4}
    assert (usage.input_tokens, usage.output_tokens, usage.model) == (3, 2, "cohere-model")
    assert http.post.call_args.args[0] == "https://api.cohere.com/v2/chat"
    assert http.post.call_args.kwargs["json"]["response_format"] == {"type": "json_object"}


def test_cohere_invalid_response_is_an_ai_error():
    http = MagicMock()
    http.post.return_value = _fake_response({"unexpected": True})
    client = CohereClient(api_key="k", model="cohere-model", httpx_client=http)

    with pytest.raises(AIError):
        client.generate_json(Strict, "prompt")


def _clear_caches(
    monkeypatch,
    keys: dict[str, str],
    models: dict[str, str],
    order: list[str],
    environment: str = "development",
):
    monkeypatch.setattr(settings, "ai_provider", "")
    monkeypatch.setattr(settings, "ai_model", "")
    monkeypatch.setattr(settings, "ai_provider_keys", keys)
    monkeypatch.setattr(settings, "ai_provider_models", models)
    monkeypatch.setattr(settings, "ai_fallback_order", order)
    monkeypatch.setattr(settings, "ai_disabled_providers", frozenset())
    monkeypatch.setattr(settings, "environment", environment)
    monkeypatch.setattr(settings, "cloudflare_account_id", "acct-123")
    get_ai_client.cache_clear()


def test_provider_tiers_match_current_eligibility():
    assert provider_tier("gemini") == "production"
    assert provider_tier("groq") == "production"
    assert provider_tier("cloudflare") == "production"
    assert provider_tier("nvidia") == "development"
    assert provider_tier("cohere") == "trial"
    assert provider_tier("sambanova") == "disabled"
    assert provider_tier("openai") == "paid"


def test_production_pool_excludes_trial_development_and_paid():
    assert provider_eligible("gemini", "production")
    assert provider_eligible("groq", "production")
    assert provider_eligible("cloudflare", "production")
    assert not provider_eligible("nvidia", "production")
    assert not provider_eligible("cohere", "production")
    assert not provider_eligible("sambanova", "production")
    assert not provider_eligible("openai", "production")
    assert not provider_eligible("anthropic", "production")
    assert not provider_eligible("cohere", "production")
    assert not provider_eligible("nvidia", "production")
    assert provider_eligible("openai", "development")
    assert provider_eligible("cohere", "development")
    assert provider_eligible("nvidia", "development")
    assert not provider_eligible("sambanova", "development")


@pytest.mark.parametrize("provider", ["openai", "anthropic", "cohere", "nvidia", "sambanova"])
def test_non_pool_providers_cannot_enter_production_through_any_override(monkeypatch, provider):
    """AI_PROVIDER + AI_FALLBACK_ORDER + key + model must not activate them."""
    _clear_caches(
        monkeypatch,
        keys={provider: "key", "gemini": "key"},
        models={provider: "some-model"},
        order=[provider, "gemini"],
        environment="production",
    )
    monkeypatch.setattr(settings, "ai_provider", provider)  # AI_PROVIDER override
    try:
        assert get_ai_client().providers == ["gemini"]
    finally:
        get_ai_client.cache_clear()


@pytest.mark.parametrize("provider", ["openai", "cohere", "nvidia", "sambanova"])
def test_production_with_only_a_non_pool_provider_fails_closed(monkeypatch, provider):
    _clear_caches(
        monkeypatch,
        keys={provider: "key"},
        models={provider: "some-model"},
        order=[provider],
        environment="production",
    )
    monkeypatch.setattr(settings, "ai_provider", provider)
    try:
        assert get_ai_client() is None
    finally:
        get_ai_client.cache_clear()


def test_ai_model_and_legacy_key_cannot_activate_a_paid_provider(monkeypatch):
    _clear_caches(
        monkeypatch,
        keys={"openai": "legacy-key"},
        models={},
        order=["openai"],
        environment="production",
    )
    monkeypatch.setattr(settings, "ai_provider", "openai")
    monkeypatch.setattr(settings, "ai_model", "gpt-4o-mini")
    try:
        assert get_ai_client() is None
    finally:
        get_ai_client.cache_clear()


def test_paid_and_trial_providers_remain_available_in_development(monkeypatch):
    _clear_caches(
        monkeypatch,
        keys={"openai": "key", "cohere": "key", "nvidia": "key"},
        models={"cohere": "cohere-model", "nvidia": "nvidia-model"},
        order=["openai", "cohere", "nvidia"],
        environment="development",
    )
    try:
        assert get_ai_client().providers == ["openai", "cohere", "nvidia"]
    finally:
        get_ai_client.cache_clear()


def test_valid_gemini_configuration_resolves_a_retired_model(monkeypatch):
    _clear_caches(
        monkeypatch,
        keys={"gemini": "test-key"},
        models={},
        order=["gemini"],
        environment="production",
    )
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    monkeypatch.setattr(settings, "ai_model", "gemini-2.5-flash")
    try:
        client = get_ai_client()
        assert client is not None
        assert client.providers == ["gemini"]
        assert client.model == "gemini-3.6-flash"
        diagnostics = describe_model("gemini")
        assert diagnostics["requested"] == "gemini-2.5-flash"
        assert diagnostics["model"] == "gemini-3.6-flash"
        assert "retired" in (diagnostics["note"] or "")
    finally:
        get_ai_client.cache_clear()


def test_missing_gemini_credentials_means_not_configured(monkeypatch):
    _clear_caches(monkeypatch, keys={}, models={}, order=["gemini"], environment="production")
    monkeypatch.setattr(settings, "ai_provider", "gemini")
    try:
        assert get_ai_client() is None
    finally:
        get_ai_client.cache_clear()


def test_invalid_provider_never_creates_a_client(monkeypatch):
    _clear_caches(monkeypatch, keys={}, models={}, order=["not-a-provider"], environment="production")
    monkeypatch.setattr(settings, "ai_provider", "not-a-provider")
    try:
        assert get_ai_client() is None
    finally:
        get_ai_client.cache_clear()


def test_default_fallback_order_is_the_production_pool():
    assert settings.ai_fallback_order == ["gemini", "groq", "cloudflare"]


def test_production_chain_contains_only_the_zero_cost_pool(monkeypatch):
    _clear_caches(
        monkeypatch,
        keys={name: "key" for name in ("gemini", "groq", "cloudflare", "nvidia", "cohere", "sambanova")},
        models={
            "groq": "groq-model",
            "cloudflare": "cf-model",
            "nvidia": "nvidia-model",
            "cohere": "cohere-model",
            "sambanova": "samba-model",
        },
        order=["gemini", "groq", "cloudflare", "nvidia", "cohere", "sambanova"],
        environment="production",
    )
    try:
        assert get_ai_client().providers == ["gemini", "groq", "cloudflare"]
    finally:
        get_ai_client.cache_clear()


def test_development_chain_allows_nvidia_and_cohere_but_not_sambanova(monkeypatch):
    _clear_caches(
        monkeypatch,
        keys={"gemini": "key", "nvidia": "key", "cohere": "key", "sambanova": "key"},
        models={"nvidia": "nvidia-model", "cohere": "cohere-model", "sambanova": "samba-model"},
        order=["gemini", "nvidia", "cohere", "sambanova"],
        environment="development",
    )
    try:
        assert get_ai_client().providers == ["gemini", "nvidia", "cohere"]
    finally:
        get_ai_client.cache_clear()


def test_configured_providers_keep_priority_order(monkeypatch):
    _clear_caches(
        monkeypatch,
        keys={"groq": "g", "gemini": "x", "cohere": "c"},
        models={"groq": "groq-model", "cohere": "cohere-model"},
        order=["gemini", "groq", "cohere"],
    )
    try:
        client = get_ai_client()
        assert client.providers == ["gemini", "groq", "cohere"]
    finally:
        get_ai_client.cache_clear()


def test_provider_without_model_is_skipped(monkeypatch):
    _clear_caches(
        monkeypatch,
        keys={"nvidia": "key", "gemini": "x"},
        models={},  # No verified default exists for NVIDIA: never invent one
        order=["nvidia", "gemini"],
        environment="development",
    )
    try:
        client = get_ai_client()
        assert client.providers == ["gemini"]
    finally:
        get_ai_client.cache_clear()


def test_disabled_provider_is_skipped(monkeypatch):
    _clear_caches(
        monkeypatch,
        keys={"groq": "g", "gemini": "x"},
        models={"groq": "groq-model"},
        order=["groq", "gemini"],
    )
    monkeypatch.setattr(settings, "ai_disabled_providers", frozenset({"groq"}))
    try:
        assert get_ai_client().providers == ["gemini"]
    finally:
        get_ai_client.cache_clear()


def test_cloudflare_requires_account_id(monkeypatch):
    _clear_caches(
        monkeypatch,
        keys={"cloudflare": "token"},
        models={"cloudflare": "cf-model"},
        order=["cloudflare"],
    )
    monkeypatch.setattr(settings, "cloudflare_account_id", "")
    try:
        assert get_ai_client() is None
    finally:
        get_ai_client.cache_clear()


def test_parse_json_content_accepts_plain_fenced_and_prose_wrapped_objects():
    assert parse_json_content('{"answer": 1}') == {"answer": 1}
    assert parse_json_content('```json\n{"answer": 2}\n```') == {"answer": 2}
    assert parse_json_content('Here is the result:\n{"answer": 3}\nThanks') == {"answer": 3}


def test_parse_json_content_rejects_non_json():
    with pytest.raises(ValueError):
        parse_json_content("not json at all")
