"""AI client and structured-output tests (app/ai/*)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from pydantic import BaseModel

from app.ai.client import (
    AIError,
    AnthropicClient,
    GeminiClient,
    OpenAIClient,
    Usage,
    gemini_response_schema,
)
from app.ai.service import get_ai_client
from app.ai.structured import generate_structured


class Strict(BaseModel):
    answer: int


def _fake_response(payload, status_code=200):
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = payload
    return response


def test_openai_client_generates_json():
    http = MagicMock()
    http.post.return_value = _fake_response(
        {"choices": [{"message": {"content": '{"answer": 42}'}}], "usage": {"prompt_tokens": 3, "completion_tokens": 4}}
    )
    client = OpenAIClient(api_key="k", model="m", httpx_client=http)
    raw, usage = client.generate_json(Strict, "prompt")
    assert raw == {"answer": 42}
    assert usage.input_tokens == 3
    assert usage.output_tokens == 4


def test_openai_client_raises_on_error():
    http = MagicMock()
    http.post.return_value = _fake_response({"error": "nope"}, status_code=500)
    client = OpenAIClient(api_key="k", model="m", httpx_client=http)
    with pytest.raises(AIError):
        client.generate_json(Strict, "prompt")


def test_anthropic_client_generates_json_via_tool_use():
    http = MagicMock()
    http.post.return_value = _fake_response(
        {"content": [{"type": "tool_use", "input": {"answer": 7}}], "usage": {"input_tokens": 1, "output_tokens": 2}}
    )
    client = AnthropicClient(api_key="k", model="m", httpx_client=http)
    raw, usage = client.generate_json(Strict, "prompt")
    assert raw == {"answer": 7}
    assert usage.output_tokens == 2


def test_gemini_client_generates_json():
    http = MagicMock()
    http.post.return_value = _fake_response(
        {
            "candidates": [{"content": {"parts": [{"text": '{"answer": 9}'}]}}],
            "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 3},
            "modelVersion": "gemini-2.5-flash",
        }
    )
    client = GeminiClient(api_key="k", model="gemini-2.5-flash", httpx_client=http)
    raw, usage = client.generate_json(Strict, "prompt", system_prompt="answer in one word")
    assert raw == {"answer": 9}
    assert usage.input_tokens == 2
    assert usage.output_tokens == 3
    assert usage.model == "gemini-2.5-flash"


def test_gemini_client_raises_on_error():
    http = MagicMock()
    http.post.return_value = _fake_response({"error": "nope"}, status_code=400)
    client = GeminiClient(api_key="k", model="gemini-2.5-flash", httpx_client=http)
    with pytest.raises(AIError):
        client.generate_json(Strict, "prompt")


class _PayloadWithoutRequired(BaseModel):
    """Reproduces the production payloads: every field has a default."""

    summary: str = ""
    count: int = 0


class _Child(BaseModel):
    value: str


class _PayloadWithRefs(BaseModel):
    child: _Child
    mapping: dict[str, str]
    note: str | None = None


def test_gemini_response_schema_requires_properties_without_required():
    """Regression: schemas with no `required` used to raise TypeError.

    The production payloads (intelligence, diagnostics, opportunities) all have
    defaulted fields, so ``schema_dict.get("required")`` is empty and the old
    translator called ``.keys()`` on a list:

        TypeError: 'list' object has no attribute 'keys'
    """
    schema = gemini_response_schema(_PayloadWithoutRequired)
    assert schema["type"] == "object"
    assert schema["required"] == ["summary", "count"]


def test_gemini_response_schema_inlines_refs_and_strips_unsupported_keywords():
    """Gemini rejects $ref/$defs, additionalProperties, title and default."""
    schema = gemini_response_schema(_PayloadWithRefs)

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                assert key not in ("$ref", "$defs", "title", "default", "additionalProperties"), key
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(schema)

    child = schema["properties"]["child"]
    assert child["type"] == "object"
    assert child["required"] == ["value"]
    assert schema["properties"]["mapping"]["type"] == "object"
    note = schema["properties"]["note"]
    assert note["type"] == "string"
    assert note["nullable"] is True


def test_gemini_client_sends_translated_response_schema():
    """The request body must carry the translated schema, not Pydantic's raw one."""
    http = MagicMock()
    http.post.return_value = _fake_response(
        {
            "candidates": [{"content": {"parts": [{"text": '{"summary":"s","count":1}'}]}}],
            "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 2},
        }
    )
    client = GeminiClient(api_key="k", model="gemini-2.5-flash", httpx_client=http)
    raw, usage = client.generate_json(_PayloadWithoutRequired, "prompt")
    assert raw == {"summary": "s", "count": 1}
    assert usage.input_tokens == 1

    sent = http.post.call_args.kwargs["json"]
    response_schema = sent["generationConfig"]["responseSchema"]
    assert response_schema["required"] == ["summary", "count"]
    assert "$defs" not in response_schema


def test_generate_structured_validates_and_retries(monkeypatch):
    monkeypatch.setattr("app.ai.structured.time.sleep", lambda seconds: None)
    client = MagicMock()
    client.generate_json.side_effect = [({}, Usage(1, 1, "m")), ({"answer": 5}, Usage(2, 3, "test-model"))]
    result = generate_structured(Strict, "prompt", client=client)
    assert result.result.answer == 5
    assert result.model == "test-model"
    assert client.generate_json.call_count == 2
    prompts = [call.args[1] for call in client.generate_json.call_args_list]
    assert "rejected" not in prompts[0]
    # The retry carries the rejection forward instead of repeating the prompt.
    assert "rejected" in prompts[1]
    assert "corrected JSON" in prompts[1]


def test_generate_structured_raises_without_client(monkeypatch):
    monkeypatch.setattr("app.ai.structured.get_ai_client", lambda: None)
    with pytest.raises(AIError):
        generate_structured(Strict, "prompt")


def test_generate_structured_raises_after_retries(monkeypatch):
    monkeypatch.setattr("app.ai.structured.time.sleep", lambda seconds: None)
    client = MagicMock()
    client.generate_json.side_effect = AIError("boom")
    with pytest.raises(AIError):
        generate_structured(Strict, "prompt", client=client, retries=2)


def test_get_ai_client_none_when_not_configured(monkeypatch):
    monkeypatch.setattr("app.ai.service.settings.ai_provider", "")
    monkeypatch.setattr("app.ai.service.settings.ai_api_key", "")
    get_ai_client.cache_clear()
    try:
        assert get_ai_client() is None
    finally:
        get_ai_client.cache_clear()


@pytest.mark.parametrize(
    "factory",
    [
        lambda http: OpenAIClient(api_key="k", model="m", httpx_client=http),
        lambda http: AnthropicClient(api_key="k", model="m", httpx_client=http),
        lambda http: GeminiClient(api_key="k", model="gemini-3.6-flash", httpx_client=http),
    ],
)
def test_transport_timeouts_become_classified_ai_errors(factory):
    """A timeout must be transient, not an unclassified provider bug."""
    http = MagicMock()
    http.post.side_effect = httpx.ReadTimeout("timed out")
    client = factory(http)

    with pytest.raises(AIError) as error:
        client.generate_json(Strict, "prompt")

    assert error.value.status_code == 504
    assert "timed out" in str(error.value)


def test_connection_failures_become_retryable_ai_errors():
    http = MagicMock()
    http.post.side_effect = httpx.ConnectError("connection refused")
    client = OpenAIClient(api_key="k", model="m", httpx_client=http)

    with pytest.raises(AIError) as error:
        client.generate_json(Strict, "prompt")

    assert error.value.status_code == 503


def test_usage_dataclass_defaults():
    assert Usage().input_tokens == 0
    assert isinstance(SimpleNamespace(), SimpleNamespace)
