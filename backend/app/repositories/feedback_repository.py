"""Feedback repository — workspace-scoped writes and internal admin reads."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models import Feedback, User
from app.schemas.feedback import FeedbackCategory, FeedbackCreate, FeedbackStatus, FeedbackStatusUpdate


def create(db: Session, workspace_id: str, user_id: str, data: FeedbackCreate) -> Feedback:
    item = Feedback(
        workspace_id=workspace_id,
        user_id=user_id,
        category=data.category,
        message=data.message,
        context=data.context,
        rating=data.rating,
        status="new",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def list_for_workspace(db: Session, workspace_id: str) -> Sequence[Feedback]:
    return db.execute(
        select(Feedback)
        .where(Feedback.workspace_id == workspace_id)
        .order_by(Feedback.created_at.desc(), Feedback.id.desc())
    ).scalars().all()


def list_for_admin(
    db: Session,
    status: FeedbackStatus | None = None,
    category: FeedbackCategory | None = None,
) -> list[tuple[Feedback, User]]:
    query = select(Feedback, User).join(User, User.id == Feedback.user_id)
    if status is not None:
        query = query.where(Feedback.status == status)
    if category is not None:
        query = query.where(Feedback.category == category)
    return db.execute(query.order_by(Feedback.created_at.desc(), Feedback.id.desc())).all()


def require_for_admin(db: Session, feedback_id: str) -> Feedback:
    item = db.get(Feedback, feedback_id)
    if item is None:
        raise NotFoundError(f"Feedback {feedback_id} not found.")
    return item


def update_status(db: Session, item: Feedback, data: FeedbackStatusUpdate) -> Feedback:
    item.status = data.status
    db.commit()
    db.refresh(item)
    return item
