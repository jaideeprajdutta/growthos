"""Metric and observation API schemas - mirror frontend types."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models import Metric, MetricObservation

MetricCategory = Literal[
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
]
MetricDirection = Literal["increase", "decrease"]
MetricFrequency = Literal["daily", "weekly", "monthly", "quarterly", "ad_hoc"]
ObservationValueType = Literal["actual", "estimate"]
MetricStatus = Literal["active", "archived"]


class MetricCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    category: MetricCategory = "custom"
    unit: str = Field(default="", max_length=50)
    direction: MetricDirection = "increase"
    definition: str = Field(default="", max_length=4000)
    frequency: MetricFrequency = "ad_hoc"
    targetValue: float | None = None
    baselineValue: float | None = None
    ownerUserId: str | None = Field(default=None, max_length=36)
    growthObjectiveId: str | None = Field(default=None, max_length=36)
    experimentId: str | None = Field(default=None, max_length=36)
    workflowImprovementId: str | None = Field(default=None, max_length=36)
    status: MetricStatus = "active"


class MetricUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    category: MetricCategory | None = None
    unit: str | None = Field(default=None, max_length=50)
    direction: MetricDirection | None = None
    definition: str | None = Field(default=None, max_length=4000)
    frequency: MetricFrequency | None = None
    targetValue: float | None = None
    baselineValue: float | None = None
    ownerUserId: str | None = Field(default=None, max_length=36)
    growthObjectiveId: str | None = Field(default=None, max_length=36)
    experimentId: str | None = Field(default=None, max_length=36)
    workflowImprovementId: str | None = Field(default=None, max_length=36)
    status: MetricStatus | None = None
    expectedVersion: int | None = None


class ObservationCreate(BaseModel):
    periodStart: datetime
    periodEnd: datetime
    value: float
    valueType: ObservationValueType = "actual"
    source: str = Field(default="", max_length=200)
    evidenceRef: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=4000)


class ObservationCorrection(BaseModel):
    value: float | None = None
    valueType: ObservationValueType | None = None
    source: str | None = Field(default=None, max_length=200)
    evidenceRef: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=4000)


class ObservationOut(BaseModel):
    id: str
    metricId: str
    companyId: str
    periodStart: datetime
    periodEnd: datetime
    value: float
    valueType: str
    source: str
    evidenceRef: str
    notes: str
    revision: int
    supersedesId: str | None
    supersededById: str | None
    isCurrent: bool
    recordedByName: str
    recordedAt: datetime
    createdAt: datetime


class MetricOut(BaseModel):
    id: str
    companyId: str
    growthObjectiveId: str | None
    experimentId: str | None
    workflowImprovementId: str | None
    name: str
    description: str
    category: str
    unit: str
    direction: str
    definition: str
    frequency: str
    targetValue: float | None
    baselineValue: float | None
    ownerUserId: str | None
    ownerName: str
    status: str
    version: int
    currentValue: float | None = None
    currentPeriodEnd: datetime | None = None
    observationCount: int = 0
    createdAt: datetime
    updatedAt: datetime


class MetricDetailOut(BaseModel):
    metric: MetricOut
    observations: list[ObservationOut]
    currentObservation: ObservationOut | None


def observation_out(observation: MetricObservation) -> ObservationOut:
    return ObservationOut(
        id=observation.id,
        metricId=observation.metric_id,
        companyId=observation.company_id,
        periodStart=observation.period_start,
        periodEnd=observation.period_end,
        value=observation.value,
        valueType=observation.value_type,
        source=observation.source,
        evidenceRef=observation.evidence_ref,
        notes=observation.notes,
        revision=observation.revision,
        supersedesId=observation.supersedes_id,
        supersededById=observation.superseded_by_id,
        isCurrent=observation.superseded_by_id is None,
        recordedByName=observation.recorded_by_name,
        recordedAt=observation.recorded_at,
        createdAt=observation.created_at,
    )


def metric_out(
    metric: Metric,
    current: MetricObservation | None = None,
    observation_count: int = 0,
) -> MetricOut:
    return MetricOut(
        id=metric.id,
        companyId=metric.company_id,
        growthObjectiveId=metric.growth_objective_id,
        experimentId=metric.experiment_id,
        workflowImprovementId=metric.workflow_improvement_id,
        name=metric.name,
        description=metric.description,
        category=metric.category,
        unit=metric.unit,
        direction=metric.direction,
        definition=metric.definition,
        frequency=metric.frequency,
        targetValue=metric.target_value,
        baselineValue=metric.baseline_value,
        ownerUserId=metric.owner_user_id,
        ownerName=metric.owner_name,
        status=metric.status,
        version=metric.version,
        currentValue=current.value if current is not None else None,
        currentPeriodEnd=current.period_end if current is not None else None,
        observationCount=observation_count,
        createdAt=metric.created_at,
        updatedAt=metric.updated_at,
    )
