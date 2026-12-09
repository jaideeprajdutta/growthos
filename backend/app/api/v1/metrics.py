"""Metric routes: company KPI definitions, observations and auditable corrections."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user, get_workspace
from app.db.session import get_db
from app.models.workspaces import User, Workspace
from app.repositories import company_repository, metric_repository
from app.schemas.metrics import (
    MetricCreate,
    MetricDetailOut,
    MetricOut,
    MetricUpdate,
    ObservationCorrection,
    ObservationCreate,
    ObservationOut,
    metric_out,
    observation_out,
)

router = APIRouter(tags=["metrics"])


def _enriched(db: Session, company_id: str, metric) -> MetricOut:
    current = metric_repository.current_observations(db, company_id, [metric.id]).get(metric.id)
    count = metric_repository.observation_counts(db, company_id).get(metric.id, 0)
    return metric_out(metric, current, count)


@router.post("/companies/{company_id}/metrics", response_model=MetricOut, status_code=201)
def create_metric(
    company_id: str,
    data: MetricCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> MetricOut:
    company_repository.require_company(db, company_id, workspace.id)
    # The creator is a real workspace member; default ownership to them.
    if data.ownerUserId is None:
        data = data.model_copy(update={"ownerUserId": current_user.id})
    metric = metric_repository.create_metric(db, company_id, data)
    return _enriched(db, company_id, metric)


@router.get("/companies/{company_id}/metrics", response_model=list[MetricOut])
def list_metrics(
    company_id: str,
    status: str | None = Query(default=None),
    category: str | None = Query(default=None),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[MetricOut]:
    company_repository.require_company(db, company_id, workspace.id)
    metrics = metric_repository.list_metrics(db, company_id, status=status, category=category)
    current = metric_repository.current_observations(db, company_id)
    counts = metric_repository.observation_counts(db, company_id)
    return [metric_out(metric, current.get(metric.id), counts.get(metric.id, 0)) for metric in metrics]


@router.get("/companies/{company_id}/metrics/{metric_id}", response_model=MetricDetailOut)
def get_metric(
    company_id: str,
    metric_id: str,
    includeHistory: bool = Query(default=False),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> MetricDetailOut:
    company_repository.require_company(db, company_id, workspace.id)
    metric = metric_repository.require_metric(db, metric_id, company_id)
    observations = metric_repository.list_observations(
        db, metric_id, company_id, include_history=includeHistory
    )
    current = metric_repository.current_observations(db, company_id, [metric_id]).get(metric_id)
    return MetricDetailOut(
        metric=metric_out(metric, current, len(observations)),
        observations=[observation_out(item) for item in observations],
        currentObservation=observation_out(current) if current is not None else None,
    )


@router.put("/companies/{company_id}/metrics/{metric_id}", response_model=MetricOut)
def update_metric(
    company_id: str,
    metric_id: str,
    data: MetricUpdate,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> MetricOut:
    company_repository.require_company(db, company_id, workspace.id)
    metric = metric_repository.update_metric(db, metric_id, company_id, data)
    return _enriched(db, company_id, metric)


@router.post("/companies/{company_id}/metrics/{metric_id}/archive", response_model=MetricOut)
def archive_metric(
    company_id: str,
    metric_id: str,
    expectedVersion: int | None = Query(default=None),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> MetricOut:
    company_repository.require_company(db, company_id, workspace.id)
    metric = metric_repository.archive_metric(db, metric_id, company_id, expectedVersion)
    return _enriched(db, company_id, metric)


@router.get(
    "/companies/{company_id}/metrics/{metric_id}/observations",
    response_model=list[ObservationOut],
)
def list_observations(
    company_id: str,
    metric_id: str,
    from_date: datetime | None = Query(default=None, alias="from"),
    to_date: datetime | None = Query(default=None, alias="to"),
    includeHistory: bool = Query(default=False),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[ObservationOut]:
    company_repository.require_company(db, company_id, workspace.id)
    observations = metric_repository.list_observations(
        db,
        metric_id,
        company_id,
        from_date=from_date,
        to_date=to_date,
        include_history=includeHistory,
    )
    return [observation_out(item) for item in observations]


@router.post(
    "/companies/{company_id}/metrics/{metric_id}/observations",
    response_model=ObservationOut,
    status_code=201,
)
def create_observation(
    company_id: str,
    metric_id: str,
    data: ObservationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ObservationOut:
    company_repository.require_company(db, company_id, workspace.id)
    observation = metric_repository.create_observation(db, metric_id, company_id, data, current_user)
    return observation_out(observation)


@router.post(
    "/companies/{company_id}/metrics/{metric_id}/observations/{observation_id}/corrections",
    response_model=ObservationOut,
    status_code=201,
)
def correct_observation(
    company_id: str,
    metric_id: str,
    observation_id: str,
    data: ObservationCorrection,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ObservationOut:
    """Record a corrected revision; the original row stays in history."""
    company_repository.require_company(db, company_id, workspace.id)
    corrected = metric_repository.correct_observation(
        db, metric_id, observation_id, company_id, data, current_user
    )
    return observation_out(corrected)
