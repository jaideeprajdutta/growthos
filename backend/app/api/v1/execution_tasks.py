"""Execution task routes - Stage 5 human-controlled delivery tracking."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user, get_workspace
from app.db.session import get_db
from app.models.workspaces import User, Workspace
from app.repositories import (
    activity_log_repository,
    company_repository,
    execution_task_repository as repo,
)
from app.schemas.execution_tasks import (
    CompletionCreate,
    ConversionOut,
    DependencyCreate,
    ExecutionCounts,
    ExecutionTaskCreate,
    ExecutionTaskDetailOut,
    ExecutionTaskOut,
    ExecutionTaskUpdate,
    ProgressCreate,
    SourceTaskCreate,
    StatusChange,
    WorkspaceMemberOut,
    activity_out,
    task_out,
)

router = APIRouter(tags=["execution-tasks"])


def _out(db: Session, task) -> ExecutionTaskOut:
    return task_out(
        task,
        repo.dependency_state(db, task),
        source_available=repo.source_exists(db, task),
    )


def _detail(db: Session, task) -> ExecutionTaskDetailOut:
    return ExecutionTaskDetailOut(
        task=_out(db, task),
        activity=[activity_out(entry) for entry in repo.list_activity(db, task.id, task.company_id)],
    )


def _log(db: Session, company_id: str, actor: User, action: str, title: str, description: str = "") -> None:
    activity_log_repository.log_activity(db, company_id, action, title, description, actor_id=actor.id)
    db.commit()


@router.get("/workspace/members", response_model=list[WorkspaceMemberOut])
def list_workspace_members(
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[WorkspaceMemberOut]:
    """Real, active users of this workspace - the only valid assignees."""
    return [
        WorkspaceMemberOut(id=user.id, displayName=user.display_name, isActive=user.is_active)
        for user in repo.list_members(db, workspace.id)
    ]


@router.get("/companies/{company_id}/execution-tasks", response_model=list[ExecutionTaskOut])
def list_execution_tasks(
    company_id: str,
    status: str | None = Query(default=None),
    owner_user_id: str | None = Query(default=None),
    source_type: str | None = Query(default=None),
    source_id: str | None = Query(default=None),
    overdue: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[ExecutionTaskOut]:
    company_repository.require_company(db, company_id, workspace.id)
    tasks = repo.list_tasks(
        db,
        company_id,
        status=status,
        owner_user_id=owner_user_id,
        source_type=source_type,
        source_id=source_id,
        overdue=overdue,
        search=search,
    )
    task_ids = [task.id for task in tasks]
    states = repo.dependency_states(db, company_id, task_ids)
    availability = repo.source_availability(db, company_id, list(tasks))
    return [
        task_out(task, states[task.id], source_available=availability.get(task.id, False))
        for task in tasks
    ]


@router.get("/companies/{company_id}/execution-tasks/summary", response_model=ExecutionCounts)
def execution_summary(
    company_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> ExecutionCounts:
    company_repository.require_company(db, company_id, workspace.id)
    return ExecutionCounts(**repo.counts(db, company_id))


@router.post("/companies/{company_id}/execution-tasks", response_model=ExecutionTaskOut, status_code=201)
def create_execution_task(
    company_id: str,
    data: ExecutionTaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ExecutionTaskOut:
    company_repository.require_company(db, company_id, workspace.id)
    task = repo.create_task(db, company_id, data, current_user)
    _log(db, company_id, current_user, "execution_task_created", f"Execution task created: {task.title}")
    return _out(db, task)


@router.post("/companies/{company_id}/execution-tasks/from-source", response_model=ConversionOut)
def create_execution_task_from_source(
    company_id: str,
    data: SourceTaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ConversionOut:
    """Convert a strategy/experiment/finding/improvement into one task.

    Repeated conversion of the same source returns the existing task instead of
    creating a duplicate.
    """
    company_repository.require_company(db, company_id, workspace.id)
    task, created = repo.create_from_source(db, company_id, data, current_user)
    if created:
        _log(
            db,
            company_id,
            current_user,
            "execution_task_created",
            f"Execution task created from {data.sourceType}: {task.title}",
        )
    return ConversionOut(task=_out(db, task), created=created)


@router.get(
    "/companies/{company_id}/execution-tasks/{task_id}",
    response_model=ExecutionTaskDetailOut,
)
def get_execution_task(
    company_id: str,
    task_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> ExecutionTaskDetailOut:
    company_repository.require_company(db, company_id, workspace.id)
    task = repo.require_task(db, task_id, company_id)
    return _detail(db, task)


@router.put(
    "/companies/{company_id}/execution-tasks/{task_id}",
    response_model=ExecutionTaskOut,
)
def update_execution_task(
    company_id: str,
    task_id: str,
    data: ExecutionTaskUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ExecutionTaskOut:
    company_repository.require_company(db, company_id, workspace.id)
    task = repo.update_task(db, task_id, company_id, data, current_user)
    return _out(db, task)


@router.post(
    "/companies/{company_id}/execution-tasks/{task_id}/status",
    response_model=ExecutionTaskOut,
)
def change_execution_status(
    company_id: str,
    task_id: str,
    data: StatusChange,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ExecutionTaskOut:
    company_repository.require_company(db, company_id, workspace.id)
    task = repo.change_status(db, task_id, company_id, data, current_user)
    if data.status in ("completed", "cancelled"):
        _log(
            db,
            company_id,
            current_user,
            f"execution_task_{data.status}",
            f"Execution task {data.status}: {task.title}",
        )
    return _out(db, task)


@router.post(
    "/companies/{company_id}/execution-tasks/{task_id}/progress",
    response_model=ExecutionTaskOut,
)
def record_execution_progress(
    company_id: str,
    task_id: str,
    data: ProgressCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ExecutionTaskOut:
    company_repository.require_company(db, company_id, workspace.id)
    task = repo.record_progress(db, task_id, company_id, data, current_user)
    return _out(db, task)


@router.post(
    "/companies/{company_id}/execution-tasks/{task_id}/complete",
    response_model=ExecutionTaskOut,
)
def complete_execution_task(
    company_id: str,
    task_id: str,
    data: CompletionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ExecutionTaskOut:
    """Record delivery. This does not claim that a business outcome improved."""
    company_repository.require_company(db, company_id, workspace.id)
    task = repo.complete_task(db, task_id, company_id, data, current_user)
    _log(
        db,
        company_id,
        current_user,
        "execution_task_completed",
        f"Execution task completed: {task.title}",
        "Delivery recorded; business impact is not implied.",
    )
    return _out(db, task)


@router.post(
    "/companies/{company_id}/execution-tasks/{task_id}/dependencies",
    response_model=ExecutionTaskOut,
)
def add_execution_dependency(
    company_id: str,
    task_id: str,
    data: DependencyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ExecutionTaskOut:
    company_repository.require_company(db, company_id, workspace.id)
    task = repo.add_dependency(db, task_id, company_id, data, current_user)
    return _out(db, task)


@router.delete(
    "/companies/{company_id}/execution-tasks/{task_id}/dependencies/{depends_on_id}",
    response_model=ExecutionTaskOut,
)
def remove_execution_dependency(
    company_id: str,
    task_id: str,
    depends_on_id: str,
    expected_version: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ExecutionTaskOut:
    company_repository.require_company(db, company_id, workspace.id)
    task = repo.remove_dependency(
        db, task_id, company_id, depends_on_id, current_user, expected_version
    )
    return _out(db, task)


@router.delete("/companies/{company_id}/execution-tasks/{task_id}", status_code=204)
def delete_execution_task(
    company_id: str,
    task_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> None:
    company_repository.require_company(db, company_id, workspace.id)
    repo.delete_task(db, task_id, company_id)
