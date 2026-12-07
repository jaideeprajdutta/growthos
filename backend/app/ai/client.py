"""Provider-independent AI clients.

Implemented over ``httpx`` so there are no hard dependencies on AI vendor SDKs:

- ``OpenAIClient`` — chat completions with JSON-schema structured outputs.
- ``AnthropicClient`` — messages API with forced tool-use for structured output.
- ``GeminiClient`` — generative language API with JSON response type + response schema.

Both return ``dict`` payloads plus token usage for transparency and logging.
"""

import json
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar

import httpx
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class AIError(Exception):
    """Raised when AI generation fails."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        # HTTP status from the provider, when the failure came from an API call.
        # The fallback chain uses it to tell quota exhaustion from a timeout.
        self.status_code = status_code


def openai_strict_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """Return a JSON schema OpenAI's strict structured-output mode accepts.

    Strict mode requires every object to set ``additionalProperties: false``
    and to list every property as required, including properties that have
    Pydantic defaults. The defaults still apply when the response is parsed.
    """

    def strictify(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and isinstance(node.get("properties"), dict):
                node["additionalProperties"] = False
                node["required"] = list(node["properties"].keys())
            for value in node.values():
                strictify(value)
        elif isinstance(node, list):
            for item in node:
                strictify(item)

    schema_dict = schema.model_json_schema()
    strictify(schema_dict)
    return schema_dict


_GEMINI_SCHEMA_KEYS = frozenset(
    {
        "type",
        "format",
        "properties",
        "required",
        "items",
        "enum",
        "description",
        "nullable",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
        "minProperties",
        "maxProperties",
        "minLength",
        "maxLength",
        "pattern",
        "anyOf",
    }
)
_GEMINI_DROPPED_KEYS = frozenset({"$defs", "title", "default", "additionalProperties"})


def gemini_response_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """Translate a Pydantic JSON schema into a Gemini ``responseSchema``.

    Gemini accepts only a subset of JSON Schema, so this translator:

    - inlines ``$ref``/``$defs`` references (Gemini does not resolve ours),
    - drops keywords Gemini rejects (``title``, ``default``,
      ``additionalProperties``, ``$defs``, ``$ref``),
    - rewrites ``Optional[X]`` (``anyOf`` with a null branch) to
      ``nullable: true`` on the concrete type,
    - lists every property of an object as ``required`` so the model fills the
      whole structure (Pydantic still applies defaults when fields are absent).
    """

    schema_dict = schema.model_json_schema()
    definitions = schema_dict.get("$defs") or {}

    def convert(node: Any, resolving: frozenset[str]) -> Any:
        if not isinstance(node, dict):
            return node

        ref = node.get("$ref")
        if isinstance(ref, str):
            name = ref.rsplit("/", 1)[-1]
            if name not in definitions or name in resolving:
                # Unsupported or recursive reference: fall back to a free-form
                # object rather than sending a $ref Gemini cannot resolve.
                return {"type": "object"}
            return convert(definitions[name], resolving | {name})

        any_of = node.get("anyOf")
        if isinstance(any_of, list) and any_of:
            concrete = [
                branch
                for branch in any_of
                if not (isinstance(branch, dict) and branch.get("type") == "null")
            ]
            if len(concrete) == 1 and len(concrete) != len(any_of):
                converted = convert(concrete[0], resolving)
                if isinstance(converted, dict):
                    converted["nullable"] = True
                    return converted
            converted = {
                key: value
                for key, value in node.items()
                if key in ("description",) or key in _GEMINI_SCHEMA_KEYS
            }
            converted["anyOf"] = [convert(branch, resolving) for branch in any_of]
            return converted

        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in _GEMINI_DROPPED_KEYS:
                continue
            if key not in _GEMINI_SCHEMA_KEYS:
                continue
            if key == "properties" and isinstance(value, dict):
                out["properties"] = {
                    name: convert(definition, resolving)
                    for name, definition in value.items()
                    if isinstance(definition, dict)
                }
            elif key == "items":
                out["items"] = convert(value, resolving)
            else:
                out[key] = value

        if out.get("type") is None and "properties" in out:
            out["type"] = "object"
        if out.get("type") == "object" and isinstance(out.get("properties"), dict) and out["properties"]:
            out["required"] = list(out["properties"].keys())
        return out

    return convert(schema_dict, frozenset())


@dataclass
class Usage:
    """Token usage reported by the provider."""

    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""


@dataclass
class StructuredResult(Generic[T]):
    """Result of a structured generation: parsed model + usage + provider model."""

    result: T
    usage: Usage
    model: str


class AIClient(Protocol):
    """Provider-independent interface for structured AI generation."""

    provider: str

    def generate_json(
        self,
        schema: type[T],
        prompt: str,
        system_prompt: str | None = None,
        timeout: float = 60.0,
    ) -> tuple[dict[str, Any], Usage]:
        """Generate a JSON object matching ``schema``; raises ``AIError`` on failure."""
        ...


class OpenAIClient:
    """OpenAI client using the Chat Completions API with JSON-schema outputs."""

    provider = "openai"

    def __init__(self, api_key: str, model: str, httpx_client: httpx.Client | None = None):
        self.api_key = api_key
        self.model = model
        self._httpx = httpx_client or httpx.Client(timeout=60.0)

    def generate_json(
        self,
        schema: type[T],
        prompt: str,
        system_prompt: str | None = None,
        timeout: float = 60.0,
    ) -> tuple[dict[str, Any], Usage]:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt or ""},
                {"role": "user", "content": prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": openai_strict_schema(schema), "strict": True},
            },
        }
        response = self._httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        if response.status_code != 200:
            raise AIError(f"OpenAI API error {response.status_code}: {response.text[:500]}", response.status_code)
        data = response.json()
        content = data["choices"][0]["message"].get("content") or ""
        usage = data.get("usage") or {}
        return json.loads(content), Usage(
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            model=data.get("model", self.model),
        )


class GeminiClient:
    """Google Gemini client using the Generative Language API JSON mode."""

    provider = "gemini"

    def __init__(self, api_key: str, model: str, httpx_client: httpx.Client | None = None):
        self.api_key = api_key
        self.model = model
        self._httpx = httpx_client or httpx.Client(timeout=60.0)

    def generate_json(
        self,
        schema: type[T],
        prompt: str,
        system_prompt: str | None = None,
        timeout: float = 60.0,
    ) -> tuple[dict[str, Any], Usage]:
        response = self._httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            json={
                "systemInstruction": {"parts": [{"text": system_prompt or ""}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseSchema": gemini_response_schema(schema),
                },
            },
            timeout=timeout,
        )
        if response.status_code != 200:
            raise AIError(f"Gemini API error {response.status_code}: {response.text[:500]}", response.status_code)
        data = response.json()
        parts = data.get("candidates") or [{}]
        text = ""
        for candidate in parts:
            for part in candidate.get("content", {}).get("parts") or []:
                if part.get("text"):
                    text = part.get("text") or ""
                    break
        if not text:
            raise AIError("Gemini API returned no JSON content.")
        usage_meta = data.get("usageMetadata") or {}
        return json.loads(text), Usage(
            input_tokens=usage_meta.get("promptTokenCount") or 0,
            output_tokens=usage_meta.get("candidatesTokenCount") or 0,
            model=data.get("modelVersion") or self.model,
        )


class AnthropicClient:
    """Anthropic client using the Messages API with forced tool-use structured output."""

    provider = "anthropic"

    def __init__(self, api_key: str, model: str, httpx_client: httpx.Client | None = None):
        self.api_key = api_key
        self.model = model
        self._httpx = httpx_client or httpx.Client(timeout=60.0)

    def generate_json(
        self,
        schema: type[T],
        prompt: str,
        system_prompt: str | None = None,
        timeout: float = 60.0,
    ) -> tuple[dict[str, Any], Usage]:
        payload = {
            "model": self.model,
            "max_tokens": 8192,
            "system": system_prompt or "",
            "messages": [{"role": "user", "content": prompt}],
            "tools": [
                {
                    "name": schema.__name__,
                    "description": schema.__doc__ or "Structured output.",
                    "input_schema": schema.model_json_schema(),
                }
            ],
            "tool_choice": {"type": "tool", "name": schema.__name__},
        }
        response = self._httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=timeout,
        )
        if response.status_code != 200:
            raise AIError(f"Anthropic API error {response.status_code}: {response.text[:500]}", response.status_code)
        data = response.json()
        for block in data.get("content", []):
            if block.get("type") == "tool_use":
                usage = data.get("usage") or {}
                return block.get("input") or {}, Usage(
                    input_tokens=usage.get("input_tokens", 0),
                    output_tokens=usage.get("output_tokens", 0),
                    model=data.get("model", self.model),
                )
        raise AIError("Anthropic API returned no tool_use block.")
