"""Execution task models - Stage 5 human-controlled delivery tracking.

A task records real work derived from a strategy, experiment, workflow finding
or improvement (or created manually). Dependencies are first-class rows and
every mutation appends an immutable activity entry, so history survives task
edits and source changes.
"""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id, utc_now


class ExecutionTask(Base, TimestampMixin):
    __tablename__ = "execution_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    objective: Mapped[str] = mapped_column(Text, nullable=False, default="")
    expected_deliverable: Mapped[str] = mapped_column(Text, nullable=False, default="")

    owner_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )
    owner_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")

    status: Mapped[str] = mapped_column(String(30), nullable=False, default="backlog", index=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    priority_rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    estimated_effort_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_effort_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    acceptance_criteria: Mapped[str] = mapped_column(Text, nullable=False, default="")

    progress_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blocker_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    completion_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_json: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)

    #: Source snapshot: the label/context are copied at conversion time so the
    #: task stays readable even if the source record is later deleted.
    source_type: Mapped[str] = mapped_column(String(30), nullable=False, default="manual", index=True)
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    source_label: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    source_context: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    #: Stable fingerprint for source conversion; NULL for manual tasks.
    source_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)

    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_by_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExecutionTaskDependency(Base, TimestampMixin):
    __tablename__ = "execution_task_dependencies"
    __table_args__ = (UniqueConstraint("task_id", "depends_on_task_id", name="uq_execution_dependency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("execution_tasks.id"), nullable=False, index=True
    )
    depends_on_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("execution_tasks.id"), nullable=False, index=True
    )


class ExecutionTaskActivity(Base):
    """Immutable task history: status, assignment, progress, blockers, evidence."""

    __tablename__ = "execution_task_activities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("execution_tasks.id"), nullable=False, index=True
    )
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
