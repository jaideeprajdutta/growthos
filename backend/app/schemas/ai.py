"""AI status schema."""

from typing import Optional

from pydantic import BaseModel


class AIProviderStatusOut(BaseModel):
    """One configured provider, without credentials or request contents."""

    name: str
    capabilities: list[str] = []
    #: production | development | trial | disabled | paid
    tier: Optional[str] = None
    circuitOpen: bool = False
    calls: int = 0
    failures: int = 0
    lastFailure: Optional[str] = None
    lastLatencyMs: Optional[float] = None
    lastError: Optional[str] = None


class AIStatusOut(BaseModel):
    configured: bool
    provider: Optional[str]
    model: Optional[str]
    #: "env" when AI_MODEL is set explicitly, "provider-env" for a
    #: <PROVIDER>_MODEL override, "default" for the built-in fallback, None
    #: when no provider is configured.
    model_source: Optional[str] = None
    #: What the environment requested (may differ from the resolved model).
    requested_model: Optional[str] = None
    #: Safe explanation of a model substitution, e.g. a retired model id.
    model_note: Optional[str] = None
    #: Configured provider priority (preferred first).
    fallbackOrder: list[str] = []
    #: Health for each configured provider (in-memory, per process).
    providers: list[AIProviderStatusOut] = []
