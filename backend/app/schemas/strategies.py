"""Strategy request/response schemas - mirrors frontend types."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.strategies import GrowthStrategy, StrategyVersion
from app.schemas.experiments import ExperimentOut

GrowthLever = Literal[
    "icp_segments",
    "positioning",
    "acquisition",
    "conversion",
    "activation",
    "retention",
    "monetization",
    "expansion",
    "sales_gtm",
    "growth_operations",
]

StrategyStatus = Literal["proposed", "active", "validated", "archived", "superseded"]


class StrategyCreate(BaseModel):
    """Manual strategy entry, for founders recording a strategy themselves."""

    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(default="", max_length=4000)
    targetSegment: str = Field(default="", max_length=3000)
    growthMechanism: str = Field(default="", max_length=4000)
    growthLever: GrowthLever = "growth_operations"
    supportingDiagnosis: str = Field(default="", max_length=4000)
    assumptions: list[str] = Field(default_factory=list, max_length=20)
    dependencies: list[str] = Field(default_factory=list, max_length=20)
    risks: list[str] = Field(default_factory=list, max_length=20)
    expectedImpact: str = Field(default="", max_length=4000)
    impact: int = Field(default=3, ge=1, le=5)
    confidence: float = Field(default=0.5, ge=0, le=1)
    urgency: int = Field(default=3, ge=1, le=5)
    effort: int = Field(default=3, ge=1, le=5)
    cost: int = Field(default=3, ge=1, le=5)
    timeToLearnDays: int = Field(default=30, ge=1, le=365)
    diagnosticFindingId: str | None = Field(default=None, max_length=36)
    evidenceIds: list[str] = Field(default_factory=list, max_length=50)


class StrategyUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    objective: str | None = Field(default=None, max_length=4000)
    targetSegment: str | None = Field(default=None, max_length=3000)
    growthMechanism: str | None = Field(default=None, max_length=4000)
    supportingDiagnosis: str | None = Field(default=None, max_length=4000)
    expectedImpact: str | None = Field(default=None, max_length=4000)
    assumptions: list[str] | None = Field(default=None, max_length=20)
    dependencies: list[str] | None = Field(default=None, max_length=20)
    risks: list[str] | None = Field(default=None, max_length=20)
    impact: int | None = Field(default=None, ge=1, le=5)
    confidence: float | None = Field(default=None, ge=0, le=1)
    urgency: int | None = Field(default=None, ge=1, le=5)
    effort: int | None = Field(default=None, ge=1, le=5)
    cost: int | None = Field(default=None, ge=1, le=5)
    timeToLearnDays: int | None = Field(default=None, ge=1, le=365)
    diagnosticFindingId: str | None = Field(default=None, max_length=36)
    status: StrategyStatus | None = None
    #: Optional note stored with the version snapshot when a strategy changes.
    note: str | None = Field(default=None, max_length=500)


class StrategyOut(BaseModel):
    id: str
    companyId: str
    diagnosticFindingId: str | None
    title: str
    objective: str
    targetSegment: str
    growthMechanism: str
    growthLever: str
    supportingDiagnosis: str
    assumptions: list[str]
    dependencies: list[str]
    risks: list[str]
    expectedImpact: str
    impact: int
    confidence: float
    urgency: int
    effort: int
    cost: int
    timeToLearnDays: int
    priorityScore: int
    priorityBreakdown: dict | None
    status: str
    source: str
    version: int
    evidenceIds: list[str]
    experimentCount: int = 0
    executionTaskCount: int = 0
    openExecutionTaskCount: int = 0
    createdAt: datetime
    updatedAt: datetime


class StrategyVersionOut(BaseModel):
    id: str
    strategyId: str
    version: int
    changeReason: str
    snapshot: dict | None
    createdAt: datetime


class StrategyDetailOut(BaseModel):
    strategy: StrategyOut
    experiments: list[ExperimentOut]
    versions: list[StrategyVersionOut]


class RejectedGenerationItem(BaseModel):
    kind: Literal["strategy", "experiment"]
    title: str
    reason: str


class StrategyGenerationOut(BaseModel):
    """Outcome of one generation/regeneration request.

    ``status`` is ``completed`` when every item was accepted, ``partial`` when
    some items were rejected but others persisted, and ``reused`` when nothing
    was generated because the same request was already persisted recently.
    """

    generationId: str
    status: Literal["completed", "partial", "reused"]
    created: int
    updated: int
    skipped: int
    experimentsCreated: int
    experimentsUpdated: int
    rejected: list[RejectedGenerationItem]
    strategies: list[StrategyOut]
    model: str | None = None


class StrategyExperimentCreate(BaseModel):
    """Optional overrides when creating an experiment from a strategy."""

    name: str | None = Field(default=None, max_length=200)
    hypothesis: str | None = Field(default=None, max_length=1000)
    targetAudience: str | None = Field(default=None, max_length=2000)
    action: str | None = Field(default=None, max_length=2000)
    successMetric: str | None = Field(default=None, max_length=2000)
    baseline: str | None = Field(default=None, max_length=2000)
    target: str | None = Field(default=None, max_length=2000)
    guardrailMetrics: list[str] = Field(default_factory=list, max_length=20)
    owner: str | None = Field(default=None, max_length=200)


def strategy_out(
    strategy: GrowthStrategy,
    experiment_count: int = 0,
    execution_counts: dict | None = None,
) -> StrategyOut:
    execution_counts = execution_counts or {}
    return StrategyOut(
        id=strategy.id,
        companyId=strategy.company_id,
        diagnosticFindingId=strategy.diagnostic_finding_id,
        title=strategy.title,
        objective=strategy.objective,
        targetSegment=strategy.target_segment,
        growthMechanism=strategy.growth_mechanism,
        growthLever=strategy.growth_lever,
        supportingDiagnosis=strategy.supporting_diagnosis,
        assumptions=strategy.assumptions or [],
        dependencies=strategy.dependencies or [],
        risks=strategy.risks or [],
        expectedImpact=strategy.expected_impact,
        impact=strategy.impact,
        confidence=strategy.confidence,
        urgency=strategy.urgency,
        effort=strategy.effort,
        cost=strategy.cost,
        timeToLearnDays=strategy.time_to_learn_days,
        priorityScore=strategy.priority_score,
        priorityBreakdown=strategy.priority_breakdown,
        status=strategy.status,
        source=strategy.source,
        version=strategy.version,
        evidenceIds=strategy.evidence_ids or [],
        experimentCount=experiment_count,
        executionTaskCount=execution_counts.get("total", 0),
        openExecutionTaskCount=execution_counts.get("open", 0),
        createdAt=strategy.created_at,
        updatedAt=strategy.updated_at,
    )


def strategy_version_out(version: StrategyVersion) -> StrategyVersionOut:
    return StrategyVersionOut(
        id=version.id,
        strategyId=version.strategy_id,
        version=version.version,
        changeReason=version.change_reason,
        snapshot=version.snapshot,
        createdAt=version.created_at,
    )


class StrategyRepairPayload(BaseModel):
    """Corrected strategy returned by the grounding-repair step."""

    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=1, max_length=4000)
    target_segment: str = Field(default="", max_length=3000)
    growth_mechanism: str = Field(min_length=1, max_length=4000)
    supporting_diagnosis: str = Field(default="", max_length=4000)
    expected_impact: str = Field(default="", max_length=4000)
    assumptions: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
