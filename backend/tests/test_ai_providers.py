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
)
from app.ai.service import get_ai_client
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


def _clear_caches(monkeypatch, keys: dict[str, str], models: dict[str, str], order: list[str]):
    monkeypatch.setattr(settings, "ai_provider", "")
    monkeypatch.setattr(settings, "ai_model", "")
    monkeypatch.setattr(settings, "ai_provider_keys", keys)
    monkeypatch.setattr(settings, "ai_provider_models", models)
    monkeypatch.setattr(settings, "ai_fallback_order", order)
    monkeypatch.setattr(settings, "ai_disabled_providers", frozenset())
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
        keys={"groq": "g", "gemini": "x"},
        models={},  # Groq has no default model and must not invent one
        order=["groq", "gemini"],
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
