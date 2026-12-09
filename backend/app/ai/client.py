"""Provider-independent AI clients.

Implemented over ``httpx`` so there are no hard dependencies on AI vendor SDKs:

- ``OpenAIClient`` — chat completions with JSON-schema structured outputs.
- ``AnthropicClient`` — messages API with forced tool-use for structured output.
- ``GeminiClient`` — generative language API with JSON response type + response schema.

Both return ``dict`` payloads plus token usage for transparency and logging.
"""

import base64
import json
import re
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar

import httpx
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

# A strategy generation returns several nested objects; a small provider default
# truncates reasoning models before their final answer. 8192 matches the
# Anthropic adapter and is accepted by the free-tier providers used here.
MAX_COMPLETION_TOKENS = 8192

# -- Image input -------------------------------------------------------------
#
# Only formats every supported provider accepts are allowed, so a vision
# request can safely fall back between providers. Limits are deliberately
# conservative: Anthropic rejects images over 5 MB, and huge dimensions waste
# tokens on every provider.

ALLOWED_IMAGE_MIME_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
MAX_IMAGE_BYTES = 5_000_000
MAX_IMAGE_DIMENSION = 8000
MIN_IMAGE_DIMENSION = 8
MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGES_PER_REQUEST = 8


@dataclass(frozen=True)
class ImageInput:
    """One image sent to a vision model, with optional document attribution."""

    data: bytes
    mime_type: str
    #: 1-based page number when the image came from a document.
    page: int | None = None
    #: 1-based position of the image within its page.
    index: int | None = None
    #: Human-readable origin, e.g. the embedded object name.
    label: str | None = None


def sniff_image_mime(data: bytes) -> str | None:
    """Return the image MIME type from magic bytes, or ``None`` when unknown."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _png_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 24 or data[12:16] != b"IHDR":
        return None
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


_JPEG_SOF_MARKERS = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bgsk_[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{8,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._-]+", re.IGNORECASE),
    re.compile(r"(?i)\b(api[_-]?key|token|authorization|secret)\b\s*[:=]\s*[\"']?[^\s\"',}]+"),
)


def sanitize_provider_error(text: str | None, limit: int = 300) -> str:
    """Redact credential-shaped text from a provider error before logging it."""
    cleaned = str(text or "")
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[redacted]", cleaned)
    cleaned = " ".join(cleaned.split())
    return cleaned[:limit]


def _jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    position = 2
    while position + 4 <= len(data):
        if data[position] != 0xFF:
            position += 1
            continue
        marker = data[position + 1]
        if marker == 0xFF:
            position += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            position += 2
            continue
        if marker == 0xD9:
            return None
        length = int.from_bytes(data[position + 2 : position + 4], "big")
        if length < 2:
            return None
        if marker in _JPEG_SOF_MARKERS and position + 9 <= len(data):
            height = int.from_bytes(data[position + 5 : position + 7], "big")
            width = int.from_bytes(data[position + 7 : position + 9], "big")
            return width, height
        position += 2 + length
    return None


def _webp_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 30:
        return None
    chunk = data[12:16]
    if chunk == b"VP8X":
        return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
    if chunk == b"VP8 ":
        if data[23:26] != b"\x9d\x01\x2a":
            return None
        width = int.from_bytes(data[26:28], "little") & 0x3FFF
        height = int.from_bytes(data[28:30], "little") & 0x3FFF
        return width, height
    if chunk == b"VP8L":
        if data[20] != 0x2F:
            return None
        bits = data[21:25]
        width = 1 + (((bits[1] & 0x3F) << 8) | bits[0])
        height = 1 + (((bits[3] & 0x0F) << 10) | (bits[2] << 2) | ((bits[1] & 0xC0) >> 6))
        return width, height
    return None


def image_dimensions(data: bytes, mime_type: str) -> tuple[int, int] | None:
    """Read image dimensions from the container header (no decode, no Pillow)."""
    if mime_type == "image/png":
        return _png_dimensions(data)
    if mime_type == "image/jpeg":
        return _jpeg_dimensions(data)
    if mime_type == "image/webp":
        return _webp_dimensions(data)
    return None


def validate_image(image: ImageInput) -> tuple[int, int]:
    """Enforce MIME, byte-size and dimension limits; return ``(width, height)``.

    Raises ``AIError`` with a user-safe message when the image is not usable.
    """
    if not image.data:
        raise AIError("Image is empty.")
    declared = (image.mime_type or "").strip().lower()
    if declared not in ALLOWED_IMAGE_MIME_TYPES:
        raise AIError("Unsupported image type. Use PNG, JPEG or WebP.")
    detected = sniff_image_mime(image.data)
    if detected is None:
        raise AIError("Image data is not a recognised PNG, JPEG or WebP file.")
    if detected != declared:
        raise AIError(f"Image content is {detected}, not the declared {declared}.")
    if len(image.data) > MAX_IMAGE_BYTES:
        raise AIError(f"Image is too large ({len(image.data)} bytes; the limit is {MAX_IMAGE_BYTES}).")
    dimensions = image_dimensions(image.data, declared)
    if dimensions is None:
        raise AIError("Image dimensions could not be read.")
    width, height = dimensions
    if width < MIN_IMAGE_DIMENSION or height < MIN_IMAGE_DIMENSION:
        raise AIError(f"Image is too small ({width}x{height}).")
    if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
        raise AIError(f"Image is too large ({width}x{height}; the limit is {MAX_IMAGE_DIMENSION} per side).")
    if width * height > MAX_IMAGE_PIXELS:
        raise AIError(f"Image has too many pixels ({width}x{height}).")
    return width, height


def _validated_images(images: list[ImageInput] | None) -> list[ImageInput]:
    prepared = list(images or [])
    if len(prepared) > MAX_IMAGES_PER_REQUEST:
        raise AIError(f"At most {MAX_IMAGES_PER_REQUEST} images can be sent in one request.")
    for image in prepared:
        validate_image(image)
    return prepared


def _image_base64(image: ImageInput) -> str:
    return base64.b64encode(image.data).decode("ascii")


def _image_data_url(image: ImageInput) -> str:
    return f"data:{image.mime_type};base64,{_image_base64(image)}"


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def parse_json_content(content: str):
    """Parse JSON from a model response, tolerating markdown fences or prose.

    Some providers ignore JSON mode and wrap the object in ```json fences or a
    short preface. Extracting the object is a format repair, not a content
    change: the caller still validates it against the Pydantic schema.
    """
    text = (content or "").strip()
    if not text:
        raise ValueError("empty JSON content")
    fence = _JSON_FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start : end + 1])
        raise


class AIError(Exception):
    """Raised when AI generation fails."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        # HTTP status from the provider, when the failure came from an API call.
        # The fallback chain uses it to tell quota exhaustion from a timeout.
        self.status_code = status_code


def _post_json(
    http: httpx.Client,
    provider: str,
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout: float,
) -> httpx.Response:
    """POST with transport failures turned into classified ``AIError``s.

    A read timeout or dropped connection is transient: without this it escapes
    as a generic exception, is recorded as ``unknown`` and is never retried.
    """
    try:
        return http.post(url, headers=headers, json=payload, timeout=timeout)
    except httpx.TimeoutException as exc:
        raise AIError(f"{provider} request timed out after {timeout:g}s.", 504) from exc
    except httpx.TransportError as exc:
        raise AIError(f"{provider} connection failed.", 503) from exc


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
    #: Name of the provider that actually served the request (set by the
    #: fallback chain so image evidence can record where it came from).
    provider: str = ""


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
        images: list[ImageInput] | None = None,
    ) -> tuple[dict[str, Any], Usage]:
        """Generate a JSON object matching ``schema``; raises ``AIError`` on failure.

        ``images`` adds image input for vision-capable models. Each provider
        receives its own payload shape (data URLs for OpenAI, base64 source
        blocks for Anthropic, inline data parts for Gemini).
        """
        ...


class OpenAICompatibleClient:
    """Chat Completions client shared by OpenAI-compatible providers.

    ``structured_mode`` reflects what the provider actually supports:

    - ``json_schema``: strict JSON-schema response format (OpenAI).
    - ``json_object``: JSON mode only; the schema is appended to the prompt
      and the output is still validated locally by ``AIService``.

    Never assume a provider supports strict schemas: falling back to JSON mode
    keeps the same validation without inventing capabilities.
    """

    provider = "openai-compatible"
    display_name = "OpenAI-compatible"
    default_base_url = ""
    structured_mode = "json_schema"

    def __init__(
        self,
        api_key: str,
        model: str,
        httpx_client: httpx.Client | None = None,
        *,
        base_url: str | None = None,
        structured_mode: str | None = None,
    ):
        self.api_key = api_key
        self.model = model
        self.base_url = (base_url or self.default_base_url).rstrip("/")
        # Per-provider override: json_schema | json_object | prompt.
        self.structured_mode = structured_mode or type(self).structured_mode
        self._httpx = httpx_client or httpx.Client(timeout=60.0)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _response_format(self, schema: type[BaseModel]) -> dict[str, Any] | None:
        if self.structured_mode == "json_schema":
            return {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": openai_strict_schema(schema), "strict": True},
            }
        if self.structured_mode == "json_object":
            return {"type": "json_object"}
        return None  # "prompt": schema only in the prompt, for APIs that reject response_format

    def generate_json(
        self,
        schema: type[T],
        prompt: str,
        system_prompt: str | None = None,
        timeout: float = 60.0,
        images: list[ImageInput] | None = None,
    ) -> tuple[dict[str, Any], Usage]:
        prepared = _validated_images(images)
        effective_prompt = prompt
        if self.structured_mode != "json_schema":
            # JSON mode has no schema enforcement: describe it in the prompt and
            # rely on the registry's local Pydantic validation.
            effective_prompt = (
                prompt
                + "\n\nReturn one JSON object that matches this JSON schema:\n"
                + json.dumps(schema.model_json_schema(), separators=(",", ":"))
            )
        user_content: Any = effective_prompt
        if prepared:
            # The chat format takes text and image_url parts in one list;
            # inline images are data URLs (the API accepts no raw bytes).
            user_content = [{"type": "text", "text": effective_prompt}]
            user_content += [
                {"type": "image_url", "image_url": {"url": _image_data_url(image)}} for image in prepared
            ]
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt or ""},
                {"role": "user", "content": user_content},
            ],
            "max_tokens": MAX_COMPLETION_TOKENS,
        }
        response_format = self._response_format(schema)
        if response_format is not None:
            payload["response_format"] = response_format
        response = _post_json(
            self._httpx,
            self.display_name,
            f"{self.base_url}/chat/completions",
            headers=self._headers(),
            payload=payload,
            timeout=timeout,
        )
        if response.status_code != 200:
            raise AIError(
                f"{self.display_name} API error {response.status_code}: {sanitize_provider_error(response.text)}",
                response.status_code,
            )
        try:
            data = response.json()
            message = data["choices"][0]["message"]
            content = message.get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise AIError(f"{self.display_name} returned an invalid response.", response.status_code) from exc
        if not content:
            reasoning = message.get("reasoning") or message.get("reasoning_content") or ""
            raise AIError(
                f"{self.display_name} returned no final answer"
                + (" because its reasoning was truncated." if reasoning else "."),
                response.status_code,
            )
        try:
            parsed = parse_json_content(content)
        except ValueError as exc:
            raise AIError(f"{self.display_name} returned invalid JSON content.", response.status_code) from exc
        usage = data.get("usage") or {}
        return parsed, Usage(
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            model=data.get("model", self.model),
        )


class OpenAIClient(OpenAICompatibleClient):
    """OpenAI client using the Chat Completions API with JSON-schema outputs."""

    provider = "openai"
    display_name = "OpenAI"
    default_base_url = "https://api.openai.com/v1"
    structured_mode = "json_schema"


class GroqClient(OpenAICompatibleClient):
    """Groq's OpenAI-compatible endpoint (JSON mode; models set by env)."""

    provider = "groq"
    display_name = "Groq"
    default_base_url = "https://api.groq.com/openai/v1"
    structured_mode = "json_object"


class SambaNovaClient(OpenAICompatibleClient):
    provider = "sambanova"
    display_name = "SambaNova"
    default_base_url = "https://api.sambanova.ai/v1"
    structured_mode = "json_object"


class NvidiaClient(OpenAICompatibleClient):
    provider = "nvidia"
    display_name = "NVIDIA NIM"
    default_base_url = "https://integrate.api.nvidia.com/v1"
    structured_mode = "json_object"


class CloudflareClient(OpenAICompatibleClient):
    """Cloudflare Workers AI's OpenAI-compatible endpoint."""

    provider = "cloudflare"
    display_name = "Cloudflare Workers AI"
    structured_mode = "json_object"

    def __init__(
        self,
        api_key: str,
        model: str,
        account_id: str,
        httpx_client: httpx.Client | None = None,
        *,
        structured_mode: str | None = None,
    ):
        super().__init__(
            api_key,
            model,
            httpx_client,
            base_url=f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1",
            structured_mode=structured_mode,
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
        images: list[ImageInput] | None = None,
    ) -> tuple[dict[str, Any], Usage]:
        prepared = _validated_images(images)
        # Gemini takes one parts list: the text prompt first, then inlineData
        # parts carrying base64 bytes and their MIME type.
        parts: list[dict[str, Any]] = [{"text": prompt}]
        parts += [
            {"inlineData": {"mimeType": image.mime_type, "data": _image_base64(image)}} for image in prepared
        ]
        # Operators may configure either "gemini-3.6-flash" or the fully
        # qualified "models/gemini-3.6-flash"; the URL already supplies models/.
        model_id = self.model.rsplit("/", 1)[-1]
        response = _post_json(
            self._httpx,
            "Gemini",
            f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent",
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            payload={
                "systemInstruction": {"parts": [{"text": system_prompt or ""}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseSchema": gemini_response_schema(schema),
                },
            },
            timeout=timeout,
        )
        if response.status_code != 200:
            raise AIError(f"Gemini API error {response.status_code}: {sanitize_provider_error(response.text)}", response.status_code)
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
        try:
            parsed = parse_json_content(text)
        except ValueError as exc:
            raise AIError("Gemini API returned invalid JSON content.", response.status_code) from exc
        usage_meta = data.get("usageMetadata") or {}
        return parsed, Usage(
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
        images: list[ImageInput] | None = None,
    ) -> tuple[dict[str, Any], Usage]:
        prepared = _validated_images(images)
        user_content: Any = prompt
        if prepared:
            # Anthropic takes content blocks: base64 image sources first, then
            # the text instruction that applies to them.
            user_content = [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": image.mime_type,
                        "data": _image_base64(image),
                    },
                }
                for image in prepared
            ]
            user_content.append({"type": "text", "text": prompt})
        payload = {
            "model": self.model,
            "max_tokens": 8192,
            "system": system_prompt or "",
            "messages": [{"role": "user", "content": user_content}],
            "tools": [
                {
                    "name": schema.__name__,
                    "description": schema.__doc__ or "Structured output.",
                    "input_schema": schema.model_json_schema(),
                }
            ],
            "tool_choice": {"type": "tool", "name": schema.__name__},
        }
        response = _post_json(
            self._httpx,
            "Anthropic",
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            payload=payload,
            timeout=timeout,
        )
        if response.status_code != 200:
            raise AIError(f"Anthropic API error {response.status_code}: {sanitize_provider_error(response.text)}", response.status_code)
        try:
            data = response.json()
            for block in data.get("content", []) or []:
                if block.get("type") == "tool_use":
                    usage = data.get("usage") or {}
                    return block.get("input") or {}, Usage(
                        input_tokens=usage.get("input_tokens", 0),
                        output_tokens=usage.get("output_tokens", 0),
                        model=data.get("model", self.model),
                    )
        except (AttributeError, TypeError) as exc:
            raise AIError("Anthropic returned an invalid response.", response.status_code) from exc
        raise AIError("Anthropic API returned no tool_use block.")


class CohereClient:
    """Cohere v2 Chat client with JSON mode and local schema validation."""

    provider = "cohere"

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
        images: list[ImageInput] | None = None,
    ) -> tuple[dict[str, Any], Usage]:
        prepared = _validated_images(images)
        if prepared:
            raise AIError("The configured Cohere model does not accept image input.")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt or ""},
                {
                    "role": "user",
                    "content": (
                        prompt
                        + "\n\nReturn one JSON object that matches this JSON schema:\n"
                        + json.dumps(schema.model_json_schema(), separators=(",", ":"))
                    ),
                },
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": 4096,
        }
        response = _post_json(
            self._httpx,
            "Cohere",
            "https://api.cohere.com/v2/chat",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            payload=payload,
            timeout=timeout,
        )
        if response.status_code != 200:
            raise AIError(f"Cohere API error {response.status_code}: {sanitize_provider_error(response.text)}", response.status_code)
        try:
            data = response.json()
            parts = data["message"]["content"]
            text = next(part["text"] for part in parts if part.get("text"))
            parsed = parse_json_content(text)
        except (KeyError, IndexError, StopIteration, TypeError, ValueError) as exc:
            raise AIError("Cohere returned an invalid response.", response.status_code) from exc
        tokens = (data.get("usage") or {}).get("tokens") or {}
        return parsed, Usage(
            input_tokens=tokens.get("input_tokens", 0),
            output_tokens=tokens.get("output_tokens", 0),
            model=data.get("model", self.model),
        )
