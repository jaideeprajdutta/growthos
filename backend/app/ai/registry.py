"""Provider-independent AI generation with ordered fallback.

One ``AIService`` fronts every configured provider:

1. Try the preferred provider, retrying transient failures and rate limits
   with exponential backoff and jitter (bounded attempts).
2. Move on when a provider is out of quota, misconfigured or keeps failing.
3. Open a circuit breaker after repeated failures so an exhausted provider is
   skipped for a cooldown instead of slowing down every request.
4. Validate the structured output against the requested schema before
   accepting it.
5. Raise a user-safe ``AIUnavailableError`` when no provider can answer.

Capabilities are explicit: a vision request is never silently downgraded to a
text-only model.
"""

import logging
import random
import re
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.ai.client import AIClient, AIError, ImageInput, Usage, sanitize_provider_error
from app.services.limits import LimitExceeded, record_ai_usage_if_scoped

logger = logging.getLogger("growthos.ai")

T = TypeVar("T", bound=BaseModel)

CAPABILITY_TEXT = "text"
CAPABILITY_VISION = "vision"

CIRCUIT_FAILURE_THRESHOLD = 3
CIRCUIT_COOLDOWN_SECONDS = 60.0
MIN_COOLDOWN_SECONDS = 2.0
MAX_COOLDOWN_SECONDS = 900.0
#: Do not start a retry that cannot plausibly finish inside the request budget.
MIN_RETRY_WINDOW_SECONDS = 5.0

# Providers often include a retry hint (Retry-After text, "try again in 10s").
_RETRY_HINT_RE = re.compile(
    r"(?:try again in|retry after|retry-in|reset in)\s*([\d.]+)\s*(ms|milliseconds?|s|seconds?|m|minutes?)?",
    re.IGNORECASE,
)

# Conservative per-model capability catalog. A model only advertises vision
# when its family is known to accept image input; anything unrecognised stays
# text-only, so a vision request can never be silently sent to a model that
# would ignore the images.
_VISION_MODEL_PREFIXES: dict[str, tuple[str, ...]] = {
    # Deliberately narrow: "o3-mini" and similar are text-only, so reasoning
    # families are left out until a model is explicitly known to see images.
    "openai": ("gpt-4o", "gpt-4.1", "gpt-5"),
    # Anthropic's current ids are claude-sonnet-4-5-*, claude-opus-4-6 and
    # claude-haiku-4-5, not only the older claude-3-* form.
    "anthropic": ("claude-3", "claude-4", "claude-5", "claude-sonnet", "claude-opus", "claude-haiku", "claude-fable"),
    "gemini": ("gemini-1.5", "gemini-2", "gemini-3"),
}


def model_capabilities(provider: str, model: str) -> frozenset[str]:
    """Return the capabilities of one provider/model pair.

    Matching is by model family prefix after stripping any ``models/`` path
    segment. Unknown models get text only: image input must be explicitly
    supported rather than assumed.
    """
    capabilities = {CAPABILITY_TEXT}
    name = (model or "").strip().lower().rsplit("/", 1)[-1]
    if name and any(name.startswith(prefix) for prefix in _VISION_MODEL_PREFIXES.get(provider, ())):
        capabilities.add(CAPABILITY_VISION)
    return frozenset(capabilities)


class AIUnavailableError(AIError):
    """No eligible provider could answer; the message is safe to show users."""


class AIUsageLimitError(AIError):
    """The workspace AI request limit was reached; the message is user-safe."""

    def __init__(self, message: str) -> None:
        super().__init__(message, 429)


class FailureKind(str, Enum):
    QUOTA = "quota"
    RATE_LIMIT = "rate_limit"
    TRANSIENT = "transient"
    TIMEOUT = "timeout"
    AUTH = "auth"
    INVALID_OUTPUT = "invalid_output"
    UNKNOWN = "unknown"


def classify_failure(status_code: int | None, message: str) -> FailureKind:
    """Map a provider failure onto a retry/fallback decision."""
    text = message.lower()
    if status_code == 429:
        # Providers use 429 both for a short rate window and for exhausted
        # quota. Quota exhaustion should not be retried; a rate limit should.
        if "quota" in text or "exhausted" in text or "billing" in text:
            return FailureKind.QUOTA
        return FailureKind.RATE_LIMIT
    if status_code in (401, 403, 404):
        # Bad key or model not available to this key: another provider may work.
        return FailureKind.AUTH
    if status_code in (408, 504):
        return FailureKind.TIMEOUT
    if status_code is None or status_code >= 500 or status_code in (409, 425):
        return FailureKind.TRANSIENT
    return FailureKind.UNKNOWN


# Failure-specific cooldowns: a quota window or bad key will not recover in the
# same time as a transient 500. Every cooldown is temporary - the provider is
# always retried first after it expires, on a legitimate request.
FAILURE_COOLDOWNS: dict[str, float] = {
    FailureKind.QUOTA.value: 300.0,
    FailureKind.RATE_LIMIT.value: 60.0,
    FailureKind.AUTH.value: 600.0,
    FailureKind.TRANSIENT.value: 30.0,
    FailureKind.TIMEOUT.value: 30.0,
    FailureKind.INVALID_OUTPUT.value: 120.0,
    FailureKind.UNKNOWN.value: 60.0,
}
# These failures are very likely to repeat immediately; open the circuit on the
# first occurrence instead of hammering the provider two more times.
IMMEDIATE_OPEN_KINDS = frozenset(
    {FailureKind.QUOTA, FailureKind.RATE_LIMIT, FailureKind.AUTH}
)


def retry_hint_seconds(message: str | None) -> float | None:
    """Read a provider's retry hint ("try again in 10s") when present."""
    match = _RETRY_HINT_RE.search(message or "")
    if not match:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    unit = (match.group(2) or "s").lower()
    if unit.startswith("ms") or unit.startswith("millisecond"):
        value /= 1000
    elif unit.startswith("m"):
        value *= 60
    return value if value >= 0 else None


def cooldown_for(kind: FailureKind, message: str | None = None) -> float:
    """Bounded cooldown, preferring the provider's own retry hint."""
    hinted = retry_hint_seconds(message)
    base = FAILURE_COOLDOWNS.get(kind.value, CIRCUIT_COOLDOWN_SECONDS)
    if hinted is not None:
        # Small buffer so the next legitimate request is after the window.
        base = hinted + 1.0
    return max(MIN_COOLDOWN_SECONDS, min(MAX_COOLDOWN_SECONDS, base))


@dataclass
class ProviderEntry:
    name: str
    client: AIClient
    model: str
    capabilities: frozenset[str] = frozenset({CAPABILITY_TEXT})
    #: production | development | trial | disabled | paid (see service.py).
    tier: str = "production"


@dataclass
class ProviderHealth:
    calls: int = 0
    failures: int = 0
    consecutive_failures: int = 0
    open_until: float = 0.0
    last_kind: str | None = None
    last_latency_ms: float | None = None
    #: Short, sanitized failure text (never headers or keys).
    last_error: str | None = None


class AIService:
    """Ordered, capability-aware AI provider chain."""

    provider = "chain"

    def __init__(
        self,
        providers: list[ProviderEntry],
        *,
        max_attempts_per_provider: int = 2,
        base_backoff: float = 0.8,
        backoff_cap: float = 8.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        rng: Callable[[], float] = random.random,
    ) -> None:
        if not providers:
            raise ValueError("AIService needs at least one provider.")
        self._providers = list(providers)
        self._max_attempts = max(1, max_attempts_per_provider)
        self._base_backoff = base_backoff
        self._backoff_cap = backoff_cap
        self._sleep = sleep
        self._clock = clock
        self._rng = rng
        self._lock = threading.Lock()
        self._health: dict[str, ProviderHealth] = {entry.name: ProviderHealth() for entry in self._providers}
        self.model = self._providers[0].model

    @property
    def providers(self) -> list[str]:
        return [entry.name for entry in self._providers]

    def capabilities(self) -> dict[str, list[str]]:
        return {entry.name: sorted(entry.capabilities) for entry in self._providers}

    def tiers(self) -> dict[str, str]:
        """Eligibility tier per provider, for diagnostics only."""
        return {entry.name: entry.tier for entry in self._providers}

    def supports(self, capability: str) -> bool:
        return any(capability in entry.capabilities for entry in self._providers)

    def health(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            now = self._clock()
            return {
                name: {
                    "calls": state.calls,
                    "failures": state.failures,
                    "circuitOpen": state.open_until > now,
                    "cooldownSeconds": round(max(0.0, state.open_until - now), 1),
                    "lastFailure": state.last_kind,
                    "lastLatencyMs": state.last_latency_ms,
                    "lastError": state.last_error,
                }
                for name, state in self._health.items()
            }

    def generate_json(
        self,
        schema: type[T],
        prompt: str,
        system_prompt: str | None = None,
        timeout: float = 60.0,
        capability: str = CAPABILITY_TEXT,
        images: list[ImageInput] | None = None,
        usage_guard: Callable[[], None] | None = None,
    ) -> tuple[dict[str, Any], Usage]:
        if images and capability != CAPABILITY_VISION:
            # Explicit check: image input must be requested as a vision call,
            # never quietly downgraded to text-only analysis.
            raise AIUnavailableError("Image input requires the vision capability.")
        eligible = [entry for entry in self._providers if capability in entry.capabilities]
        if not eligible:
            raise AIUnavailableError("That AI capability is not available with the configured providers.")

        # Meter the logical request once: provider retries and fallbacks below
        # are one user-visible AI request, not one per attempt.
        try:
            (usage_guard or record_ai_usage_if_scoped)()
        except LimitExceeded as exc:
            raise AIUsageLimitError(str(exc)) from exc

        # One logical request must finish well inside the client's patience:
        # cap the whole provider walk, not just each HTTP call.
        deadline = self._clock() + max(1.0, timeout * 1.5)
        failures: list[str] = []
        for entry in eligible:
            if self._circuit_open(entry.name):
                logger.info("AI provider %s skipped: circuit open", entry.name)
                continue
            for attempt in range(self._max_attempts):
                remaining = deadline - self._clock()
                if remaining <= 0:
                    failures.append(f"{entry.name}:deadline")
                    break
                started = self._clock()
                try:
                    call_kwargs: dict[str, Any] = {}
                    if images:
                        call_kwargs["images"] = images
                    raw, usage = entry.client.generate_json(
                        schema,
                        prompt,
                        system_prompt=system_prompt,
                        timeout=min(timeout, remaining),
                        **call_kwargs,
                    )
                except AIError as exc:
                    kind = classify_failure(exc.status_code, str(exc))
                    # Keep the reason (never headers or keys) for production diagnosis.
                    logger.warning(
                        "AI provider %s failed (%s, status=%s): %s",
                        entry.name,
                        kind.value,
                        exc.status_code,
                        sanitize_provider_error(str(exc)),
                    )
                    self._record_failure(entry.name, kind, str(exc))
                    failures.append(f"{entry.name}:{kind.value}")
                    if kind in (FailureKind.QUOTA, FailureKind.RATE_LIMIT, FailureKind.AUTH) or attempt + 1 >= self._max_attempts:
                        # The circuit now has a cooldown: do not hammer a
                        # still-limited provider inside this request.
                        break
                    pause = self._backoff(attempt)
                    if remaining - pause < MIN_RETRY_WINDOW_SECONDS:
                        failures.append(f"{entry.name}:deadline")
                        break
                    self._sleep(pause)
                    continue
                except Exception as exc:  # unexpected provider bug: never take the app down
                    if isinstance(exc, httpx.TimeoutException):
                        kind = FailureKind.TIMEOUT
                    elif isinstance(exc, httpx.TransportError):
                        kind = FailureKind.TRANSIENT
                    else:
                        kind = FailureKind.UNKNOWN
                    logger.warning(
                        "AI provider %s raised %s (%s): %s",
                        entry.name,
                        type(exc).__name__,
                        kind.value,
                        sanitize_provider_error(str(exc)),
                    )
                    self._record_failure(entry.name, kind, f"{type(exc).__name__}: {exc}")
                    failures.append(f"{entry.name}:{kind.value}")
                    if kind in (FailureKind.TRANSIENT, FailureKind.TIMEOUT) and attempt + 1 < self._max_attempts:
                        pause = self._backoff(attempt)
                        if remaining - pause < MIN_RETRY_WINDOW_SECONDS:
                            failures.append(f"{entry.name}:deadline")
                            break
                        self._sleep(pause)
                        continue
                    break
                try:
                    validated = schema.model_validate(raw)
                except ValidationError:
                    self._record_failure(
                        entry.name, FailureKind.INVALID_OUTPUT, "structured output failed validation"
                    )
                    failures.append(f"{entry.name}:invalid_output")
                    break
                self._record_success(entry.name, latency_ms=(self._clock() - started) * 1000)
                usage.provider = entry.name
                logger.info(
                    "AI generation served by %s (%s), tokens=%s",
                    entry.name,
                    usage.model or entry.model,
                    usage.input_tokens + usage.output_tokens,
                )
                return validated.model_dump(), usage

        logger.warning("All AI providers failed: %s", ", ".join(failures) or "no eligible provider")
        if failures and all(
            item.endswith(":timeout") or item.endswith(":deadline") for item in failures
        ):
            raise AIUnavailableError("The AI provider took too long to respond. Please try again.")
        raise AIUnavailableError("AI is temporarily unavailable. Please try again later.")

    # -- internals ---------------------------------------------------------

    def _backoff(self, attempt: int) -> float:
        """Exponential backoff with jitter so parallel workers do not stampede."""
        delay = min(self._backoff_cap, self._base_backoff * (2**attempt))
        return delay * (0.5 + self._rng() * 0.5)

    def _circuit_open(self, name: str) -> bool:
        with self._lock:
            return self._health[name].open_until > self._clock()

    def _record_success(self, name: str, latency_ms: float | None = None) -> None:
        with self._lock:
            state = self._health[name]
            state.calls += 1
            state.consecutive_failures = 0
            state.open_until = 0.0
            state.last_latency_ms = round(latency_ms, 1) if latency_ms is not None else None
            state.last_error = None

    def _record_failure(self, name: str, kind: FailureKind, error: str | None = None) -> None:
        with self._lock:
            state = self._health[name]
            state.calls += 1
            state.failures += 1
            state.consecutive_failures += 1
            state.last_kind = kind.value
            state.last_error = sanitize_provider_error(error or kind.value, limit=200)
            if kind in IMMEDIATE_OPEN_KINDS or state.consecutive_failures >= CIRCUIT_FAILURE_THRESHOLD:
                # Temporary, bounded cooldown. The provider stays first in the
                # chain and is retried on the next request after it expires.
                cooldown = cooldown_for(kind, error)
                state.open_until = max(state.open_until, self._clock() + cooldown)
