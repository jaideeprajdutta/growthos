"""Environment-based configuration for the GrowthOS backend.

Configuration comes from environment variables; see ``backend/.env.example``
for the documented variables. No secrets are read from code or committed files.
"""

import os
import re


_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _positive_int(name: str, default: int, minimum: int = 1) -> int:
    """Read a bounded whole-number setting with a conservative default."""
    raw = os.getenv(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError as exc:
        raise ValueError(f"{name} must be a whole number.") from exc
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")
    return value


class Settings:
    """Validated settings loaded from the environment."""

    def __init__(self) -> None:
        database_url = os.getenv("DATABASE_URL", "").strip()
        if not database_url:
            raise ValueError("DATABASE_URL is required (see backend/.env.example).")
        self.database_url = database_url

        raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").strip()
        self.cors_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

        self.environment = (os.getenv("ENVIRONMENT", "development").strip().lower() or "development")
        if self.environment not in ("development", "test", "staging", "production"):
            raise ValueError("ENVIRONMENT must be development, test, staging or production.")
        if self.environment in ("staging", "production"):
            if not self.cors_origins or any(origin == "*" for origin in self.cors_origins):
                raise ValueError("CORS_ORIGINS must be an explicit list of frontend origins in production.")
            if any(not origin.startswith("https://") for origin in self.cors_origins):
                raise ValueError("CORS_ORIGINS must use https:// in production.")

        self.log_level = (os.getenv("LOG_LEVEL", "INFO").strip() or "INFO").upper()
        self.docs_enabled = self.environment != "production" or (
            os.getenv("ENABLE_API_DOCS", "").strip().lower() == "true"
        )

        try:
            self.session_ttl_hours = int(os.getenv("SESSION_TTL_HOURS", "168").strip() or "168")
        except ValueError as exc:
            raise ValueError("SESSION_TTL_HOURS must be a whole number of hours.") from exc
        if self.session_ttl_hours < 1 or self.session_ttl_hours > 720:
            raise ValueError("SESSION_TTL_HOURS must be between 1 and 720.")

        self.allow_registration = os.getenv("ALLOW_REGISTRATION", "true").strip().lower() != "false"

        admin_emails = {
            email.strip().lower()
            for email in os.getenv("ADMIN_EMAILS", "").split(",")
            if email.strip()
        }
        if any(not _EMAIL_PATTERN.fullmatch(email) for email in admin_emails):
            raise ValueError("ADMIN_EMAILS must be a comma-separated list of valid email addresses.")
        self.admin_emails = frozenset(admin_emails)

        self.ai_provider_names = (
            "gemini",
            "groq",
            "cloudflare",
            "sambanova",
            "nvidia",
            "cohere",
            "openai",
            "anthropic",
        )
        ai_provider = os.getenv("AI_PROVIDER", "").strip().lower()
        if ai_provider not in ("", *self.ai_provider_names):
            raise ValueError(
                "AI_PROVIDER must be one of: " + ", ".join(self.ai_provider_names) + "."
            )
        self.ai_provider = ai_provider
        self.ai_api_key = (
            os.getenv("AI_API_KEY")
            or os.getenv("GEMINI_API_KEY")
            or os.getenv("OPENAI_API_KEY")
            or os.getenv("ANTHROPIC_API_KEY")
            or ""
        ).strip()
        self.ai_model = os.getenv("AI_MODEL", "").strip()

        # Per-provider keys let the service fall back between providers. The
        # legacy single AI_API_KEY still applies to the preferred provider.
        self.ai_provider_keys = {
            name: (os.getenv(f"{name.upper()}_API_KEY") or "").strip()
            for name in self.ai_provider_names
        }
        # Cloudflare uses a token rather than an "API key".
        self.cloudflare_account_id = (os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip()
        self.ai_provider_keys["cloudflare"] = self.ai_provider_keys["cloudflare"] or (
            os.getenv("CLOUDFLARE_API_TOKEN") or ""
        ).strip()
        # <PROVIDER>_MODEL overrides one provider; AI_MODEL still names the
        # preferred provider's model.
        self.ai_provider_models = {
            name: (os.getenv(f"{name.upper()}_MODEL") or "").strip()
            for name in self.ai_provider_names
        }
        self.ai_disabled_providers = frozenset(
            name.strip().lower()
            for name in os.getenv("AI_DISABLED_PROVIDERS", "").split(",")
            if name.strip()
        )
        # Per-provider structured-output mode: json_schema | json_object | prompt.
        self.ai_provider_structured_modes = {
            name: (os.getenv(f"{name.upper()}_STRUCTURED_MODE") or "").strip().lower()
            for name in self.ai_provider_names
        }
        if ai_provider and self.ai_api_key:
            self.ai_provider_keys[ai_provider] = self.ai_provider_keys[ai_provider] or self.ai_api_key
        raw_order = os.getenv("AI_FALLBACK_ORDER", "").strip()
        # Default production pool only; development/trial providers must be
        # opted into explicitly (and are filtered out in production anyway).
        self.ai_fallback_order = [
            name.strip().lower() for name in raw_order.split(",") if name.strip()
        ] or ["gemini", "groq", "cloudflare"]
        try:
            self.ai_max_provider_attempts = int(os.getenv("AI_MAX_PROVIDER_ATTEMPTS", "2").strip() or "2")
        except ValueError as exc:
            raise ValueError("AI_MAX_PROVIDER_ATTEMPTS must be a whole number.") from exc

        # Persistent rolling-window usage limits. Defaults are deliberately
        # conservative for a free-tier single instance; operators can raise
        # them without code changes. 0 is not allowed: usage is never unlimited
        # by accident.
        self.research_runs_per_workspace_per_day = _positive_int("RESEARCH_RUNS_PER_WORKSPACE_PER_DAY", 10)
        self.research_runs_per_user_per_day = _positive_int("RESEARCH_RUNS_PER_USER_PER_DAY", 5)
        self.ai_requests_per_workspace_per_day = _positive_int("AI_REQUESTS_PER_WORKSPACE_PER_DAY", 100)
        self.max_concurrent_research = _positive_int("MAX_CONCURRENT_RESEARCH", 2)

    def is_admin(self, email: str | None) -> bool:
        """Return true when an email is on the server-side admin allowlist."""
        if not email:
            return False
        return email.strip().lower() in self.admin_emails


settings = Settings()
