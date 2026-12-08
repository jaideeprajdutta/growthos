"""Structured AI generation with validation, retries and usage tracking."""

import logging
import time
from typing import Callable, TypeVar

from pydantic import BaseModel

from app.ai.client import AIClient, AIError, StructuredResult
from app.ai.service import get_ai_client

logger = logging.getLogger("growthos.ai")
T = TypeVar("T", bound=BaseModel)


def generate_structured(
    schema: type[T],
    prompt: str,
    system_prompt: str | None = None,
    client: AIClient | None = None,
    timeout: float = 60.0,
    retries: int = 3,
    usage_guard: Callable[[], None] | None = None,
) -> StructuredResult[T]:
    """Generate a validated ``schema`` instance via the configured AI client.

    Retries with exponential backoff; raises ``AIError`` when no client is
    configured or generation fails after all attempts.
    """
    if client is None:
        client = get_ai_client()
        if client is None:
            raise AIError("No AI provider is configured. Set AI_PROVIDER and an API key.")

    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            guard_kwargs = {"usage_guard": usage_guard} if usage_guard is not None else {}
            # Feed the previous rejection back: retrying the identical prompt
            # just reproduces the same mistake.
            attempt_prompt = prompt
            if last_error is not None:
                attempt_prompt += (
                    "\n\nYour previous response was rejected: "
                    + str(last_error)[:500]
                    + "\nReturn the complete corrected JSON."
                )
            raw, usage = client.generate_json(
                schema, attempt_prompt, system_prompt=system_prompt, timeout=timeout, **guard_kwargs
            )
            result = schema.model_validate(raw)
            total_tokens = usage.input_tokens + usage.output_tokens
            logger.info(
                "AI structured generation succeeded: schema=%s model=%s tokens=%s",
                schema.__name__,
                usage.model,
                total_tokens,
            )
            return StructuredResult(result=result, usage=usage, model=usage.model)
        except AIError as exc:
            # The provider chain already retried and fell back; retrying the
            # whole chain here would multiply timeouts and meter the same
            # logical request again. Preserve the status (e.g. a 429 limit).
            logger.warning("AI structured generation failed without retry: %s", exc)
            raise
        except Exception as exc:  # validation/parse failure: one more attempt is useful
            last_error = exc
            logger.warning("AI structured generation attempt %s/%s failed: %s", attempt, retries, exc)
            if attempt < retries:
                time.sleep(min(2 ** (attempt - 1), 8))
    raise AIError(f"AI structured generation failed after {retries} attempts: {last_error}")
