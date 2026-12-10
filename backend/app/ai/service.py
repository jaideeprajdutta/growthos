"""AI client factory from environment configuration."""

import logging
from functools import lru_cache

from app.ai.client import (
    AIClient,
    AnthropicClient,
    CloudflareClient,
    CohereClient,
    GeminiClient,
    GroqClient,
    NvidiaClient,
    OpenAIClient,
    SambaNovaClient,
)
from app.ai.registry import AIService, ProviderEntry, model_capabilities
from app.core.config import settings

logger = logging.getLogger("growthos.ai")

# Eligibility is about genuine ongoing no-cost access, not adapter support.
# Only these providers may enter the production fallback pool by default.
PRODUCTION_PROVIDERS = frozenset({"gemini", "groq", "cloudflare"})
# Optional, non-production tiers.
DEVELOPMENT_PROVIDERS = frozenset({"nvidia"})
TRIAL_PROVIDERS = frozenset({"cohere"})
# No genuine ongoing no-cost API access established: kept off by default.
SUSPENDED_PROVIDERS = frozenset({"sambanova"})


def provider_tier(provider: str) -> str:
    """production | development | trial | disabled | paid."""
    if provider in PRODUCTION_PROVIDERS:
        return "production"
    if provider in DEVELOPMENT_PROVIDERS:
        return "development"
    if provider in TRIAL_PROVIDERS:
        return "trial"
    if provider in SUSPENDED_PROVIDERS:
        return "disabled"
    return "paid"


def provider_eligible(provider: str, environment: str) -> bool:
    """Whether a provider may join the chain in this environment.

    Production fails closed to the zero-cost pool: no environment override
    (AI_PROVIDER, AI_FALLBACK_ORDER, model or key variables) can activate a
    trial, development, paid or disabled provider there. Outside production all
    adapters remain available for local development and testing. SambaNova
    stays disabled everywhere until no-cost access is real.
    """
    tier = provider_tier(provider)
    if tier == "production":
        return True
    if environment == "production":
        return False
    if tier in ("development", "trial", "paid"):
        return True
    return False


# Model ids are verified against provider catalogues where possible and are
# env-overridable. Inventing one is worse than requiring <PROVIDER>_MODEL.
_DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-20241022",
    # gemini-2.5-flash is retired for new API keys (404). 3.6 Flash is the
    # current production Flash model on the free tier with structured outputs.
    "gemini": "gemini-3.6-flash",
    # Verified in Groq's supported-models page (2026-12-08): production text
    # model with a 131,072-token context window.
    "groq": "openai/gpt-oss-120b",
    # Verified live through this adapter on 2026-12-09 (Workers AI catalogue).
    "cloudflare": "@cf/openai/gpt-oss-120b",
    "sambanova": "",
    "nvidia": "",
    "cohere": "",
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
    # AI_MODEL names the preferred provider's model. Applying it to every
    # fallback provider would send (say) a Gemini model id to OpenAI and kill
    # the fallback exactly when it is needed.
    if explicit and (not settings.ai_provider or provider == settings.ai_provider):
        model, source = explicit, "env"
    else:
        configured = settings.ai_provider_models.get(provider, "")
        if configured:
            model, source = configured, "provider-env"
        else:
            model, source = _DEFAULT_MODELS.get(provider, ""), "default"
    if provider == "gemini" and model in _RETIRED_GEMINI_MODELS:
        replacement = _RETIRED_GEMINI_MODELS[model]
        logger.warning(
            "AI_MODEL %r is retired for new API keys; falling back to %r",
            model,
            replacement,
        )
        model = replacement
    return model, source


def describe_model(provider: str) -> dict:
    """Resolved model plus the raw request and a safe explanation.

    ``requested`` is what the environment asked for (never a key), ``model`` is
    what GrowthOS will actually call, and ``note`` explains a retirement
    substitution so operators are not surprised by a different model id.
    """
    model, source = resolve_model(provider)
    explicit = settings.ai_model if (not settings.ai_provider or provider == settings.ai_provider) else ""
    requested = explicit or settings.ai_provider_models.get(provider, "") or None
    note = None
    if provider == "gemini" and requested in _RETIRED_GEMINI_MODELS:
        note = (
            f"The configured Gemini model {requested} is retired for new API keys; "
            f"GrowthOS uses {model} instead."
        )
    return {"model": model, "source": source, "requested": requested, "note": note}


def _build_provider_client(provider: str, api_key: str, model: str) -> AIClient | None:
    structured = settings.ai_provider_structured_modes.get(provider) or None
    if provider == "openai":
        return OpenAIClient(api_key=api_key, model=model, structured_mode=structured)
    if provider == "anthropic":
        return AnthropicClient(api_key=api_key, model=model)
    if provider == "gemini":
        return GeminiClient(api_key=api_key, model=model)
    if provider == "groq":
        return GroqClient(api_key=api_key, model=model, structured_mode=structured)
    if provider == "sambanova":
        return SambaNovaClient(api_key=api_key, model=model, structured_mode=structured)
    if provider == "nvidia":
        return NvidiaClient(api_key=api_key, model=model, structured_mode=structured)
    if provider == "cohere":
        return CohereClient(api_key=api_key, model=model)
    if provider == "cloudflare":
        if not settings.cloudflare_account_id:
            return None
        return CloudflareClient(
            api_key=api_key,
            model=model,
            account_id=settings.cloudflare_account_id,
            structured_mode=structured,
        )
    return None


@lru_cache(maxsize=1)
def get_ai_client() -> AIClient | None:
    """Return the configured provider chain, or ``None`` when none is configured.

    The preferred provider (``AI_PROVIDER``) is tried first and
    ``AI_FALLBACK_ORDER`` decides the rest; providers without a key are
    skipped, so a single key behaves exactly like before while several keys
    give automatic fallback.
    """
    preferred = settings.ai_provider
    order = ([preferred] if preferred else []) + [
        provider for provider in settings.ai_fallback_order if provider != preferred
    ]
    entries: list[ProviderEntry] = []
    seen: set[str] = set()
    for provider in order:
        if provider in seen or provider not in _DEFAULT_MODELS:
            continue
        if provider in settings.ai_disabled_providers:
            logger.info("AI provider %s is disabled by AI_DISABLED_PROVIDERS", provider)
            continue
        if not provider_eligible(provider, settings.environment):
            logger.info("AI provider %s is not eligible in %s", provider, settings.environment)
            continue
        seen.add(provider)
        api_key = settings.ai_provider_keys.get(provider, "")
        if not api_key:
            continue
        model, _source = resolve_model(provider)
        if not model:
            # No invented model ids: the provider needs <PROVIDER>_MODEL.
            logger.info("AI provider %s skipped: no model configured", provider)
            continue
        client = _build_provider_client(provider, api_key, model)
        if client is not None:
            entries.append(
                ProviderEntry(
                    name=provider,
                    client=client,
                    model=model,
                    capabilities=model_capabilities(provider, model),
                    tier=provider_tier(provider),
                )
            )
    if not entries:
        return None
    return AIService(entries, max_attempts_per_provider=settings.ai_max_provider_attempts)
