"""AI status route."""

from fastapi import APIRouter

from app.ai import get_ai_client
from app.ai.service import resolve_model
from app.core.config import settings
from app.schemas.ai import AIStatusOut

router = APIRouter(tags=["ai"])


@router.get("/ai/status", response_model=AIStatusOut)
def ai_status() -> AIStatusOut:
    """Report whether an AI provider is configured and the active model."""
    client = get_ai_client()
    provider = settings.ai_provider or None
    model_source = resolve_model(provider)[1] if client is not None and provider else None
    return AIStatusOut(
        configured=client is not None,
        provider=provider,
        model=client.model if client is not None else None,
        model_source=model_source,
    )
