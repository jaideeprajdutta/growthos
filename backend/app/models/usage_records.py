"""UsageRecord — one metered operation for persistent rolling-window limits.

Rows are append-only facts ("this workspace/user consumed N units of an
operation at this time"). Limits are enforced by counting the rows in the last
24 hours under a database lock, so several Render processes share one view and
a restart never forgets usage.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, new_id, utc_now


class UsageRecord(Base):
    __tablename__ = "usage_records"
    __table_args__ = (
        Index("ix_usage_records_workspace_operation_created", "workspace_id", "operation", "created_at"),
        Index("ix_usage_records_user_operation_created", "user_id", "operation", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id"), nullable=False, index=True
    )
    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )
    #: research_run | research_resume | ai_request
    operation: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    research_run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("research_runs.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
