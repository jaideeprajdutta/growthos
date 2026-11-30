"""Authenticated first-party product event ingestion."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user, get_workspace
from app.db.session import get_db
from app.models.workspaces import User, Workspace
from app.schemas.product_events import ProductEventAck, ProductEventCreate
from app.services import analytics_service

router = APIRouter(tags=["product-analytics"])


@router.post("/product-events", response_model=ProductEventAck, status_code=status.HTTP_201_CREATED)
def record_product_event(
    data: ProductEventCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ProductEventAck:
    """Record a UI-only event. Repeated event ids are acknowledged once."""
    recorded = analytics_service.record_event(
        db,
        current_user,
        workspace.id,
        data.eventType,
        data.metadata,
        event_id=data.eventId,
    )
    return ProductEventAck(eventId=data.eventId, status="recorded" if recorded else "duplicate")
