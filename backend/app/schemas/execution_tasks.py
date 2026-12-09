"""Execution task API schemas - mirror frontend types."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models import ExecutionTask, ExecutionTaskActivity
from app.schemas.common import ExecutionSourceType, ExecutionTaskStatus


class EvidenceItem(BaseModel):
    reference: str = Field(min_length=1, max_length=500)
    url: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=1000)


class ExecutionTaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=8000)
    objective: str = Field(default="", max_length=4000)
    expectedDeliverable: str = Field(default="", max_length=4000)
    ownerUserId: str | None = Field(default=None, max_length=36)
    status: Literal["backlog", "blocked"] = "backlog"
    priority: int = Field(default=3, ge=1, le=5)
    priorityRationale: str = Field(default="", max_length=2000)
    startDate: datetime | None = None
    dueDate: datetime | None = None
    estimatedEffortHours: float | None = Field(default=None, ge=0, le=10000)
    acceptanceCriteria: str = Field(default="", max_length=4000)
    dependencyIds: list[str] = Field(default_factory=list, max_length=20)


class SourceTaskCreate(BaseModel):
    sourceType: Literal["strategy", "experiment", "workflow_finding", "workflow_improvement"]
    sourceId: str = Field(min_length=1, max_length=36)
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=8000)
    objective: str | None = Field(default=None, max_length=4000)
    expectedDeliverable: str | None = Field(default=None, max_length=4000)
    ownerUserId: str | None = Field(default=None, max_length=36)
    startDate: datetime | None = None
    dueDate: datetime | None = None
    estimatedEffortHours: float | None = Field(default=None, ge=0, le=10000)
    acceptanceCriteria: str | None = Field(default=None, max_length=4000)
    priority: int | None = Field(default=None, ge=1, le=5)


class ExecutionTaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=8000)
    objective: str | None = Field(default=None, max_length=4000)
    expectedDeliverable: str | None = Field(default=None, max_length=4000)
    #: Empty string unassigns; null/omitted leaves the assignee unchanged.
    ownerUserId: str | None = Field(default=None, max_length=36)
    priority: int | None = Field(default=None, ge=1, le=5)
    priorityRationale: str | None = Field(default=None, max_length=2000)
    startDate: datetime | None = None
    dueDate: datetime | None = None
    estimatedEffortHours: float | None = Field(default=None, ge=0, le=10000)
    acceptanceCriteria: str | None = Field(default=None, max_length=4000)
    expectedVersion: int | None = None


class StatusChange(BaseModel):
    status: ExecutionTaskStatus
    note: str | None = Field(default=None, max_length=2000)
    blockerReason: str | None = Field(default=None, max_length=2000)
    expectedVersion: int | None = None


class ProgressCreate(BaseModel):
    kind: Literal["progress", "blocker", "note"] = "progress"
    message: str = Field(min_length=1, max_length=4000)
    progressPercent: int | None = Field(default=None, ge=0, le=100)
    actualEffortHours: float | None = Field(default=None, ge=0, le=10000)
    evidence: list[EvidenceItem] = Field(default_factory=list, max_length=20)
    expectedVersion: int | None = None


class CompletionCreate(BaseModel):
    completionNotes: str = Field(min_length=1, max_length=8000)
    actualEffortHours: float | None = Field(default=None, ge=0, le=10000)
    evidence: list[EvidenceItem] = Field(default_factory=list, max_length=20)
    expectedVersion: int | None = None


class DependencyCreate(BaseModel):
    dependsOnTaskId: str = Field(min_length=1, max_length=36)
    expectedVersion: int | None = None


class WorkspaceMemberOut(BaseModel):
    id: str
    displayName: str
    isActive: bool


class ActivityOut(BaseModel):
    id: str
    taskId: str
    actorName: str
    kind: str
    message: str
    metadata: dict | None
    createdAt: datetime


class DependencySummary(BaseModel):
    id: str
    title: str
    status: str


class SourceReferenceOut(BaseModel):
    type: ExecutionSourceType
    id: str | None
    label: str
    context: dict | None
    available: bool


class ExecutionTaskOut(BaseModel):
    id: str
    companyId: str
    title: str
    description: str
    objective: str
    expectedDeliverable: str
    ownerUserId: str | None
    ownerName: str
    status: ExecutionTaskStatus
    priority: int
    priorityRationale: str
    startDate: datetime | None
    dueDate: datetime | None
    estimatedEffortHours: float | None
    actualEffortHours: float | None
    acceptanceCriteria: str
    progressPercent: int
    blockerReason: str
    completionNotes: str
    evidence: list[EvidenceItem]
    source: SourceReferenceOut
    dependencyIds: list[str]
    dependencies: list[DependencySummary]
    dependenciesSatisfied: bool
    blockedBy: list[DependencySummary]
    isOverdue: bool
    version: int
    createdByName: str
    completedAt: datetime | None
    cancelledAt: datetime | None
    createdAt: datetime
    updatedAt: datetime


class ExecutionTaskDetailOut(BaseModel):
    task: ExecutionTaskOut
    activity: list[ActivityOut]


class ExecutionCounts(BaseModel):
    total: int = 0
    open: int = 0
    overdue: int = 0
    byStatus: dict[str, int] = Field(default_factory=dict)


class ConversionOut(BaseModel):
    task: ExecutionTaskOut
    created: bool


def activity_out(entry: ExecutionTaskActivity) -> ActivityOut:
    return ActivityOut(
        id=entry.id,
        taskId=entry.task_id,
        actorName=entry.actor_name,
        kind=entry.kind,
        message=entry.message,
        metadata=entry.metadata_json,
        createdAt=entry.created_at,
    )


def task_out(task: ExecutionTask, dependency_state: dict, *, source_available: bool = True) -> ExecutionTaskOut:
    from app.models.base import utc_now

    due = task.due_date
    if due is not None and due.tzinfo is None:
        due = due.replace(tzinfo=utc_now().tzinfo)
    return ExecutionTaskOut(
        id=task.id,
        companyId=task.company_id,
        title=task.title,
        description=task.description,
        objective=task.objective,
        expectedDeliverable=task.expected_deliverable,
        ownerUserId=task.owner_user_id,
        ownerName=task.owner_name,
        status=task.status,
        priority=task.priority,
        priorityRationale=task.priority_rationale,
        startDate=task.start_date,
        dueDate=task.due_date,
        estimatedEffortHours=task.estimated_effort_hours,
        actualEffortHours=task.actual_effort_hours,
        acceptanceCriteria=task.acceptance_criteria,
        progressPercent=task.progress_percent,
        blockerReason=task.blocker_reason,
        completionNotes=task.completion_notes,
        evidence=[EvidenceItem(**item) for item in (task.evidence_json or [])],
        source=SourceReferenceOut(
            type=task.source_type,
            id=task.source_id,
            label=task.source_label,
            context=task.source_context,
            available=source_available,
        ),
        dependencyIds=dependency_state["dependencyIds"],
        dependencies=[DependencySummary(**item) for item in dependency_state["dependencies"]],
        dependenciesSatisfied=dependency_state["dependenciesSatisfied"],
        blockedBy=[DependencySummary(**item) for item in dependency_state["blockedBy"]],
        isOverdue=bool(due is not None and due < utc_now() and task.status not in ("completed", "cancelled")),
        version=task.version,
        createdByName=task.created_by_name,
        completedAt=task.completed_at,
        cancelledAt=task.cancelled_at,
        createdAt=task.created_at,
        updatedAt=task.updated_at,
    )
