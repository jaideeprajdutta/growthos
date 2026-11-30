"""Product-owner only analytics and feedback views.

Authorization happens server-side through ``require_admin``; hiding navigation
links is never the access control mechanism.
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_admin
from app.db.session import get_db
from app.models.workspaces import User
from app.repositories import feedback_repository
from app.schemas.admin import AdminAnalyticsOut, FeedbackCategoryFilter, FeedbackStatusFilter
from app.schemas.feedback import AdminFeedbackOut, FeedbackStatusUpdate, admin_feedback_out
from app.services import analytics_service

router = APIRouter(tags=["admin"])


@router.get("/admin/analytics", response_model=AdminAnalyticsOut)
def admin_analytics(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminAnalyticsOut:
    return analytics_service.get_admin_analytics(db, days)


@router.get("/admin/feedback", response_model=list[AdminFeedbackOut])
def admin_feedback(
    status_filter: FeedbackStatusFilter | None = Query(default=None, alias="status"),
    category: FeedbackCategoryFilter | None = None,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> list[AdminFeedbackOut]:
    rows = feedback_repository.list_for_admin(db, status_filter, category)
    return [admin_feedback_out(item, user.email or "", user.display_name) for item, user in rows]


@router.patch("/admin/feedback/{feedback_id}/status", response_model=AdminFeedbackOut)
def admin_update_feedback_status(
    feedback_id: str,
    data: FeedbackStatusUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> AdminFeedbackOut:
    item = feedback_repository.require_for_admin(db, feedback_id)
    updated = feedback_repository.update_status(db, item, data)
    user = db.get(User, updated.user_id)
    email = user.email if user and user.email else ""
    display_name = user.display_name if user else "Unknown"
    return admin_feedback_out(updated, email, display_name)
