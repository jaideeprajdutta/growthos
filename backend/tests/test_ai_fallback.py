import httpx
from pydantic import BaseModel
import pytest

from app.ai.client import AIError, Usage
from app.ai.registry import (
    AIUnavailableError,
    AIService,
    CAPABILITY_TEXT,
    CAPABILITY_VISION,
    FailureKind,
    ProviderEntry,
    classify_failure,
)


class Answer(BaseModel):
    value: int
    label: str = "ok"


class FakeClient:
    """Scripted provider: repeats its last outcome once the script runs out."""

    provider = "fake"

    def __init__(self, name: str, outcomes: list[object]):
        self.name = name
        self.outcomes = outcomes
        self.calls = 0

    def generate_json(self, schema, prompt, system_prompt=None, timeout=60.0):
        self.calls += 1
        outcome = self.outcomes[min(self.calls - 1, len(self.outcomes) - 1)]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome, Usage(input_tokens=1, output_tokens=2, model=f"{self.name}-model")


def make_service(*clients: FakeClient, max_attempts: int = 2):
    sleeps: list[float] = []
    service = AIService(
        [ProviderEntry(name=client.name, client=client, model=f"{client.name}-model") for client in clients],
        max_attempts_per_provider=max_attempts,
        sleep=sleeps.append,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )
    return service, sleeps


def test_primary_provider_answers_without_fallback():
    primary = FakeClient("primary", [{"value": 1}])
    secondary = FakeClient("secondary", [{"value": 2}])
    service, sleeps = make_service(primary, secondary)

    payload, usage = service.generate_json(Answer, "prompt")

    assert payload == {"value": 1, "label": "ok"}
    assert usage.model == "primary-model"
    assert secondary.calls == 0
    assert sleeps == []


def test_quota_exhaustion_moves_to_fallback_without_retrying():
    primary = FakeClient("primary", [AIError("Gemini API error 429: quota exceeded", 429)])
    secondary = FakeClient("secondary", [{"value": 2}])
    service, sleeps = make_service(primary, secondary)

    payload, _ = service.generate_json(Answer, "prompt")

    assert payload["value"] == 2
    assert primary.calls == 1  # quota is not retried
    assert secondary.calls == 1
    assert sleeps == []


def test_transient_failure_is_retried_before_fallback():
    primary = FakeClient("primary", [AIError("OpenAI API error 500: boom", 500), {"value": 3}])
    secondary = FakeClient("secondary", [{"value": 4}])
    service, sleeps = make_service(primary, secondary, max_attempts=2)

    payload, _ = service.generate_json(Answer, "prompt")

    assert payload["value"] == 3
    assert primary.calls == 2
    assert secondary.calls == 0
    assert len(sleeps) == 1


def test_rate_limit_is_retried_and_then_falls_back():
    primary = FakeClient("primary", [AIError("429 rate limit", 429)])
    secondary = FakeClient("secondary", [{"value": 5}])
    service, _ = make_service(primary, secondary, max_attempts=2)

    payload, _ = service.generate_json(Answer, "prompt")

    assert payload["value"] == 5
    assert primary.calls == 2  # one retry for the rate limit
    assert secondary.calls == 1


def test_invalid_structured_output_falls_back():
    primary = FakeClient("primary", [{"value": "not-a-number"}])
    secondary = FakeClient("secondary", [{"value": 6}])
    service, _ = make_service(primary, secondary)

    payload, _ = service.generate_json(Answer, "prompt")

    assert payload["value"] == 6
    assert secondary.calls == 1


def test_all_providers_unavailable_raises_user_safe_error():
    primary = FakeClient("primary", [AIError("429 quota exhausted", 429)])
    secondary = FakeClient("secondary", [AIError("401 invalid key", 401)])
    service, _ = make_service(primary, secondary)

    with pytest.raises(AIUnavailableError) as error:
        service.generate_json(Answer, "prompt")

    assert "temporarily unavailable" in str(error.value)
    assert "primary" not in str(error.value)
    assert service.health()["primary"]["lastFailure"] == "quota"


def test_circuit_breaker_skips_a_failing_provider():
    primary = FakeClient("primary", [AIError("401 invalid key", 401)])
    secondary = FakeClient("secondary", [{"value": 7}])
    service, _ = make_service(primary, secondary)

    for _ in range(4):
        payload, _ = service.generate_json(Answer, "prompt")
        assert payload["value"] == 7

    # Three failures open the circuit; the fourth call skips the provider.
    assert primary.calls == 3
    assert service.health()["primary"]["circuitOpen"] is True


def test_vision_request_is_never_downgraded_to_text():
    primary = FakeClient("primary", [{"value": 8}])
    service, _ = make_service(primary)

    assert service.supports(CAPABILITY_TEXT) is True
    assert service.supports(CAPABILITY_VISION) is False
    with pytest.raises(AIUnavailableError):
        service.generate_json(Answer, "describe this chart", capability=CAPABILITY_VISION)
    assert primary.calls == 0


class RaisingClient:
    provider = "fake"

    def __init__(self, error: Exception):
        self.error = error
        self.calls = 0

    def generate_json(self, schema, prompt, system_prompt=None, timeout=60.0, images=None):
        self.calls += 1
        raise self.error


def test_transport_timeout_is_retried_then_falls_back():
    timeout_client = RaisingClient(httpx.ReadTimeout("read timed out"))
    secondary = FakeClient("secondary", [{"value": 9}])
    service = AIService(
        [
            ProviderEntry(name="timeout", client=timeout_client, model="t"),
            ProviderEntry(name="secondary", client=secondary, model="s"),
        ],
        max_attempts_per_provider=2,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )

    payload, _usage = service.generate_json(Answer, "prompt")

    assert payload["value"] == 9
    assert timeout_client.calls == 2  # one bounded retry for a transient timeout
    assert secondary.calls == 1


def test_unknown_provider_exception_is_not_retried():
    broken = RaisingClient(RuntimeError("unexpected bug"))
    secondary = FakeClient("secondary", [{"value": 10}])
    service = AIService(
        [
            ProviderEntry(name="broken", client=broken, model="b"),
            ProviderEntry(name="secondary", client=secondary, model="s"),
        ],
        max_attempts_per_provider=2,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )

    payload, _usage = service.generate_json(Answer, "prompt")

    assert payload["value"] == 10
    assert broken.calls == 1  # unknown bugs are not amplified by retries


def test_provider_chain_respects_an_overall_deadline():
    now = [0.0]

    def sleep(seconds: float) -> None:
        now[0] += 50.0

    first = FakeClient("first", [AIError("500 boom", 500)])
    second = FakeClient("second", [{"value": 1}])
    service = AIService(
        [
            ProviderEntry(name="first", client=first, model="first-model"),
            ProviderEntry(name="second", client=second, model="second-model"),
        ],
        max_attempts_per_provider=3,
        sleep=sleep,
        clock=lambda: now[0],
        rng=lambda: 0.5,
    )

    with pytest.raises(AIUnavailableError):
        service.generate_json(Answer, "prompt", timeout=60.0)

    # 90s budget: the second attempt ends at 100s, so nothing else is tried.
    assert first.calls == 2
    assert second.calls == 0


@pytest.mark.parametrize(
    ("status", "message", "expected"),
    [
        (429, "quota exceeded", FailureKind.QUOTA),
        (429, "rate limit reached", FailureKind.RATE_LIMIT),
        (503, "unavailable", FailureKind.TRANSIENT),
        (None, "connection reset", FailureKind.TRANSIENT),
        (401, "bad key", FailureKind.AUTH),
        (400, "bad request", FailureKind.UNKNOWN),
    ],
)
def test_failure_classification(status, message, expected):
    assert classify_failure(status, message) is expected
