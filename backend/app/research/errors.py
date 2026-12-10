"""User-safe research error messages.

Internal exception detail belongs in server logs, never in API fields that the
frontend renders. These helpers keep known domain messages (robots, unsafe URL,
unsupported content) and replace unexpected failures with a neutral sentence.
"""

from app.ai.client import AIError
from app.core.exceptions import DomainValidationError


def user_safe_detail(exc: BaseException, fallback: str = "The source could not be processed.") -> str:
    """Return a short, non-sensitive message suitable for UI display."""
    if isinstance(exc, (ValueError, DomainValidationError)):
        text = str(exc).strip()
        return text[:300] if text else fallback
    if isinstance(exc, AIError):
        # Provider detail can contain response bodies; it is logged separately.
        return "The AI step for this source could not be completed."
    status = getattr(exc, "status_code", None)
    if status is None:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
    if isinstance(status, int):
        return f"The source returned HTTP {status}."
    return fallback
