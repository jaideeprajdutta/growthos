import threading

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
    cooldown_for,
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


def test_rate_limit_opens_cooldown_and_falls_back():
    primary = FakeClient("primary", [AIError("429 rate limit", 429)])
    secondary = FakeClient("secondary", [{"value": 5}])
    service, sleeps = make_service(primary, secondary, max_attempts=2)

    payload, _ = service.generate_json(Answer, "prompt")

    assert payload["value"] == 5
    assert primary.calls == 1  # a limited provider is not retried immediately
    assert secondary.calls == 1
    assert sleeps == []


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


def test_auth_failure_opens_the_circuit_immediately():
    primary = FakeClient("primary", [AIError("401 invalid key", 401)])
    secondary = FakeClient("secondary", [{"value": 7}])
    service, _ = make_service(primary, secondary)

    for _ in range(3):
        payload, _ = service.generate_json(Answer, "prompt")
        assert payload["value"] == 7

    # A bad key is not hammered: one call opens the temporary circuit.
    assert primary.calls == 1
    assert service.health()["primary"]["circuitOpen"] is True
    assert service.health()["primary"]["cooldownSeconds"] > 0


def test_production_hierarchy_switches_gemini_then_groq_then_cloudflare():
    gemini = FakeClient("gemini", [AIError("429 quota exhausted", 429)])
    groq = FakeClient("groq", [AIError("429 rate limit", 429)])
    cloudflare = FakeClient("cloudflare", [{"value": 11}])
    service = AIService(
        [
            ProviderEntry(name="gemini", client=gemini, model="gemini-model"),
            ProviderEntry(name="groq", client=groq, model="groq-model"),
            ProviderEntry(name="cloudflare", client=cloudflare, model="cf-model"),
        ],
        max_attempts_per_provider=2,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )

    payload, usage = service.generate_json(Answer, "prompt")

    assert payload["value"] == 11
    assert usage.provider == "cloudflare"
    assert (gemini.calls, groq.calls, cloudflare.calls) == (1, 1, 1)


def test_auth_failure_falls_back_to_the_next_provider():
    primary = FakeClient("primary", [AIError("401 invalid key", 401)])
    secondary = FakeClient("secondary", [{"value": 12}])
    service, _ = make_service(primary, secondary)

    payload, usage = service.generate_json(Answer, "prompt")

    assert payload["value"] == 12
    assert usage.provider == "secondary"
    assert primary.calls == 1


def test_timeout_falls_through_gemini_groq_to_cloudflare():
    gemini = RaisingClient(httpx.ReadTimeout("gemini timed out"))
    groq = RaisingClient(httpx.ReadTimeout("groq timed out"))
    cloudflare = FakeClient("cloudflare", [{"value": 13}])
    service = AIService(
        [
            ProviderEntry(name="gemini", client=gemini, model="gemini-model"),
            ProviderEntry(name="groq", client=groq, model="groq-model"),
            ProviderEntry(name="cloudflare", client=cloudflare, model="cf-model"),
        ],
        max_attempts_per_provider=1,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )

    payload, usage = service.generate_json(Answer, "prompt")

    assert payload["value"] == 13
    assert usage.provider == "cloudflare"
    assert (gemini.calls, groq.calls, cloudflare.calls) == (1, 1, 1)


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


def test_timeout_only_failure_is_reported_as_a_timeout():
    client = RaisingClient(httpx.ReadTimeout("read timed out"))
    service = AIService(
        [ProviderEntry(name="timeout", client=client, model="t")],
        max_attempts_per_provider=1,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )
    with pytest.raises(AIUnavailableError) as error:
        service.generate_json(Answer, "prompt")
    assert "took too long" in str(error.value)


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


@pytest.mark.parametrize("target", range(6))
def test_each_of_the_six_providers_can_serve_independently(target):
    names = ["gemini", "groq", "cloudflare", "sambanova", "nvidia", "cohere"]
    clients = []
    for index, name in enumerate(names):
        if index < target:
            clients.append(FakeClient(name, [AIError("429 quota exceeded", 429)]))
        elif index == target:
            clients.append(FakeClient(name, [{"value": index}]))
        else:
            clients.append(FakeClient(name, [{"value": 999}]))
    service = AIService(
        [
            ProviderEntry(
                name=client.name,
                client=client,
                model=f"{client.name}-model",
                capabilities=frozenset({CAPABILITY_TEXT}),
            )
            for client in clients
        ],
        max_attempts_per_provider=1,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )

    payload, usage = service.generate_json(Answer, "prompt")

    assert payload["value"] == target
    assert usage.provider == names[target]
    for later in clients[target + 1 :]:
        assert later.calls == 0


def test_auth_failure_is_not_retried():
    client = RaisingClient(AIError("401 invalid key", 401))
    service = AIService(
        [ProviderEntry(name="auth", client=client, model="m")],
        max_attempts_per_provider=3,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )

    with pytest.raises(AIUnavailableError):
        service.generate_json(Answer, "prompt")

    assert client.calls == 1  # bad credentials are not hammered


def test_circuit_recovers_after_cooldown():
    now = [0.0]
    client = FakeClient(
        "primary",
        [
            AIError("500 boom", 500),
            AIError("500 boom", 500),
            AIError("500 boom", 500),
            {"value": 42},
        ],
    )
    service = AIService(
        [ProviderEntry(name="primary", client=client, model="m")],
        max_attempts_per_provider=1,
        sleep=lambda seconds: None,
        clock=lambda: now[0],
        rng=lambda: 0.5,
    )
    for _ in range(3):
        with pytest.raises(AIUnavailableError):
            service.generate_json(Answer, "prompt")
    assert service.health()["primary"]["circuitOpen"] is True

    now[0] += 31.0  # transient cooldown elapsed

    payload, _ = service.generate_json(Answer, "prompt")
    assert payload["value"] == 42
    assert client.calls == 4
    assert service.health()["primary"]["circuitOpen"] is False


def test_preferred_provider_returns_after_cooldown():
    now = [0.0]
    primary = FakeClient("primary", [AIError("429 quota exceeded", 429), {"value": 1}])
    secondary = FakeClient("secondary", [{"value": 2}])
    service = AIService(
        [
            ProviderEntry(name="primary", client=primary, model="p"),
            ProviderEntry(name="secondary", client=secondary, model="s"),
        ],
        max_attempts_per_provider=1,
        sleep=lambda seconds: None,
        clock=lambda: now[0],
        rng=lambda: 0.5,
    )

    first, _ = service.generate_json(Answer, "prompt")
    assert first["value"] == 2  # fallback while the preferred provider cools down
    assert (primary.calls, secondary.calls) == (1, 1)

    now[0] += 10
    second, _ = service.generate_json(Answer, "prompt")
    assert second["value"] == 2
    assert (primary.calls, secondary.calls) == (1, 2)  # not hammered during cooldown

    now[0] += 301  # quota cooldown expired
    third, usage = service.generate_json(Answer, "prompt")
    assert third["value"] == 1
    assert usage.provider == "primary"
    assert (primary.calls, secondary.calls) == (2, 2)  # traffic returned to preferred


def test_rate_limit_cooldown_uses_the_provider_retry_hint():
    now = [0.0]
    primary = FakeClient("primary", [AIError("429 rate limit; try again in 5s", 429), {"value": 3}])
    secondary = FakeClient("secondary", [{"value": 4}])
    service = AIService(
        [
            ProviderEntry(name="primary", client=primary, model="p"),
            ProviderEntry(name="secondary", client=secondary, model="s"),
        ],
        max_attempts_per_provider=1,
        sleep=lambda seconds: None,
        clock=lambda: now[0],
        rng=lambda: 0.5,
    )

    service.generate_json(Answer, "prompt")
    cooldown = service.health()["primary"]["cooldownSeconds"]
    assert 5 <= cooldown <= 7  # provider hint (5s) plus a small buffer

    now[0] += 7
    payload, usage = service.generate_json(Answer, "prompt")
    assert payload["value"] == 3
    assert usage.provider == "primary"


def test_cooldown_hints_are_bounded():
    assert cooldown_for(FailureKind.QUOTA) == 300.0
    assert cooldown_for(FailureKind.QUOTA, "try again in 5000s") == 900.0
    assert cooldown_for(FailureKind.RATE_LIMIT, "retry after 2s") == 3.0


def test_concurrent_requests_are_isolated():
    class ConcurrentClient:
        provider = "fake"

        def __init__(self):
            self.calls = 0
            self.lock = threading.Lock()

        def generate_json(self, schema, prompt, system_prompt=None, timeout=60.0, images=None):
            with self.lock:
                self.calls += 1
                value = self.calls
            return {"value": value}, Usage(model="m")

    client = ConcurrentClient()
    service = AIService(
        [ProviderEntry(name="only", client=client, model="m")],
        max_attempts_per_provider=1,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )
    results: list[int] = []
    errors: list[Exception] = []

    def worker() -> None:
        try:
            results.append(service.generate_json(Answer, "prompt")[0]["value"])
        except Exception as exc:  # pragma: no cover - surfaced by the assertion
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert len(results) == 5
    assert client.calls == 5  # no duplicate or lost calls under concurrency


@pytest.mark.parametrize(
    ("status", "message", "expected"),
    [
        (429, "quota exceeded", FailureKind.QUOTA),
        (429, "rate limit reached", FailureKind.RATE_LIMIT),
        (503, "unavailable", FailureKind.TRANSIENT),
        (504, "gateway timeout", FailureKind.TIMEOUT),
        (408, "request timeout", FailureKind.TIMEOUT),
        (None, "connection reset", FailureKind.TRANSIENT),
        (401, "bad key", FailureKind.AUTH),
        (400, "bad request", FailureKind.UNKNOWN),
    ],
)
def test_failure_classification(status, message, expected):
    assert classify_failure(status, message) is expected
