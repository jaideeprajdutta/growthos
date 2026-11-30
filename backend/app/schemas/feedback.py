"""Feedback request and response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.feedback import Feedback

FeedbackCategory = Literal["general", "bug", "feature"]
FeedbackStatus = Literal["new", "reviewing", "planned", "resolved", "rejected"]


def _clean_text(value: str) -> str:
    """Normalise line endings and reject embedded control characters."""
    cleaned = value.replace("\r\n", "\n").replace("\r", "\n")
    if any(ord(character) < 32 and character not in "\n\t" for character in cleaned):
        raise ValueError("Feedback contains unsupported control characters.")
    return cleaned.strip()


class FeedbackCreate(BaseModel):
    category: FeedbackCategory
    message: str = Field(min_length=10, max_length=4000)
    context: str | None = Field(default=None, max_length=1000)
    rating: int | None = Field(default=None, ge=1, le=5)

    @field_validator("message")
    @classmethod
    def meaningful_message(cls, value: str) -> str:
        cleaned = _clean_text(value)
        if len(cleaned) < 10:
            raise ValueError("Please describe the feedback in at least 10 characters.")
        return cleaned

    @field_validator("context")
    @classmethod
    def clean_context(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_text(value) or None


class FeedbackStatusUpdate(BaseModel):
    status: FeedbackStatus


class FeedbackOut(BaseModel):
    id: str
    category: FeedbackCategory
    message: str
    context: str | None
    rating: int | None
    status: FeedbackStatus
    createdAt: datetime
    updatedAt: datetime


class AdminFeedbackOut(FeedbackOut):
    workspaceId: str
    userEmail: str
    userName: str


def feedback_out(item: Feedback) -> FeedbackOut:
    return FeedbackOut(
        id=item.id,
        category=item.category,  # type: ignore[arg-type]
        message=item.message,
        context=item.context,
        rating=item.rating,
        status=item.status,  # type: ignore[arg-type]
        createdAt=item.created_at,
        updatedAt=item.updated_at,
    )


def admin_feedback_out(item: Feedback, email: str, display_name: str) -> AdminFeedbackOut:
    return AdminFeedbackOut(
        id=item.id,
        category=item.category,  # type: ignore[arg-type]
        message=item.message,
        context=item.context,
        rating=item.rating,
        status=item.status,  # type: ignore[arg-type]
        createdAt=item.created_at,
        updatedAt=item.updated_at,
        workspaceId=item.workspace_id,
        userEmail=email,
        userName=display_name,
    )
