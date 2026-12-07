"""Optional vision analysis for research evidence.

Images embedded in documents can carry growth-relevant context (pricing
tables, product screenshots, charts), but interpreting them is never the same
as reading text. This module:

- asks the configured vision-capable provider for a *structured* reading of
  one image,
- records which provider/model actually served it, the page and image
  attribution, a confidence value and the reading's limitations,
- marks every result as image-derived and unverified.

Callers must treat a failure as "vision unavailable" and keep the text
research going; nothing here ever promotes an interpretation to a textual
fact.
"""

from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel, Field

from app.ai.client import AIClient, AIError, ImageInput
from app.ai.registry import CAPABILITY_VISION, model_capabilities

_KNOWN_PROVIDERS = frozenset({"openai", "anthropic", "gemini"})

VISION_SYSTEM_PROMPT = (
    "You analyse images embedded in business documents for a research pipeline. "
    "Report only what is visible in the image itself. Distinguish what you can read "
    "or see from what you infer, and say plainly when the image is too small, blurry, "
    "cropped or ambiguous. Never claim that the surrounding document says something "
    "the image does not show, and never invent numbers. Return the requested JSON."
)


class VisionFinding(BaseModel):
    """One model reading of one image. Always an interpretation, never a fact."""

    description: str = Field(description="What is visibly shown, without speculation.")
    signals: list[str] = Field(default_factory=list, description="Concrete visible signals, one per item.")
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        allow_inf_nan=False,
        description="0-1 confidence that the reading is accurate.",
    )
    limitations: str = Field(default="", description="What could not be read or is uncertain.")


@dataclass
class ImageAnalysis:
    """Attributed, explicitly unverified interpretation of one embedded image."""

    page: int | None
    image_index: int | None
    provider: str
    model: str
    description: str
    signals: list[str]
    confidence: float
    limitations: str

    def as_dict(self) -> dict:
        return {
            "page": self.page,
            "imageIndex": self.image_index,
            "provider": self.provider,
            "model": self.model,
            "description": self.description[:2000],
            "signals": [signal[:200] for signal in self.signals[:10]],
            "confidence": max(0.0, min(1.0, float(self.confidence))),
            "limitations": self.limitations[:1000],
            "basis": "image",
            "verified": False,
        }


def build_vision_prompt(context: str | None = None) -> str:
    """Prompt for one image; ``context`` is extracted text, clearly separated."""
    prompt = (
        "Analyse this image embedded in a business document for growth-relevant "
        "evidence. Describe the visible content (charts, tables, product UI, people, "
        "logos), list concrete signals, give a 0-1 confidence for your reading, and "
        "state the limitations of interpreting an image alone."
    )
    cleaned = (context or "").strip()
    if cleaned:
        prompt += (
            "\n\nThe text below was extracted from the surrounding document page. It is "
            "context only: do not attribute its claims to the image.\n"
            f"{cleaned[:1500]}"
        )
    return prompt


def can_see_images(client: AIClient | None) -> bool:
    """Explicit vision check for a provider chain or a single provider client."""
    if client is None:
        return False
    supports = getattr(client, "supports", None)
    if callable(supports):
        return bool(supports(CAPABILITY_VISION))
    provider = getattr(client, "provider", "")
    model = getattr(client, "model", "")
    if provider in _KNOWN_PROVIDERS:
        return CAPABILITY_VISION in model_capabilities(provider, model)
    # A test/third-party client without capability metadata: the payload
    # builders validate the image itself, so allow it.
    return True


def analyze_image(
    client: AIClient,
    image: ImageInput,
    context: str | None = None,
    timeout: float = 60.0,
    usage_guard: Callable[[], None] | None = None,
) -> ImageAnalysis:
    """Read one image through ``client``; raises ``AIError`` when it cannot.

    The caller decides how to degrade: research agents keep text results and
    simply drop the image reading.
    """
    if not can_see_images(client):
        raise AIError("The configured AI providers do not support vision.")

    kwargs: dict = {"images": [image]}
    if callable(getattr(client, "supports", None)):
        # The provider chain enforces the capability check itself; a bare
        # provider client has no capability routing.
        kwargs["capability"] = CAPABILITY_VISION
        if usage_guard is not None:
            kwargs["usage_guard"] = usage_guard

    raw, usage = client.generate_json(
        VisionFinding,
        build_vision_prompt(context),
        system_prompt=VISION_SYSTEM_PROMPT,
        timeout=timeout,
        **kwargs,
    )
    finding = VisionFinding.model_validate(raw)
    provider = usage.provider or getattr(client, "provider", "unknown")
    return ImageAnalysis(
        page=image.page,
        image_index=image.index,
        provider=provider,
        model=usage.model or getattr(client, "model", ""),
        description=finding.description,
        signals=list(finding.signals),
        confidence=finding.confidence,
        limitations=finding.limitations,
    )


VisionAnalyzer = Callable[[ImageInput, str | None], ImageAnalysis]


def build_vision_analyzer(
    client: AIClient | None,
    timeout: float = 60.0,
    usage_guard: Callable[[], None] | None = None,
) -> VisionAnalyzer | None:
    """Return an analyzer when ``client`` can see images, else ``None``.

    Returning ``None`` is the explicit "vision unavailable" signal; callers
    must not replace it with a text-only interpretation of image content.
    """
    if not can_see_images(client):
        return None

    def analyze(image: ImageInput, context: str | None = None) -> ImageAnalysis:
        return analyze_image(
            client, image, context=context, timeout=timeout, usage_guard=usage_guard
        )

    return analyze
