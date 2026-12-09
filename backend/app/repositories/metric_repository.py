"""Metric and observation repository - Stage 6 company-scoped measurement.

Observations are append-only. A correction creates a new revision and marks the
previous row superseded; nothing is overwritten. A unique observation key makes
concurrent duplicate writes fail safely instead of silently double-recording.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, DomainValidationError, DuplicateError, NotFoundError
from app.models import (
    Company,
    Experiment,
    GrowthObjective,
    Metric,
    MetricObservation,
    User,
    WorkflowFinding,
    WorkflowImprovement,
    utc_now,
)
from app.schemas.metrics import (
    MetricCreate,
    MetricUpdate,
    ObservationCorrection,
    ObservationCreate,
)

METRIC_CATEGORIES = (
    "acquisition",
    "conversion",
    "activation",
    "retention",
    "revenue",
    "expansion",
    "sales_pipeline",
    "customer_success",
    "operational_efficiency",
    "experiment",
    "custom",
)
METRIC_DIRECTIONS = ("increase", "decrease")
METRIC_FREQUENCIES = ("daily", "weekly", "monthly", "quarterly", "ad_hoc")
OBSERVATION_VALUE_TYPES = ("actual", "estimate")
METRIC_STATUSES = ("active", "archived")


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def get_metric(db: Session, metric_id: str, company_id: str) -> Metric | None:
    return db.execute(
        select(Metric).where(Metric.id == metric_id, Metric.company_id == company_id)
    ).scalar_one_or_none()


def require_metric(db: Session, metric_id: str, company_id: str) -> Metric:
    metric = get_metric(db, metric_id, company_id)
    if metric is None:
        raise NotFoundError(f"Metric {metric_id} not found.")
    return metric


def list_metrics(db: Session, company_id: str, status: str | None = None, category: str | None = None) -> Sequence[Metric]:
    query = select(Metric).where(Metric.company_id == company_id)
    if status:
        query = query.where(Metric.status == status)
    if category:
        query = query.where(Metric.category == category)
    return db.execute(query.order_by(Metric.created_at.desc(), Metric.id.desc())).scalars().all()


def _member(db: Session, workspace_id: str, user_id: str) -> User:
    user = db.execute(
        select(User).where(
            User.id == user_id, User.workspace_id == workspace_id, User.is_active.is_(True)
        )
    ).scalar_one_or_none()
    if user is None:
        raise DomainValidationError("The metric owner is not an active member of this workspace.")
    return user


def _validate_links(
    db: Session,
    company_id: str,
    workspace_id: str,
    growth_objective_id: str | None,
    experiment_id: str | None,
    workflow_improvement_id: str | None,
    owner_user_id: str | None,
) -> None:
    if growth_objective_id and db.execute(
        select(GrowthObjective.id).where(
            GrowthObjective.id == growth_objective_id, GrowthObjective.company_id == company_id
        )
    ).scalar_one_or_none() is None:
        raise DomainValidationError("The linked growth objective does not exist for this company.")
    if experiment_id and db.execute(
        select(Experiment.id).where(Experiment.id == experiment_id, Experiment.company_id == company_id)
    ).scalar_one_or_none() is None:
        raise DomainValidationError("The linked experiment does not exist for this company.")
    if workflow_improvement_id:
        improvement = db.execute(
            select(WorkflowImprovement)
            .join(WorkflowFinding, WorkflowImprovement.finding_id == WorkflowFinding.id)
            .where(
                WorkflowImprovement.id == workflow_improvement_id,
                WorkflowImprovement.company_id == company_id,
                WorkflowFinding.company_id == company_id,
            )
        ).scalar_one_or_none()
        if improvement is None:
            raise DomainValidationError("The linked workflow improvement does not exist for this company.")
    if owner_user_id:
        _member(db, workspace_id, owner_user_id)


def _company(db: Session, company_id: str) -> Company:
    company = db.get(Company, company_id)
    if company is None:
        raise NotFoundError(f"Company {company_id} not found.")
    return company


def _metric_key(metric_id: str, period_start: datetime, period_end: datetime, revision: int) -> str:
    return hashlib.sha256(
        f"{metric_id}|{period_start.isoformat()}|{period_end.isoformat()}|{revision}".encode("utf-8")
    ).hexdigest()


def _validate_period(period_start: datetime, period_end: datetime) -> tuple[datetime, datetime]:
    start, end = _as_utc(period_start), _as_utc(period_end)
    assert start is not None and end is not None
    if end < start:
        raise DomainValidationError("The observation period must end on or after it starts.")
    if end.date() > utc_now().date():
        raise DomainValidationError("An observation cannot be recorded for a future period.")
    return start, end


def _validate_value(value: float) -> float:
    if not math.isfinite(value) or abs(value) > 10**12:
        raise DomainValidationError("The observation value must be a finite number within ±1e12.")
    return float(value)


def create_metric(db: Session, company_id: str, data: MetricCreate) -> Metric:
    company = _company(db, company_id)
    _validate_links(
        db,
        company_id,
        company.workspace_id,
        data.growthObjectiveId,
        data.experimentId,
        data.workflowImprovementId,
        data.ownerUserId,
    )
    owner = _member(db, company.workspace_id, data.ownerUserId) if data.ownerUserId else None
    metric = Metric(
        company_id=company_id,
        growth_objective_id=data.growthObjectiveId,
        experiment_id=data.experimentId,
        workflow_improvement_id=data.workflowImprovementId,
        name=data.name.strip(),
        description=data.description,
        category=data.category,
        unit=data.unit,
        direction=data.direction,
        definition=data.definition,
        frequency=data.frequency,
        target_value=data.targetValue,
        baseline_value=data.baselineValue,
        owner_user_id=owner.id if owner else None,
        owner_name=owner.display_name if owner else "",
        status=data.status,
    )
    db.add(metric)
    db.commit()
    db.refresh(metric)
    return metric


def update_metric(db: Session, metric_id: str, company_id: str, data: MetricUpdate) -> Metric:
    metric = require_metric(db, metric_id, company_id)
    if data.expectedVersion is not None and data.expectedVersion != metric.version:
        raise ConflictError("This metric changed since you loaded it. Reload and try again.")
    company = _company(db, company_id)
    if any(
        value is not None
        for value in (data.growthObjectiveId, data.experimentId, data.workflowImprovementId, data.ownerUserId)
    ):
        _validate_links(
            db,
            company_id,
            company.workspace_id,
            data.growthObjectiveId,
            data.experimentId,
            data.workflowImprovementId,
            data.ownerUserId,
        )
    if data.ownerUserId is not None:
        if data.ownerUserId == "":
            metric.owner_user_id = None
            metric.owner_name = ""
        else:
            owner = _member(db, company.workspace_id, data.ownerUserId)
            metric.owner_user_id = owner.id
            metric.owner_name = owner.display_name
    for field, value in (
        ("name", data.name),
        ("description", data.description),
        ("category", data.category),
        ("unit", data.unit),
        ("direction", data.direction),
        ("definition", data.definition),
        ("frequency", data.frequency),
        ("target_value", data.targetValue),
        ("baseline_value", data.baselineValue),
        ("growth_objective_id", data.growthObjectiveId),
        ("experiment_id", data.experimentId),
        ("workflow_improvement_id", data.workflowImprovementId),
        ("status", data.status),
    ):
        if value is not None:
            setattr(metric, field, value)
    # Explicit null clears a target/baseline/link; omitted fields stay unchanged.
    explicit = data.model_fields_set
    for api_field, attribute in (
        ("targetValue", "target_value"),
        ("baselineValue", "baseline_value"),
        ("growthObjectiveId", "growth_objective_id"),
        ("experimentId", "experiment_id"),
        ("workflowImprovementId", "workflow_improvement_id"),
    ):
        if api_field in explicit and getattr(data, api_field) is None:
            setattr(metric, attribute, None)
    metric.version += 1
    db.commit()
    db.refresh(metric)
    return metric


def archive_metric(db: Session, metric_id: str, company_id: str, expected_version: int | None = None) -> Metric:
    metric = require_metric(db, metric_id, company_id)
    if expected_version is not None and expected_version != metric.version:
        raise ConflictError("This metric changed since you loaded it. Reload and try again.")
    metric.status = "archived"
    metric.version += 1
    db.commit()
    db.refresh(metric)
    return metric


def current_observations(db: Session, company_id: str, metric_ids: list[str] | None = None) -> dict[str, MetricObservation]:
    query = select(MetricObservation).where(
        MetricObservation.company_id == company_id,
        MetricObservation.superseded_by_id.is_(None),
    )
    if metric_ids is not None:
        query = query.where(MetricObservation.metric_id.in_(metric_ids))
    rows = db.execute(query.order_by(MetricObservation.period_end.desc(), MetricObservation.recorded_at.desc())).scalars().all()
    current: dict[str, MetricObservation] = {}
    for row in rows:
        current.setdefault(row.metric_id, row)
    return current


def observation_counts(db: Session, company_id: str) -> dict[str, int]:
    rows = db.execute(
        select(MetricObservation.metric_id, func.count(MetricObservation.id))
        .where(MetricObservation.company_id == company_id)
        .group_by(MetricObservation.metric_id)
    ).all()
    return {metric_id: int(count) for metric_id, count in rows}


def list_observations(
    db: Session,
    metric_id: str,
    company_id: str,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    include_history: bool = False,
) -> Sequence[MetricObservation]:
    require_metric(db, metric_id, company_id)
    query = select(MetricObservation).where(
        MetricObservation.metric_id == metric_id, MetricObservation.company_id == company_id
    )
    if not include_history:
        query = query.where(MetricObservation.superseded_by_id.is_(None))
    if from_date is not None:
        query = query.where(MetricObservation.period_end >= _as_utc(from_date))
    if to_date is not None:
        query = query.where(MetricObservation.period_start <= _as_utc(to_date))
    return db.execute(
        query.order_by(MetricObservation.period_start, MetricObservation.revision, MetricObservation.id)
    ).scalars().all()


def create_observation(
    db: Session, metric_id: str, company_id: str, data: ObservationCreate, actor: User
) -> MetricObservation:
    metric = require_metric(db, metric_id, company_id)
    if metric.status != "active":
        raise DomainValidationError("Observations cannot be recorded for an archived metric.")
    start, end = _validate_period(data.periodStart, data.periodEnd)
    value = _validate_value(data.value)
    duplicate = db.execute(
        select(MetricObservation.id).where(
            MetricObservation.metric_id == metric_id,
            MetricObservation.period_start == start,
            MetricObservation.period_end == end,
            MetricObservation.superseded_by_id.is_(None),
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        raise DuplicateError("An observation for this metric and period already exists; correct it instead.")
    observation = MetricObservation(
        metric_id=metric_id,
        company_id=company_id,
        period_start=start,
        period_end=end,
        value=value,
        value_type=data.valueType,
        source=data.source,
        evidence_ref=data.evidenceRef,
        notes=data.notes,
        revision=1,
        observation_key=_metric_key(metric_id, start, end, 1),
        recorded_by_user_id=actor.id,
        recorded_by_name=actor.display_name,
    )
    db.add(observation)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateError("An observation for this metric and period already exists; correct it instead.") from exc
    db.refresh(observation)
    return observation


def correct_observation(
    db: Session,
    metric_id: str,
    observation_id: str,
    company_id: str,
    data: ObservationCorrection,
    actor: User,
) -> MetricObservation:
    metric = require_metric(db, metric_id, company_id)
    if metric.status != "active":
        raise DomainValidationError("Observations cannot be corrected for an archived metric.")
    target = db.execute(
        select(MetricObservation)
        .where(
            MetricObservation.id == observation_id,
            MetricObservation.metric_id == metric_id,
            MetricObservation.company_id == company_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if target is None:
        raise NotFoundError(f"Observation {observation_id} not found.")
    if target.superseded_by_id is not None:
        raise ConflictError("This observation was already corrected. Reload the current revision.")
    value = _validate_value(data.value if data.value is not None else target.value)
    revision = target.revision + 1
    corrected = MetricObservation(
        metric_id=metric_id,
        company_id=company_id,
        period_start=target.period_start,
        period_end=target.period_end,
        value=value,
        value_type=data.valueType or target.value_type,
        source=data.source if data.source is not None else target.source,
        evidence_ref=data.evidenceRef if data.evidenceRef is not None else target.evidence_ref,
        notes=data.notes if data.notes is not None else target.notes,
        revision=revision,
        supersedes_id=target.id,
        observation_key=_metric_key(metric_id, target.period_start, target.period_end, revision),
        recorded_by_user_id=actor.id,
        recorded_by_name=actor.display_name,
    )
    db.add(corrected)
    db.flush()
    target.superseded_by_id = corrected.id
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Another correction was recorded concurrently. Reload and try again.") from exc
    db.refresh(corrected)
    return corrected
