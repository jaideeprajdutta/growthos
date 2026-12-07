"""Vision batch: provider payloads, limits, capability routing, PDF images and persistence."""

import base64
import json
import struct
import zlib

import pytest
from pydantic import BaseModel, ValidationError
from sqlalchemy import select

from app.ai.client import (
    ALLOWED_IMAGE_MIME_TYPES,
    MAX_IMAGE_BYTES,
    MAX_IMAGES_PER_REQUEST,
    AIError,
    AnthropicClient,
    GeminiClient,
    ImageInput,
    OpenAIClient,
    Usage,
    image_dimensions,
    sniff_image_mime,
    validate_image,
)
from app.ai.registry import (
    AIUnavailableError,
    AIService,
    CAPABILITY_TEXT,
    CAPABILITY_VISION,
    ProviderEntry,
    model_capabilities,
)
from app.ai.vision import (
    ImageAnalysis,
    VisionFinding,
    analyze_image,
    build_vision_analyzer,
)
from app.models import Evidence, ResearchRun
from app.repositories import evidence_repository
from app.research.agents import ResearchOutcome, run_research
from app.research.crawler import CrawledPage
from app.research.extractors import extract_pdf
from app.research import jobs
from tests.conftest import TestSessionLocal
from tests.helpers import make_company


# --- fixtures / builders ----------------------------------------------------


class Strict(BaseModel):
    answer: int


def png(width: int = 32, height: int = 24, color: tuple[int, int, int] = (200, 30, 30)) -> bytes:
    raw = b"".join(b"\x00" + bytes(color) * width for _ in range(height))

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def png_header(width: int, height: int) -> bytes:
    """Only the signature + IHDR, enough for dimension validation."""
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)


def jpeg(width: int = 32, height: int = 24) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">H", 11) + b"\x08" + struct.pack(">HH", height, width) + b"\x01\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def webp(width: int = 32, height: int = 24) -> bytes:
    payload = b"\x00\x00\x00\x00" + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    riff = b"WEBP" + b"VP8X" + struct.pack("<I", len(payload)) + payload
    return b"RIFF" + struct.pack("<I", len(riff)) + riff


def fake_response(payload, status_code: int = 200):
    from unittest.mock import MagicMock

    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = payload
    response.text = json.dumps(payload)
    return response


OPENAI_OK = {
    "choices": [{"message": {"content": '{"answer": 1}'}}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 4},
}
ANTHROPIC_OK = {
    "content": [{"type": "tool_use", "input": {"answer": 1}}],
    "usage": {"input_tokens": 3, "output_tokens": 4},
}
GEMINI_OK = {
    "candidates": [{"content": {"parts": [{"text": '{"answer": 1}'}]}}],
    "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 4},
}


def build_pdf_with_images(images_per_page: list[list[tuple[int, int, tuple[int, int, int]]]]) -> bytes:
    """A valid PDF whose pages display real RGB image XObjects."""
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # pages placeholder
    ]
    kids: list[int] = []
    for images in images_per_page:
        page_number = len(objects) + 1
        kids.append(page_number)
        objects.append(b"")  # page placeholder
        commands = b" ".join(f"/Im{index + 1} Do".encode() for index in range(len(images)))
        content = b"q 200 0 0 200 50 500 cm " + commands + b" Q"
        content_id = len(objects) + 1
        objects.append(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream")
        image_ids: list[int] = []
        for width, height, color in images:
            raw = b"".join(bytes(color) * width for _ in range(height))
            compressed = zlib.compress(raw)
            image_id = len(objects) + 1
            image_ids.append(image_id)
            objects.append(
                b"<< /Type /XObject /Subtype /Image /Width "
                + str(width).encode()
                + b" /Height "
                + str(height).encode()
                + b" /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length "
                + str(len(compressed)).encode()
                + b" >>\nstream\n"
                + compressed
                + b"\nendstream"
            )
        resources = (
            b"<< /XObject << "
            + b" ".join(f"/Im{index + 1} {image_id} 0 R".encode() for index, image_id in enumerate(image_ids))
            + b" >> >>"
        )
        objects[page_number - 1] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents "
            + str(content_id).encode()
            + b" 0 R /Resources "
            + resources
            + b" >>"
        )
    objects[1] = (
        b"<< /Type /Pages /Kids ["
        + b" ".join(f"{kid} 0 R".encode() for kid in kids)
        + b"] /Count "
        + str(len(kids)).encode()
        + b" >>"
    )

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    return bytes(out)


# --- image validation -------------------------------------------------------


def test_allowed_mime_types_are_the_cross_provider_set():
    assert ALLOWED_IMAGE_MIME_TYPES == {"image/png", "image/jpeg", "image/webp"}


@pytest.mark.parametrize(
    ("data", "mime", "expected"),
    [
        (png(), "image/png", (32, 24)),
        (jpeg(64, 48), "image/jpeg", (64, 48)),
        (webp(40, 30), "image/webp", (40, 30)),
    ],
)
def test_valid_images_pass_and_report_dimensions(data, mime, expected):
    assert sniff_image_mime(data) == mime
    assert image_dimensions(data, mime) == expected
    assert validate_image(ImageInput(data=data, mime_type=mime)) == expected


def test_unsupported_mime_is_rejected():
    with pytest.raises(AIError, match="Unsupported image type"):
        validate_image(ImageInput(data=png(), mime_type="image/svg+xml"))


def test_declared_mime_must_match_content():
    with pytest.raises(AIError, match="not the declared"):
        validate_image(ImageInput(data=png(), mime_type="image/jpeg"))


def test_unrecognised_image_bytes_are_rejected():
    with pytest.raises(AIError, match="not a recognised"):
        validate_image(ImageInput(data=b"not an image", mime_type="image/png"))


def test_empty_image_is_rejected():
    with pytest.raises(AIError, match="empty"):
        validate_image(ImageInput(data=b"", mime_type="image/png"))


def test_oversized_image_bytes_are_rejected():
    oversized = b"\x89PNG\r\n\x1a\n" + b"\x00" * (MAX_IMAGE_BYTES + 1)
    with pytest.raises(AIError, match="too large"):
        validate_image(ImageInput(data=oversized, mime_type="image/png"))


def test_oversized_dimensions_are_rejected():
    with pytest.raises(AIError, match="per side"):
        validate_image(ImageInput(data=png_header(9000, 10), mime_type="image/png"))


def test_too_many_pixels_are_rejected():
    with pytest.raises(AIError, match="too many pixels"):
        validate_image(ImageInput(data=png_header(7999, 7999), mime_type="image/png"))


def test_tiny_images_are_rejected():
    with pytest.raises(AIError, match="too small"):
        validate_image(ImageInput(data=png_header(4, 4), mime_type="image/png"))


# --- provider payload formats ----------------------------------------------


def test_openai_sends_images_as_data_url_parts():
    http = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    http.post.return_value = fake_response(OPENAI_OK)
    client = OpenAIClient(api_key="k", model="gpt-4o-mini", httpx_client=http)
    image = ImageInput(data=png(), mime_type="image/png", page=2, index=1)

    client.generate_json(Strict, "describe", images=[image])

    sent = http.post.call_args.kwargs["json"]
    content = sent["messages"][1]["content"]
    assert content[0] == {"type": "text", "text": "describe"}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"] == "data:image/png;base64," + base64.b64encode(image.data).decode()
    assert sent["response_format"]["type"] == "json_schema"


def test_openai_text_only_payload_is_unchanged():
    http = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    http.post.return_value = fake_response(OPENAI_OK)
    client = OpenAIClient(api_key="k", model="gpt-4o-mini", httpx_client=http)

    client.generate_json(Strict, "just text")

    assert http.post.call_args.kwargs["json"]["messages"][1]["content"] == "just text"


def test_anthropic_sends_base64_image_source_blocks():
    http = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    http.post.return_value = fake_response(ANTHROPIC_OK)
    client = AnthropicClient(api_key="k", model="claude-3-5-haiku-20241022", httpx_client=http)
    image = ImageInput(data=jpeg(), mime_type="image/jpeg", page=1, index=2)

    client.generate_json(Strict, "describe", images=[image])

    content = http.post.call_args.kwargs["json"]["messages"][0]["content"]
    assert content[0] == {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": base64.b64encode(image.data).decode(),
        },
    }
    assert content[1] == {"type": "text", "text": "describe"}


def test_gemini_sends_inline_data_parts():
    http = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    http.post.return_value = fake_response(GEMINI_OK)
    client = GeminiClient(api_key="k", model="gemini-3.6-flash", httpx_client=http)
    image = ImageInput(data=webp(), mime_type="image/webp", page=3, index=1)

    client.generate_json(Strict, "describe", images=[image])

    parts = http.post.call_args.kwargs["json"]["contents"][0]["parts"]
    assert parts[0] == {"text": "describe"}
    assert parts[1] == {
        "inlineData": {"mimeType": "image/webp", "data": base64.b64encode(image.data).decode()}
    }


def test_invalid_image_is_rejected_before_the_provider_call():
    http = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    client = OpenAIClient(api_key="k", model="gpt-4o-mini", httpx_client=http)

    with pytest.raises(AIError):
        client.generate_json(Strict, "describe", images=[ImageInput(data=b"junk", mime_type="image/png")])

    http.post.assert_not_called()


def test_image_count_per_request_is_bounded():
    http = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    client = OpenAIClient(api_key="k", model="gpt-4o-mini", httpx_client=http)
    images = [ImageInput(data=png(), mime_type="image/png") for _ in range(MAX_IMAGES_PER_REQUEST + 1)]

    with pytest.raises(AIError, match="At most"):
        client.generate_json(Strict, "describe", images=images)


# --- capability routing -----------------------------------------------------


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("openai", "gpt-4o-mini"),
        ("anthropic", "claude-3-5-haiku-20241022"),
        ("gemini", "gemini-3.6-flash"),
        ("gemini", "models/gemini-3.6-flash"),
    ],
)
def test_known_vision_models_advertise_vision(provider, model):
    assert model_capabilities(provider, model) == frozenset({CAPABILITY_TEXT, CAPABILITY_VISION})


@pytest.mark.parametrize(
    ("provider", "model"),
    [("openai", "some-unknown-text-model"), ("anthropic", "claude-instant-1"), ("gemini", "text-bison")],
)
def test_unknown_models_stay_text_only(provider, model):
    assert model_capabilities(provider, model) == frozenset({CAPABILITY_TEXT})


def test_current_anthropic_model_ids_are_vision_capable():
    # Current ids look like claude-sonnet-4-5-*, not only claude-3-*.
    assert CAPABILITY_VISION in model_capabilities("anthropic", "claude-sonnet-4-5-20250929")
    assert CAPABILITY_VISION in model_capabilities("anthropic", "claude-opus-4-6")
    assert CAPABILITY_VISION in model_capabilities("anthropic", "claude-haiku-4-5")


@pytest.mark.parametrize("model", ["o3-mini", "gpt-3.5-turbo", "unknown-model"])
def test_openai_text_models_are_not_assumed_vision(model):
    assert model_capabilities("openai", model) == frozenset({CAPABILITY_TEXT})


def test_gemini_fully_qualified_model_id_is_not_duplicated_in_the_url():
    http = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    http.post.return_value = fake_response(GEMINI_OK)
    client = GeminiClient(api_key="k", model="models/gemini-3.6-flash", httpx_client=http)

    client.generate_json(Strict, "prompt")

    url = http.post.call_args.args[0]
    assert "models/models/" not in url
    assert url.endswith("/models/gemini-3.6-flash:generateContent")


class RoutingClient:
    provider = "fake"

    def __init__(self, name: str, outcomes: list[object]):
        self.name = name
        self.outcomes = outcomes
        self.calls: list[dict] = []

    def generate_json(self, schema, prompt, system_prompt=None, timeout=60.0, images=None):
        self.calls.append({"images": images})
        outcome = self.outcomes[min(len(self.calls) - 1, len(self.outcomes) - 1)]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome, Usage(input_tokens=1, output_tokens=2, model=f"{self.name}-model")


def routing_service(*entries: tuple[str, RoutingClient, frozenset[str]], max_attempts: int = 2):
    return AIService(
        [
            ProviderEntry(name=name, client=client, model=f"{name}-model", capabilities=capabilities)
            for name, client, capabilities in entries
        ],
        max_attempts_per_provider=max_attempts,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )


def test_vision_routes_to_the_vision_capable_provider():
    text_only = RoutingClient("text", [{"answer": 1}])
    vision = RoutingClient("vision", [{"answer": 2}])
    service = routing_service(
        ("text", text_only, frozenset({CAPABILITY_TEXT})),
        ("vision", vision, frozenset({CAPABILITY_TEXT, CAPABILITY_VISION})),
    )
    image = ImageInput(data=png(), mime_type="image/png")

    payload, usage = service.generate_json(Strict, "describe", capability=CAPABILITY_VISION, images=[image])

    assert payload == {"answer": 2}
    assert usage.provider == "vision"
    assert text_only.calls == []
    assert vision.calls[0]["images"] == [image]


def test_text_requests_keep_the_preferred_provider():
    text_only = RoutingClient("text", [{"answer": 1}])
    vision = RoutingClient("vision", [{"answer": 2}])
    service = routing_service(
        ("text", text_only, frozenset({CAPABILITY_TEXT})),
        ("vision", vision, frozenset({CAPABILITY_TEXT, CAPABILITY_VISION})),
    )

    payload, _ = service.generate_json(Strict, "plain question")

    assert payload["answer"] == 1
    assert vision.calls == []


def test_vision_falls_back_to_the_next_vision_provider():
    first = RoutingClient("first", [AIError("500 boom", 500)])
    second = RoutingClient("second", [{"answer": 3}])
    service = routing_service(
        ("first", first, frozenset({CAPABILITY_VISION})),
        ("second", second, frozenset({CAPABILITY_VISION})),
    )

    payload, usage = service.generate_json(
        Strict, "describe", capability=CAPABILITY_VISION, images=[ImageInput(data=png(), mime_type="image/png")]
    )

    assert payload["answer"] == 3
    assert usage.provider == "second"
    assert first.calls and second.calls


def test_vision_never_falls_back_to_a_text_only_provider():
    text_only = RoutingClient("text", [{"answer": 1}])
    service = routing_service(("text", text_only, frozenset({CAPABILITY_TEXT})))

    with pytest.raises(AIUnavailableError):
        service.generate_json(
            Strict, "describe", capability=CAPABILITY_VISION, images=[ImageInput(data=png(), mime_type="image/png")]
        )

    assert text_only.calls == []


def test_images_without_the_vision_capability_are_rejected():
    vision = RoutingClient("vision", [{"answer": 1}])
    service = routing_service(("vision", vision, frozenset({CAPABILITY_TEXT, CAPABILITY_VISION})))

    with pytest.raises(AIUnavailableError, match="vision capability"):
        service.generate_json(Strict, "describe", images=[ImageInput(data=png(), mime_type="image/png")])

    assert vision.calls == []


# --- vision analysis --------------------------------------------------------


class FakeVisionClient:
    provider = "fake"
    model = "fake-vision"

    def __init__(self, payload: dict):
        self.payload = payload
        self.calls: list[dict] = []

    def generate_json(self, schema, prompt, system_prompt=None, timeout=60.0, images=None):
        self.calls.append({"schema": schema, "prompt": prompt, "system": system_prompt, "images": images})
        return dict(self.payload), Usage(input_tokens=5, output_tokens=6, model=self.model)


def test_analyze_image_records_attribution_and_unverified_basis():
    client = FakeVisionClient(
        {
            "description": "A pricing table with three plans.",
            "signals": ["Starter", "Growth", "Enterprise"],
            "confidence": 0.72,
            "limitations": "Small text; prices are hard to read.",
        }
    )
    image = ImageInput(data=png(), mime_type="image/png", page=4, index=2)

    analysis = analyze_image(client, image, context="Pricing page text")

    assert isinstance(analysis, ImageAnalysis)
    assert (analysis.page, analysis.image_index) == (4, 2)
    assert analysis.provider == "fake"
    assert analysis.model == "fake-vision"
    assert analysis.confidence == 0.72
    record = analysis.as_dict()
    assert record["basis"] == "image"
    assert record["verified"] is False
    assert record["page"] == 4 and record["imageIndex"] == 2
    assert record["limitations"].startswith("Small text")
    # The schema constrains confidence and the prompt carries the context.
    assert client.calls[0]["schema"] is VisionFinding
    assert "Pricing page text" in client.calls[0]["prompt"]


def test_analyze_image_rejects_out_of_range_confidence():
    client = FakeVisionClient(
        {"description": "x", "signals": [], "confidence": 1.4, "limitations": ""}
    )
    with pytest.raises(ValidationError):
        analyze_image(client, ImageInput(data=png(), mime_type="image/png"))


def test_analyze_image_refuses_a_text_only_service():
    text_only = RoutingClient("text", [{"answer": 1}])
    service = routing_service(("text", text_only, frozenset({CAPABILITY_TEXT})))

    with pytest.raises(AIError, match="do not support vision"):
        analyze_image(service, ImageInput(data=png(), mime_type="image/png"))


def test_direct_provider_client_with_an_unknown_model_is_not_vision_capable():
    client = OpenAIClient(api_key="k", model="some-unknown-text-model", httpx_client=object())
    assert build_vision_analyzer(client) is None
    with pytest.raises(AIError, match="do not support vision"):
        analyze_image(client, ImageInput(data=png(), mime_type="image/png"))


def test_build_vision_analyzer_requires_a_vision_capable_client():
    text_only = RoutingClient("text", [{"answer": 1}])
    service = routing_service(("text", text_only, frozenset({CAPABILITY_TEXT})))
    assert build_vision_analyzer(None) is None
    assert build_vision_analyzer(service) is None

    vision = RoutingClient("vision", [{"description": "d", "signals": [], "confidence": 0.5, "limitations": ""}])
    service = routing_service(("vision", vision, frozenset({CAPABILITY_VISION})))
    analyzer = build_vision_analyzer(service)
    assert analyzer is not None
    analysis = analyzer(ImageInput(data=png(), mime_type="image/png", page=1, index=1))
    assert analysis.provider == "vision"


# --- PDF embedded image extraction -----------------------------------------


def test_pdf_images_keep_page_and_index_attribution():
    raw = build_pdf_with_images(
        [
            [(32, 24, (255, 0, 0))],
            [(40, 30, (0, 255, 0)), (16, 16, (0, 0, 255))],
        ]
    )

    extracted = extract_pdf(raw, "https://acme.test/deck.pdf")

    assert extracted.status == "scanned"  # no embedded text in this fixture
    assert [(image.page, image.index) for image in extracted.images] == [(1, 1), (2, 1), (2, 2)]
    assert {image.mime_type for image in extracted.images} == {"image/png"}
    assert extracted.images[0].width == 32 and extracted.images[0].height == 24
    assert extracted.images_skipped == 0


def test_pdf_images_outside_the_limits_are_skipped_not_fatal():
    raw = build_pdf_with_images([[(4, 4, (10, 20, 30))]])

    extracted = extract_pdf(raw)

    assert extracted.images == []
    assert extracted.images_skipped == 1


def test_pdf_image_count_is_bounded():
    raw = build_pdf_with_images([[(8, 8, (i, i, i)) for i in range(21)]])

    extracted = extract_pdf(raw)

    assert len(extracted.images) == 20
    assert extracted.images_skipped == 1


# --- research agent integration --------------------------------------------


def make_page(url: str, links: list[str] | None = None) -> CrawledPage:
    return CrawledPage(
        url=url,
        status="scanned",
        status_detail=None,
        title="Acme",
        text="Acme builds launch software for small teams. " * 10,
        word_count=90,
        duration_ms=3,
        summary="Acme builds launch software for small teams.",
        links=links or [],
    )


def pdf_document(image_count: int = 2):
    from app.research.extractors import ExtractedPdf, PdfImage, PdfPage

    images = [
        PdfImage(
            page=1,
            index=index + 1,
            name=f"Im{index + 1}.png",
            data=png(),
            mime_type="image/png",
            width=32,
            height=24,
        )
        for index in range(image_count)
    ]
    return ExtractedPdf(
        title="Acme deck",
        text="[page 1]\nAcme revenue grew 40 percent in 2025 and margins improved.",
        pages=[PdfPage(number=1, text="Acme revenue grew 40 percent in 2025.", has_images=True)],
        status="extracted",
        images=images,
    )


_DEFAULT_ANALYZER = object()


def run_with_pdf(*, analyzer=_DEFAULT_ANALYZER, document=None, max_vision_images: int = 3):
    site = [make_page("https://acme.test/about", ["https://acme.test/deck.pdf"])]
    calls: list[tuple] = []

    def default_analyzer(image, context=None):
        calls.append((image, context))
        return ImageAnalysis(
            page=image.page,
            image_index=image.index,
            provider="fake",
            model="fake-vision",
            description="Chart showing revenue growth.",
            signals=["revenue"],
            confidence=0.6,
            limitations="Unverified image reading.",
        )

    if analyzer is _DEFAULT_ANALYZER:
        analyzer = default_analyzer
    outcome = run_research(
        "https://acme.test/",
        fetcher=lambda url: ("<html><body>Acme</body></html>", url),
        robots=lambda url: type("R", (), {"allows": lambda self, target: True})(),
        extractor=lambda raw, url: type(
            "E", (), {"title": "Acme", "text": "Acme builds software. " * 10, "summary": "Acme", "links": []}
        )(),
        crawler=lambda url, **kwargs: site,
        discover=lambda name, url: __import__("app.research.discovery", fromlist=["DiscoveryResult"]).DiscoveryResult(),
        pdf_fetcher=lambda url: (b"%PDF-1.4", url, "application/pdf"),
        pdf_extractor=lambda raw, url: document or pdf_document(),
        vision_analyzer=analyzer,
        max_vision_images=max_vision_images,
    )
    return outcome, calls


def test_agent_attaches_image_analyses_to_the_pdf_page():
    outcome, calls = run_with_pdf()

    page = next(page for page, _agent in outcome.pages if page.url.endswith("deck.pdf"))
    assert page.status == "scanned"
    assert page.text and "revenue grew" in page.text
    assert page.image_analyses and page.image_analyses[0]["provider"] == "fake"
    assert page.image_analyses[0]["page"] == 1
    assert page.image_analyses[0]["imageIndex"] == 1
    assert page.image_analyses[0]["verified"] is False
    assert "unverified" in (page.vision_detail or "").lower()
    assert calls[0][1] and "Acme revenue" in calls[0][1]


def test_agent_bounds_vision_images_per_document():
    outcome, calls = run_with_pdf(max_vision_images=2, document=pdf_document(image_count=5))

    page = next(page for page, _agent in outcome.pages if page.url.endswith("deck.pdf"))
    assert len(page.image_analyses) == 2
    assert len(calls) == 2


def test_vision_failure_keeps_the_text_research_result():
    def broken(image, context=None):
        raise AIError("vision provider exploded")

    outcome, _ = run_with_pdf(analyzer=broken)

    page = next(page for page, _agent in outcome.pages if page.url.endswith("deck.pdf"))
    assert page.status == "scanned"
    assert page.text and "revenue grew" in page.text
    assert page.image_analyses == []
    assert "Vision failed" in (page.vision_detail or "")


def test_no_vision_analyzer_means_no_image_work():
    outcome, calls = run_with_pdf(analyzer=None)

    page = next(page for page, _agent in outcome.pages if page.url.endswith("deck.pdf"))
    assert page.image_analyses == []
    assert page.vision_detail is None
    assert calls == []


def test_image_only_pdf_is_kept_when_vision_reads_it():
    from app.research.extractors import ExtractedPdf, PdfImage, PdfPage

    document = ExtractedPdf(
        title="Scanned deck",
        text="",
        pages=[PdfPage(number=1, text="", has_images=True)],
        status="scanned",
        detail="No embedded text (scanned document); OCR is not available.",
        images=[PdfImage(page=1, index=1, name="Im1.png", data=png(), mime_type="image/png")],
    )

    outcome, _ = run_with_pdf(document=document)

    page = next(page for page, _agent in outcome.pages if page.url.endswith("deck.pdf"))
    assert page.status == "scanned"
    assert page.text is None
    assert page.image_analyses
    # The honest reason is kept, not replaced by a fake OCR claim.
    assert "OCR" in (page.status_detail or "")


def test_image_only_pdf_still_fails_without_vision():
    from app.research.extractors import ExtractedPdf, PdfPage

    document = ExtractedPdf(
        title=None,
        text="",
        pages=[PdfPage(number=1, text="", has_images=True)],
        status="scanned",
        detail="No embedded text (scanned document); OCR is not available.",
    )

    outcome, _ = run_with_pdf(analyzer=None, document=document)

    page = next(page for page, _agent in outcome.pages if page.url.endswith("deck.pdf"))
    assert page.status == "failed"
    assert "OCR" in (page.status_detail or "")


# --- persistence -----------------------------------------------------------


IMAGE_ANALYSIS = {
    "page": 2,
    "imageIndex": 1,
    "provider": "gemini",
    "model": "gemini-3.6-flash",
    "description": "Pricing table with three tiers.",
    "signals": ["Starter", "Growth", "Enterprise"],
    "confidence": 0.65,
    "limitations": "Prices are blurry.",
    "basis": "image",
    "verified": False,
}


def _run_and_page(db, *, text: str | None = "Acme builds launch software for small teams. " * 3):
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/")
    db.add(run)
    db.commit()
    db.refresh(run)
    from app.models import ResearchPage

    page = ResearchPage(
        run_id=run.id,
        url="https://8.8.8.8/deck.pdf",
        status="scanned",
        title="Acme deck",
        extracted_text=text,
        word_count=len((text or "").split()),
    )
    db.add(page)
    db.commit()
    db.refresh(page)
    return company, run, page


def test_evidence_persists_attributed_image_analysis(db):
    _company, run, page = _run_and_page(db)

    evidence = evidence_repository.create_page_evidence(
        db,
        run=run,
        page=page,
        image_analyses=[IMAGE_ANALYSIS],
        image_analysis_detail="Vision analysed 1 of 2 embedded images; interpretations are unverified.",
    )
    db.commit()

    stored = evidence.reliability_json["imageAnalysis"]
    assert stored[0]["provider"] == "gemini"
    assert stored[0]["model"] == "gemini-3.6-flash"
    assert stored[0]["page"] == 2 and stored[0]["imageIndex"] == 1
    assert stored[0]["confidence"] == 0.65
    assert stored[0]["limitations"] == "Prices are blurry."
    assert "not textual facts" in evidence.reliability_json["imageAnalysisCaveat"]
    assert "1 of 2" in evidence.reliability_json["imageAnalysisDetail"]
    assert evidence.classification == "observed"


def test_image_only_evidence_is_classified_as_interpretation(db):
    _company, run, page = _run_and_page(db, text=None)

    evidence = evidence_repository.create_page_evidence(
        db,
        run=run,
        page=page,
        image_analyses=[IMAGE_ANALYSIS],
        classification="interpreted",
    )
    db.commit()

    assert evidence.classification == "interpreted"
    assert "Image-derived" in (evidence.extracted_statement or "")
    assert "IMAGE-DERIVED (unverified)" in (evidence.supporting_excerpt or "")
    assert evidence.verification_status == "unverified"


def test_report_prompt_marks_image_derived_evidence_as_unverified(db):
    from app.research.report import SYSTEM_PROMPT, build_prompt

    company, run, page = _run_and_page(db)
    evidence = evidence_repository.create_page_evidence(
        db, run=run, page=page, image_analyses=[IMAGE_ANALYSIS]
    )
    db.commit()

    prompt = build_prompt(company, run, [evidence], False)

    assert "image-derived interpretation; unverified, not a textual fact" in prompt
    assert "never restate it as a textual fact" in SYSTEM_PROMPT


def test_jobs_persist_image_analysis_alongside_text_evidence(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    db.close()
    session = TestSessionLocal()
    run = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/")
    session.add(run)
    session.commit()
    session.refresh(run)
    run_id = run.id
    session.close()

    crawled = CrawledPage(
        url="https://8.8.8.8/deck.pdf",
        status="scanned",
        status_detail=None,
        title="Acme deck",
        text="Acme builds launch software for small teams. " * 3,
        word_count=24,
        summary="Acme builds launch software for small teams.",
        duration_ms=5,
        image_analyses=[IMAGE_ANALYSIS],
        vision_detail="Vision analysed 1 of 1 embedded images; interpretations are unverified.",
    )
    monkeypatch.setattr(jobs, "run_research", lambda url, **kwargs: ResearchOutcome(pages=[(crawled, "website")]))
    monkeypatch.setattr(jobs, "get_ai_client", lambda: None)

    jobs._execute_run(run_id)

    session = TestSessionLocal()
    try:
        evidence = session.execute(select(Evidence).where(Evidence.company_id == company.id)).scalars().one()
        assert evidence.reliability_json["imageAnalysis"][0]["provider"] == "gemini"
        assert evidence.classification == "observed"
        assert "launch software" in (evidence.supporting_excerpt or "")
    finally:
        session.close()
