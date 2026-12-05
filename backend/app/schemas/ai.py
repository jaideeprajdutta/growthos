"""AI status schema."""

from typing import Optional

from pydantic import BaseModel


class AIStatusOut(BaseModel):
    configured: bool
    provider: Optional[str]
    model: Optional[str]
    #: "env" when AI_MODEL is set explicitly, "default" for the built-in
    #: fallback, None when no provider is configured.
    model_source: Optional[str] = None
