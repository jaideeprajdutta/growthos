"""AI status route."""

from fastapi import APIRouter

from app.ai import get_ai_client
from app.ai.service import resolve_model
from app.schemas.ai import AIProviderStatusOut, AIStatusOut

router = APIRouter(tags=["ai"])


@router.get("/ai/status", response_model=AIStatusOut)
def ai_status() -> AIStatusOut:
    """Report whether AI is configured, which providers exist and their health."""
    client = get_ai_client()
    capabilities = client.capabilities() if client is not None and hasattr(client, "capabilities") else {}
    health = client.health() if client is not None and hasattr(client, "health") else {}
    order = list(capabilities)
    provider = order[0] if order else None
    model = client.model if client is not None else None
    tiers = client.tiers() if client is not None and hasattr(client, "tiers") else {}
    providers = [
        AIProviderStatusOut(
            name=name,
            capabilities=caps,
            tier=tiers.get(name),
            circuitOpen=bool(health.get(name, {}).get("circuitOpen")),
            calls=int(health.get(name, {}).get("calls") or 0),
            failures=int(health.get(name, {}).get("failures") or 0),
            lastFailure=health.get(name, {}).get("lastFailure"),
            lastLatencyMs=health.get(name, {}).get("lastLatencyMs"),
            lastError=health.get(name, {}).get("lastError"),
        )
        for name, caps in capabilities.items()
    ]
    return AIStatusOut(
        configured=client is not None,
        provider=provider,
        model=model,
        model_source=resolve_model(provider)[1] if client is not None and provider else None,
        fallbackOrder=order,
        providers=providers,
    )
