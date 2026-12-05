"""AI client factory from environment configuration."""

import logging
from functools import lru_cache

from app.ai.client import AIClient, AnthropicClient, GeminiClient, OpenAIClient
from app.core.config import settings

logger = logging.getLogger("growthos.ai")

_DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-20241022",
    # gemini-2.5-flash is retired for new API keys (404). 3.6 Flash is the
    # current production Flash model on the free tier with structured outputs.
    "gemini": "gemini-3.6-flash",
}

# Retired Gemini model ids that should transparently resolve to a current
# replacement so a stale ``AI_MODEL`` override (e.g. a Render env var pinned to
# a retired id) still reaches a working provider. The Gemini API itself returns
# a 404 for retired models, which used to surface as AI generation failures.
_RETIRED_GEMINI_MODELS: dict[str, str] = {
    "gemini-2.5-flash": "gemini-3.6-flash",
}


def resolve_model(provider: str) -> tuple[str, str]:
    """Return the effective model id for ``provider`` and where it came from.

    Source is ``"env"`` when ``AI_MODEL`` is set explicitly, otherwise
    ``"default"`` (the built-in fallback). Reported by ``/ai/status`` so
    operators can tell a stale env override from the code default.

    Retired Gemini model ids are mapped to a current replacement so a stale
    environment override keeps resolving to a working provider model.
    """
    explicit = settings.ai_model
    if explicit:
        model, source = explicit, "env"
    else:
        model, source = _DEFAULT_MODELS[provider], "default"
    if provider == "gemini" and model in _RETIRED_GEMINI_MODELS:
        replacement = _RETIRED_GEMINI_MODELS[model]
        logger.warning(
            "AI_MODEL %r is retired for new API keys; falling back to %r",
            model,
            replacement,
        )
        model = replacement
    return model, source


@lru_cache(maxsize=1)
def get_ai_client() -> AIClient | None:
    """Return the configured AI client, or ``None`` when no provider is configured."""
    provider = settings.ai_provider
    if not provider:
        return None
    api_key = settings.ai_api_key
    if not api_key:
        return None
    model, _source = resolve_model(provider)
    if provider == "openai":
        return OpenAIClient(api_key=api_key, model=model)
    if provider == "anthropic":
        return AnthropicClient(api_key=api_key, model=model)
    if provider == "gemini":
        return GeminiClient(api_key=api_key, model=model)
    return None
