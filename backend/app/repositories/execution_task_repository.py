"""Execution task repository - Stage 5 delivery tracking.

Rules enforced here (not only in the UI):

- company/workspace scoping on every read and write;
- assignment only to active users of the same workspace;
- real dependencies with self/cycle rejection;
- no ready/in-progress/completed task while a required dependency is open;
- optimistic concurrency through a per-task version;
- every mutation appends an immutable activity entry.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, DomainValidationError, NotFoundError
from app.models import (
    Company,
    ExecutionTask,
    ExecutionTaskActivity,
    ExecutionTaskDependency,
    Experiment,
    GrowthStrategy,
    User,
    WorkflowFinding,
    WorkflowImprovement,
    utc_now,
)
from app.schemas.execution_tasks import (
    CompletionCreate,
    DependencyCreate,
    EvidenceItem,
    ExecutionTaskCreate,
    ExecutionTaskUpdate,
    ProgressCreate,
    SourceTaskCreate,
    StatusChange,
)

TASK_STATUSES = ("backlog", "ready", "in_progress", "blocked", "completed", "cancelled")
OPEN_STATUSES = ("backlog", "ready", "in_progress", "blocked")
TERMINAL_STATUSES = ("completed", "cancelled")
SOURCE_TYPES = ("manual", "strategy", "experiment", "workflow_finding", "workflow_improvement")
MAX_DEPENDENCIES = 20

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "backlog": {"ready", "blocked", "cancelled"},
    "ready": {"backlog", "in_progress", "blocked", "cancelled"},
    "in_progress": {"blocked", "completed", "cancelled"},
    "blocked": {"backlog", "ready", "in_progress", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


# -- lookups ------------------------------------------------------------------


def get_task(db: Session, task_id: str, company_id: str) -> ExecutionTask | None:
    return db.execute(
        select(ExecutionTask).where(
            ExecutionTask.id == task_id, ExecutionTask.company_id == company_id
        )
    ).scalar_one_or_none()


def require_task(db: Session, task_id: str, company_id: str) -> ExecutionTask:
    task = get_task(db, task_id, company_id)
    if task is None:
        raise NotFoundError(f"Execution task {task_id} not found.")
    return task


def _require_version(task: ExecutionTask, expected_version: int | None) -> None:
    if expected_version is not None and expected_version != task.version:
        raise ConflictError(
            "This task changed since you loaded it. Reload it and apply your update again."
        )


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _member(db: Session, workspace_id: str, user_id: str) -> User:
    user = db.execute(
        select(User).where(
            User.id == user_id, User.workspace_id == workspace_id, User.is_active.is_(True)
        )
    ).scalar_one_or_none()
    if user is None:
        raise DomainValidationError("The assignee is not an active member of this workspace.")
    return user


def list_members(db: Session, workspace_id: str) -> Sequence[User]:
    return db.execute(
        select(User)
        .where(User.workspace_id == workspace_id, User.is_active.is_(True))
        .order_by(User.display_name, User.id)
    ).scalars().all()


def _activity(
    db: Session,
    task: ExecutionTask,
    actor: User | None,
    kind: str,
    message: str,
    metadata: dict | None = None,
) -> ExecutionTaskActivity:
    entry = ExecutionTaskActivity(
        company_id=task.company_id,
        task_id=task.id,
        actor_user_id=actor.id if actor is not None else None,
        actor_name=actor.display_name if actor is not None else "System",
        kind=kind,
        message=message,
        metadata_json=metadata or {},
    )
    db.add(entry)
    return entry


def list_activity(db: Session, task_id: str, company_id: str) -> Sequence[ExecutionTaskActivity]:
    return db.execute(
        select(ExecutionTaskActivity)
        .where(
            ExecutionTaskActivity.task_id == task_id,
            ExecutionTaskActivity.company_id == company_id,
        )
        .order_by(ExecutionTaskActivity.created_at.desc(), ExecutionTaskActivity.id.desc())
    ).scalars().all()


# -- dependencies -------------------------------------------------------------


def dependency_ids(db: Session, task_id: str) -> list[str]:
    return list(
        db.execute(
            select(ExecutionTaskDependency.depends_on_task_id)
            .where(ExecutionTaskDependency.task_id == task_id)
            .order_by(ExecutionTaskDependency.created_at, ExecutionTaskDependency.id)
        ).scalars().all()
    )


def dependencies(db: Session, task_id: str) -> list[ExecutionTask]:
    return list(
        db.execute(
            select(ExecutionTask)
            .join(ExecutionTaskDependency, ExecutionTaskDependency.depends_on_task_id == ExecutionTask.id)
            .where(ExecutionTaskDependency.task_id == task_id)
            .order_by(ExecutionTask.created_at, ExecutionTask.id)
        ).scalars().all()
    )


def dependency_state(db: Session, task: ExecutionTask) -> dict:
    rows = dependencies(db, task.id)
    blocked_by = [
        {"id": row.id, "title": row.title, "status": row.status}
        for row in rows
        if row.status != "completed"
    ]
    return {
        "dependencyIds": [row.id for row in rows],
        "dependencies": [
            {"id": row.id, "title": row.title, "status": row.status} for row in rows
        ],
        "dependenciesSatisfied": len(blocked_by) == 0,
        "blockedBy": blocked_by,
    }


def dependency_states(db: Session, company_id: str, task_ids: list[str]) -> dict[str, dict]:
    """Batched dependency state for a task list (avoids per-task queries)."""
    if not task_ids:
        return {}
    rows = db.execute(
        select(
            ExecutionTaskDependency.task_id,
            ExecutionTask.id,
            ExecutionTask.title,
            ExecutionTask.status,
        )
        .join(ExecutionTask, ExecutionTaskDependency.depends_on_task_id == ExecutionTask.id)
        .where(
            ExecutionTaskDependency.company_id == company_id,
            ExecutionTaskDependency.task_id.in_(task_ids),
        )
        .order_by(ExecutionTask.created_at, ExecutionTask.id)
    ).all()
    grouped: dict[str, list[dict]] = {task_id: [] for task_id in task_ids}
    for task_id, dependency_id, title, status in rows:
        grouped[task_id].append({"id": dependency_id, "title": title, "status": status})
    states: dict[str, dict] = {}
    for task_id, dependencies in grouped.items():
        blocked = [item for item in dependencies if item["status"] != "completed"]
        states[task_id] = {
            "dependencyIds": [item["id"] for item in dependencies],
            "dependencies": dependencies,
            "dependenciesSatisfied": not blocked,
            "blockedBy": blocked,
        }
    return states


def source_availability(db: Session, company_id: str, tasks: list[ExecutionTask]) -> dict[str, bool]:
    """Batched source-existence check for a task list."""
    by_type: dict[str, set[str]] = {}
    result: dict[str, bool] = {}
    for task in tasks:
        if task.source_type == "manual":
            result[task.id] = True
        elif not task.source_id:
            result[task.id] = False
        else:
            by_type.setdefault(task.source_type, set()).add(task.source_id)
    existing: dict[str, set[str]] = {}
    if by_type.get("strategy"):
        existing["strategy"] = set(
            db.execute(
                select(GrowthStrategy.id).where(
                    GrowthStrategy.company_id == company_id,
                    GrowthStrategy.id.in_(by_type["strategy"]),
                )
            ).scalars().all()
        )
    if by_type.get("experiment"):
        existing["experiment"] = set(
            db.execute(
                select(Experiment.id).where(
                    Experiment.company_id == company_id,
                    Experiment.id.in_(by_type["experiment"]),
                )
            ).scalars().all()
        )
    if by_type.get("workflow_finding"):
        existing["workflow_finding"] = set(
            db.execute(
                select(WorkflowFinding.id).where(
                    WorkflowFinding.company_id == company_id,
                    WorkflowFinding.id.in_(by_type["workflow_finding"]),
                )
            ).scalars().all()
        )
    if by_type.get("workflow_improvement"):
        existing["workflow_improvement"] = set(
            db.execute(
                select(WorkflowImprovement.id)
                .join(WorkflowFinding, WorkflowImprovement.finding_id == WorkflowFinding.id)
                .where(
                    WorkflowImprovement.company_id == company_id,
                    WorkflowFinding.company_id == company_id,
                    WorkflowImprovement.id.in_(by_type["workflow_improvement"]),
                )
            ).scalars().all()
        )
    for task in tasks:
        if task.id in result:
            continue
        result[task.id] = task.source_id in existing.get(task.source_type, set())
    return result


def _would_cycle(db: Session, task_id: str, depends_on_id: str) -> bool:
    """True when depending on ``depends_on_id`` closes a cycle back to task."""
    if task_id == depends_on_id:
        return True
    visited: set[str] = set()
    stack = [depends_on_id]
    while stack:
        current = stack.pop()
        if current == task_id:
            return True
        if current in visited:
            continue
        visited.add(current)
        stack.extend(
            db.execute(
                select(ExecutionTaskDependency.depends_on_task_id).where(
                    ExecutionTaskDependency.task_id == current
                )
            ).scalars().all()
        )
    return False


def _assert_dependencies_complete(db: Session, task: ExecutionTask) -> None:
    state = dependency_state(db, task)
    if not state["dependenciesSatisfied"]:
        names = ", ".join(f"{item['title']} ({item['status']})" for item in state["blockedBy"][:5])
        raise DomainValidationError(
            f"This task still depends on incomplete work: {names}. Complete or remove those dependencies first."
        )


# -- sources ------------------------------------------------------------------


def _source_record(db: Session, company_id: str, source_type: str, source_id: str):
    """Return (label, context, priority_score) for a real, company-scoped source."""
    score = 0
    if source_type == "strategy":
        record = db.execute(
            select(GrowthStrategy).where(
                GrowthStrategy.id == source_id, GrowthStrategy.company_id == company_id
            )
        ).scalar_one_or_none()
        if record is None:
            raise NotFoundError("The source strategy was not found for this company.")
        label = record.title
        context = {"status": record.status, "priorityScore": record.priority_score, "lever": record.growth_lever}
        score = record.priority_score
    elif source_type == "experiment":
        record = db.execute(
            select(Experiment).where(Experiment.id == source_id, Experiment.company_id == company_id)
        ).scalar_one_or_none()
        if record is None:
            raise NotFoundError("The source experiment was not found for this company.")
        label = record.name or record.hypothesis[:200]
        context = {"status": record.status, "priorityScore": record.priority_score}
        score = record.priority_score or 0
    elif source_type == "workflow_finding":
        record = db.execute(
            select(WorkflowFinding).where(
                WorkflowFinding.id == source_id, WorkflowFinding.company_id == company_id
            )
        ).scalar_one_or_none()
        if record is None:
            raise NotFoundError("The source workflow finding was not found for this company.")
        label = record.problem[:300]
        context = {"status": record.status, "priorityScore": record.priority_score, "category": record.category}
        score = record.priority_score
    elif source_type == "workflow_improvement":
        record = db.execute(
            select(WorkflowImprovement)
            .join(WorkflowFinding, WorkflowImprovement.finding_id == WorkflowFinding.id)
            .where(
                WorkflowImprovement.id == source_id,
                WorkflowImprovement.company_id == company_id,
                WorkflowFinding.company_id == company_id,
            )
        ).scalar_one_or_none()
        if record is None:
            raise NotFoundError("The source workflow improvement was not found for this company.")
        parent = db.get(WorkflowFinding, record.finding_id)
        label = record.description[:300]
        context = {
            "findingId": record.finding_id,
            "improvementType": record.improvement_type,
            "priorityScore": parent.priority_score if parent is not None else None,
            "automationOpportunity": record.automation_opportunity,
        }
        score = parent.priority_score if parent is not None else 0
    else:
        raise DomainValidationError("Unknown execution source type.")
    return label, context, int(score or 0)


def priority_band(score: int) -> int:
    """Map a 0-100 upstream priority to a 1-5 execution priority."""
    if score >= 80:
        return 5
    if score >= 60:
        return 4
    if score >= 40:
        return 3
    if score >= 20:
        return 2
    return 1


def _source_key(company_id: str, source_type: str, source_id: str) -> str:
    return hashlib.sha256(f"{company_id}|{source_type}|{source_id}".encode("utf-8")).hexdigest()


def source_exists(db: Session, task: ExecutionTask) -> bool:
    """Whether the linked source still exists (source label is always kept)."""
    if task.source_type == "manual":
        return True
    if not task.source_id:
        return False
    try:
        _source_record(db, task.company_id, task.source_type, task.source_id)
        return True
    except NotFoundError:
        return False
    except DomainValidationError:
        return False


# -- validation ---------------------------------------------------------------


def _validate_dates(start: datetime | None, due: datetime | None) -> None:
    start_utc, due_utc = _as_utc(start), _as_utc(due)
    if start_utc and due_utc and due_utc < start_utc:
        raise DomainValidationError("The due date must be after the start date.")


def _validate_effort(value: float | None) -> None:
    if value is None:
        return
    if value < 0 or value > 10000:
        raise DomainValidationError("Effort hours must be between 0 and 10,000.")


def _linked_task(db: Session, company_id: str, task_id: str) -> ExecutionTask:
    task = get_task(db, task_id, company_id)
    if task is None:
        raise DomainValidationError("A dependency must be an execution task in this company.")
    return task


# -- reads --------------------------------------------------------------------


def list_tasks(
    db: Session,
    company_id: str,
    *,
    status: str | None = None,
    owner_user_id: str | None = None,
    source_type: str | None = None,
    source_id: str | None = None,
    overdue: bool = False,
    search: str | None = None,
) -> Sequence[ExecutionTask]:
    query = select(ExecutionTask).where(ExecutionTask.company_id == company_id)
    if status:
        query = query.where(ExecutionTask.status == status)
    if owner_user_id:
        query = query.where(ExecutionTask.owner_user_id == owner_user_id)
    if source_type:
        query = query.where(ExecutionTask.source_type == source_type)
    if source_id:
        query = query.where(ExecutionTask.source_id == source_id)
    if overdue:
        query = query.where(
            ExecutionTask.due_date.is_not(None),
            ExecutionTask.due_date < utc_now(),
            ExecutionTask.status.not_in(TERMINAL_STATUSES),
        )
    if search:
        needle = f"%{search.strip()}%"
        query = query.where(
            or_(ExecutionTask.title.ilike(needle), ExecutionTask.description.ilike(needle))
        )
    return db.execute(
        query.order_by(
            ExecutionTask.priority.desc(),
            ExecutionTask.due_date.asc().nulls_last(),
            ExecutionTask.created_at.desc(),
            ExecutionTask.id.desc(),
        )
    ).scalars().all()


def source_counts(db: Session, company_id: str, source_type: str) -> dict[str, dict[str, int]]:
    """Per-source task totals for showing execution status on source records."""
    rows = db.execute(
        select(ExecutionTask.source_id, ExecutionTask.status, func.count(ExecutionTask.id))
        .where(
            ExecutionTask.company_id == company_id,
            ExecutionTask.source_type == source_type,
            ExecutionTask.source_id.is_not(None),
        )
        .group_by(ExecutionTask.source_id, ExecutionTask.status)
    ).all()
    counts_by_source: dict[str, dict[str, int]] = {}
    for source_id, status, count in rows:
        entry = counts_by_source.setdefault(str(source_id), {"total": 0, "open": 0})
        entry["total"] += int(count)
        if status in OPEN_STATUSES:
            entry["open"] += int(count)
        entry[status] = entry.get(status, 0) + int(count)
    return counts_by_source


def counts(db: Session, company_id: str) -> dict:
    rows = db.execute(
        select(ExecutionTask.status, func.count(ExecutionTask.id))
        .where(ExecutionTask.company_id == company_id)
        .group_by(ExecutionTask.status)
    ).all()
    by_status = {status: int(count) for status, count in rows}
    overdue = int(
        db.execute(
            select(func.count(ExecutionTask.id)).where(
                ExecutionTask.company_id == company_id,
                ExecutionTask.due_date.is_not(None),
                ExecutionTask.due_date < utc_now(),
                ExecutionTask.status.not_in(TERMINAL_STATUSES),
            )
        ).scalar_one()
        or 0
    )
    return {
        "total": sum(by_status.values()),
        "open": sum(by_status.get(status, 0) for status in OPEN_STATUSES),
        "overdue": overdue,
        "byStatus": by_status,
    }


# -- mutations ----------------------------------------------------------------


def create_task(db: Session, company_id: str, data: ExecutionTaskCreate, actor: User) -> ExecutionTask:
    company = db.get(Company, company_id)
    if company is None:
        raise NotFoundError(f"Company {company_id} not found.")
    if data.status in ("ready", "in_progress"):
        raise DomainValidationError("New tasks start in backlog or blocked; move them after dependencies are set.")
    _validate_dates(data.startDate, data.dueDate)
    _validate_effort(data.estimatedEffortHours)
    owner = _member(db, company.workspace_id, data.ownerUserId) if data.ownerUserId else None

    task = ExecutionTask(
        company_id=company_id,
        title=data.title.strip(),
        description=data.description or "",
        objective=data.objective or "",
        expected_deliverable=data.expectedDeliverable or "",
        owner_user_id=owner.id if owner else None,
        owner_name=owner.display_name if owner else "",
        status=data.status,
        priority=data.priority,
        priority_rationale=data.priorityRationale or "Priority set manually.",
        start_date=data.startDate,
        due_date=data.dueDate,
        estimated_effort_hours=data.estimatedEffortHours,
        acceptance_criteria=data.acceptanceCriteria or "",
        source_type="manual",
        source_label="Manual task",
        source_context={"origin": "manual"},
        created_by_user_id=actor.id,
        created_by_name=actor.display_name,
    )
    db.add(task)
    db.flush()
    _activity(db, task, actor, "created", f"Created task: {task.title}")
    for dependency_id in data.dependencyIds[:MAX_DEPENDENCIES]:
        _linked_task(db, company_id, dependency_id)
        if dependency_id == task.id:
            raise DomainValidationError("A task cannot depend on itself.")
        if _would_cycle(db, task.id, dependency_id):
            raise DomainValidationError("That dependency would create a cycle.")
        db.add(
            ExecutionTaskDependency(company_id=company_id, task_id=task.id, depends_on_task_id=dependency_id)
        )
    db.commit()
    db.refresh(task)
    return task


def create_from_source(
    db: Session, company_id: str, data: SourceTaskCreate, actor: User
) -> tuple[ExecutionTask, bool]:
    """Convert a source record into one task; repeated conversion is idempotent."""
    if data.sourceType == "manual":
        raise DomainValidationError("Use manual task creation for tasks without a source.")
    label, context, score = _source_record(db, company_id, data.sourceType, data.sourceId)
    key = _source_key(company_id, data.sourceType, data.sourceId)
    existing = db.execute(
        select(ExecutionTask).where(
            ExecutionTask.company_id == company_id, ExecutionTask.source_key == key
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False

    company = db.get(Company, company_id)
    assert company is not None
    owner = _member(db, company.workspace_id, data.ownerUserId) if data.ownerUserId else None
    _validate_dates(data.startDate, data.dueDate)
    priority = data.priority or priority_band(score)
    task = ExecutionTask(
        company_id=company_id,
        title=(data.title or label)[:200],
        description=data.description or f"Created from {data.sourceType.replace('_', ' ')}: {label}",
        objective=data.objective or f"Deliver the work required by: {label}",
        expected_deliverable=data.expectedDeliverable or "A verified deliverable recorded in the completion notes.",
        owner_user_id=owner.id if owner else None,
        owner_name=owner.display_name if owner else "",
        status="backlog",
        priority=priority,
        priority_rationale=(
            f"Inherited from the source priority score ({score}) as band {priority}."
            if score
            else "Default priority: the source has no recorded priority score."
        ),
        start_date=data.startDate,
        due_date=data.dueDate,
        estimated_effort_hours=data.estimatedEffortHours,
        acceptance_criteria=data.acceptanceCriteria or "",
        source_type=data.sourceType,
        source_id=data.sourceId,
        source_label=label[:300],
        source_context=context,
        source_key=key,
        created_by_user_id=actor.id,
        created_by_name=actor.display_name,
    )
    db.add(task)
    try:
        db.flush()
    except IntegrityError:
        # Concurrent conversion of the same source: return the winner.
        db.rollback()
        existing = db.execute(
            select(ExecutionTask).where(
                ExecutionTask.company_id == company_id, ExecutionTask.source_key == key
            )
        ).scalar_one()
        return existing, False
    _activity(db, task, actor, "created", f"Created from {data.sourceType}: {label}")
    db.commit()
    db.refresh(task)
    return task, True


def update_task(
    db: Session, task_id: str, company_id: str, data: ExecutionTaskUpdate, actor: User
) -> ExecutionTask:
    task = require_task(db, task_id, company_id)
    _require_version(task, data.expectedVersion)
    if task.status in TERMINAL_STATUSES:
        raise DomainValidationError("Completed or cancelled tasks are read-only; their history is preserved.")
    company = db.get(Company, company_id)
    assert company is not None
    _validate_dates(data.startDate or task.start_date, data.dueDate or task.due_date)
    _validate_effort(data.estimatedEffortHours)
    changed: list[str] = []

    if data.ownerUserId is not None:
        if data.ownerUserId == "":
            task.owner_user_id = None
            task.owner_name = ""
            changed.append("assignee")
        else:
            owner = _member(db, company.workspace_id, data.ownerUserId)
            if owner.id != task.owner_user_id:
                task.owner_user_id = owner.id
                task.owner_name = owner.display_name
                changed.append("assignee")
    for field, value in (
        ("title", data.title),
        ("description", data.description),
        ("objective", data.objective),
        ("expected_deliverable", data.expectedDeliverable),
        ("priority", data.priority),
        ("priority_rationale", data.priorityRationale),
        ("start_date", data.startDate),
        ("due_date", data.dueDate),
        ("estimated_effort_hours", data.estimatedEffortHours),
        ("acceptance_criteria", data.acceptanceCriteria),
    ):
        if value is not None:
            setattr(task, field, value)
            changed.append(field)
    if changed:
        _activity(db, task, actor, "updated", "Updated: " + ", ".join(sorted(set(changed))))
        task.version += 1
        db.commit()
        db.refresh(task)
    return task


def change_status(
    db: Session,
    task_id: str,
    company_id: str,
    data: StatusChange,
    actor: User,
) -> ExecutionTask:
    task = require_task(db, task_id, company_id)
    _require_version(task, data.expectedVersion)
    if task.status == data.status:
        return task
    if task.status in TERMINAL_STATUSES:
        raise DomainValidationError("Completed or cancelled tasks cannot change status.")
    allowed = ALLOWED_TRANSITIONS.get(task.status, set())
    if data.status not in allowed:
        raise DomainValidationError(
            f"Cannot move a task from {task.status} to {data.status}. "
            f"Allowed: {', '.join(sorted(allowed)) or 'none'}."
        )
    if data.status in ("ready", "in_progress", "completed"):
        _assert_dependencies_complete(db, task)
    if data.status == "completed" and not (data.note or "").strip():
        raise DomainValidationError(
            "Record a completion note (or use the completion form) before marking a task completed."
        )

    previous = task.status
    if data.status == "blocked":
        reason = (data.blockerReason or data.note or "").strip()
        if not reason:
            state = dependency_state(db, task)
            reason = (
                "Waiting on: " + ", ".join(item["title"] for item in state["blockedBy"][:5])
                if state["blockedBy"]
                else "Blocked by the owner; no reason recorded yet."
            )
        task.blocker_reason = reason
    if previous == "blocked" and data.status != "blocked":
        task.blocker_reason = ""
    task.status = data.status
    if data.status == "completed":
        task.completed_at = utc_now()
        task.progress_percent = 100
        if data.note:
            task.completion_notes = (task.completion_notes + "\n" if task.completion_notes else "") + data.note
    if data.status == "cancelled":
        task.cancelled_at = utc_now()

    _activity(
        db,
        task,
        actor,
        "status_changed",
        f"Status: {previous} → {data.status}" + (f" — {data.note}" if data.note else ""),
        {"from": previous, "to": data.status, "note": data.note or ""},
    )
    if data.status == "completed":
        db.flush()
        _notify_dependents(db, task, actor)
    task.version += 1
    db.commit()
    db.refresh(task)
    return task


def _notify_dependents(db: Session, completed: ExecutionTask, actor: User) -> None:
    dependent_ids = db.execute(
        select(ExecutionTaskDependency.task_id).where(
            ExecutionTaskDependency.depends_on_task_id == completed.id
        )
    ).scalars().all()
    for dependent_id in dependent_ids:
        dependent = db.get(ExecutionTask, dependent_id)
        if dependent is None or dependent.status in TERMINAL_STATUSES:
            continue
        remaining = dependency_state(db, dependent)["blockedBy"]
        message = (
            f"Dependency completed: {completed.title}."
            if remaining
            else f"Dependency completed: {completed.title}. All dependencies are now complete."
        )
        _activity(
            db,
            dependent,
            actor,
            "dependency_completed",
            message,
            {"dependencyId": completed.id, "remaining": len(remaining)},
        )


def record_progress(
    db: Session,
    task_id: str,
    company_id: str,
    data: ProgressCreate,
    actor: User,
) -> ExecutionTask:
    task = require_task(db, task_id, company_id)
    _require_version(task, data.expectedVersion)
    if task.status in TERMINAL_STATUSES:
        raise DomainValidationError("Completed or cancelled tasks are read-only.")
    message = data.message.strip()
    if not message:
        raise DomainValidationError("A progress update needs a message.")

    metadata: dict = {"kind": data.kind}
    if data.kind == "progress":
        if data.progressPercent is not None:
            task.progress_percent = max(0, min(100, data.progressPercent))
            metadata["progressPercent"] = task.progress_percent
        if data.actualEffortHours is not None:
            _validate_effort(data.actualEffortHours)
            task.actual_effort_hours = data.actualEffortHours
            metadata["actualEffortHours"] = data.actualEffortHours
    elif data.kind == "blocker":
        task.blocker_reason = message
        if task.status not in TERMINAL_STATUSES:
            previous = task.status
            task.status = "blocked"
            metadata["from"] = previous
    if data.evidence:
        task.evidence_json = [
            *(task.evidence_json or []),
            *[item.model_dump() for item in data.evidence],
        ]
        metadata["evidence"] = len(data.evidence)
    _activity(db, task, actor, data.kind, message, metadata)
    task.version += 1
    db.commit()
    db.refresh(task)
    return task


def complete_task(
    db: Session,
    task_id: str,
    company_id: str,
    data: CompletionCreate,
    actor: User,
) -> ExecutionTask:
    task = require_task(db, task_id, company_id)
    _require_version(task, data.expectedVersion)
    if task.status != "in_progress":
        raise DomainValidationError("Move the task to in progress before completing it.")
    _assert_dependencies_complete(db, task)
    notes = data.completionNotes.strip()
    if not notes:
        raise DomainValidationError("Completion notes are required: record what was delivered.")
    _validate_effort(data.actualEffortHours)
    task.status = "completed"
    task.completed_at = utc_now()
    task.progress_percent = 100
    task.completion_notes = notes
    if data.actualEffortHours is not None:
        task.actual_effort_hours = data.actualEffortHours
    if data.evidence:
        task.evidence_json = [*(task.evidence_json or []), *[item.model_dump() for item in data.evidence]]
    _activity(
        db,
        task,
        actor,
        "completed",
        "Completed: " + notes[:500],
        {
            "evidence": len(data.evidence or []),
            "actualEffortHours": data.actualEffortHours,
            "impactVerified": False,
        },
    )
    db.flush()
    _notify_dependents(db, task, actor)
    task.version += 1
    db.commit()
    db.refresh(task)
    return task


def add_dependency(
    db: Session, task_id: str, company_id: str, data: DependencyCreate, actor: User
) -> ExecutionTask:
    task = require_task(db, task_id, company_id)
    _require_version(task, data.expectedVersion)
    if task.status in TERMINAL_STATUSES:
        raise DomainValidationError("Completed or cancelled tasks cannot gain dependencies.")
    dependency = _linked_task(db, company_id, data.dependsOnTaskId)
    if dependency.id == task.id:
        raise DomainValidationError("A task cannot depend on itself.")
    existing = db.execute(
        select(ExecutionTaskDependency.id).where(
            ExecutionTaskDependency.task_id == task.id,
            ExecutionTaskDependency.depends_on_task_id == dependency.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return task
    if len(dependency_ids(db, task.id)) >= MAX_DEPENDENCIES:
        raise DomainValidationError(f"At most {MAX_DEPENDENCIES} dependencies are allowed per task.")
    if _would_cycle(db, task.id, dependency.id):
        raise DomainValidationError("That dependency would create a cycle.")
    if dependency.status != "completed" and task.status in ("ready", "in_progress"):
        raise DomainValidationError(
            "This task is already ready or in progress. Move it to backlog or blocked before adding an incomplete dependency."
        )
    db.add(
        ExecutionTaskDependency(
            company_id=company_id, task_id=task.id, depends_on_task_id=dependency.id
        )
    )
    _activity(
        db,
        task,
        actor,
        "dependency_added",
        f"Depends on: {dependency.title} ({dependency.status})",
        {"dependencyId": dependency.id},
    )
    task.version += 1
    db.commit()
    db.refresh(task)
    return task


def remove_dependency(
    db: Session, task_id: str, company_id: str, depends_on_id: str, actor: User, expected_version: int | None = None
) -> ExecutionTask:
    task = require_task(db, task_id, company_id)
    _require_version(task, expected_version)
    if task.status in TERMINAL_STATUSES:
        raise DomainValidationError("Completed or cancelled tasks cannot lose dependencies.")
    row = db.execute(
        select(ExecutionTaskDependency).where(
            ExecutionTaskDependency.task_id == task.id,
            ExecutionTaskDependency.depends_on_task_id == depends_on_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("That dependency is not linked to this task.")
    db.delete(row)
    _activity(db, task, actor, "dependency_removed", f"Removed dependency: {depends_on_id}", {"dependencyId": depends_on_id})
    task.version += 1
    db.commit()
    db.refresh(task)
    return task


def delete_task(db: Session, task_id: str, company_id: str) -> None:
    task = require_task(db, task_id, company_id)
    meaningful = db.execute(
        select(func.count(ExecutionTaskActivity.id)).where(
            ExecutionTaskActivity.task_id == task.id, ExecutionTaskActivity.kind != "created"
        )
    ).scalar_one()
    if (
        meaningful
        or task.progress_percent > 0
        or (task.evidence_json or [])
        or task.status not in ("backlog", "cancelled")
    ):
        raise DomainValidationError(
            "This task has recorded history. Cancel it instead so progress and activity are preserved."
        )
    db.execute(
        delete(ExecutionTaskDependency).where(
            or_(
                ExecutionTaskDependency.task_id == task.id,
                ExecutionTaskDependency.depends_on_task_id == task.id,
            )
        )
    )
    db.execute(delete(ExecutionTaskActivity).where(ExecutionTaskActivity.task_id == task.id))
    db.delete(task)
    db.commit()
