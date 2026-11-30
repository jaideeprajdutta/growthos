"""Customer feedback routes, scoped to the authenticated workspace."""

from collections.abc import Sequence

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user, get_workspace
from app.db.session import get_db
from app.models.workspaces import User, Workspace
from app.repositories import feedback_repository
from app.schemas.feedback import FeedbackCreate, FeedbackOut, feedback_out

router = APIRouter(tags=["feedback"])


@router.post("/feedback", response_model=FeedbackOut, status_code=status.HTTP_201_CREATED)
def submit_feedback(
    data: FeedbackCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> FeedbackOut:
    item = feedback_repository.create(db, workspace.id, current_user.id, data)
    return feedback_out(item)


@router.get("/feedback", response_model=list[FeedbackOut])
def list_my_feedback(
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> Sequence[FeedbackOut]:
    return [feedback_out(item) for item in feedback_repository.list_for_workspace(db, workspace.id)]
