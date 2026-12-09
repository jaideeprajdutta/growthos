"""Experiment request and response schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.experiments import Experiment
from app.schemas.common import ExperimentStatus
from app.schemas.experiment_learnings import LearningOut
from app.schemas.experiment_results import ExperimentResultOut
from app.schemas.experiment_tasks import TaskOut


class ExperimentCreate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    hypothesis: str = Field(min_length=1, max_length=1000)
    problem: str | None = Field(default=None, max_length=2000)
    action: str | None = Field(default=None, max_length=2000)
    targetAudience: str | None = Field(default=None, max_length=2000)
    successMetric: str | None = Field(default=None, max_length=2000)
    baseline: str | None = Field(default=None, max_length=2000)
    target: str | None = Field(default=None, max_length=2000)
    guardrailMetrics: list[str] = Field(default_factory=list, max_length=20)
    startDate: datetime | None = None
    endDate: datetime | None = None
    owner: str | None = Field(default=None, max_length=200)
    status: ExperimentStatus = "proposed"
    opportunityId: str | None = Field(default=None, max_length=36)
    strategyId: str | None = Field(default=None, max_length=36)
    diagnosticFindingId: str | None = Field(default=None, max_length=36)


class ExperimentUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    hypothesis: str | None = Field(default=None, min_length=1, max_length=1000)
    problem: str | None = Field(default=None, max_length=2000)
    action: str | None = Field(default=None, max_length=2000)
    targetAudience: str | None = Field(default=None, max_length=2000)
    successMetric: str | None = Field(default=None, max_length=2000)
    baseline: str | None = Field(default=None, max_length=2000)
    target: str | None = Field(default=None, max_length=2000)
    guardrailMetrics: list[str] | None = Field(default=None, max_length=20)
    startDate: datetime | None = None
    endDate: datetime | None = None
    owner: str | None = Field(default=None, max_length=200)
    status: ExperimentStatus | None = None
    opportunityId: str | None = Field(default=None, max_length=36)
    strategyId: str | None = Field(default=None, max_length=36)
    diagnosticFindingId: str | None = Field(default=None, max_length=36)
    actualOutcome: str | None = Field(default=None, max_length=2000)


class ExperimentStatusUpdate(BaseModel):
    status: ExperimentStatus
    note: str | None = Field(default=None, max_length=2000)


class ExperimentDesignOut(BaseModel):
    """Stage 3 experiment design detail, stored in ``design_json``."""

    primaryMetric: str = ""
    secondaryMetrics: list[str] = []
    measurementMethodology: str = ""
    durationDays: int | None = None
    effortLevel: int | None = None
    costLevel: int | None = None
    timeToLearnDays: int | None = None
    dependencies: list[str] = []
    risks: list[str] = []
    assumptions: list[str] = []
    successCriteria: str = ""
    failureCriteria: str = ""
    inconclusiveCriteria: str = ""
    evidenceIds: list[str] = []
    reasoning: str = ""
    baselineMetric: str = ""
    baselineValue: str = ""
    baselineEvidenceId: str = ""
    baselineContext: str = ""
    baselineGuidance: str = ""
    baselineRejected: str = ""
    priorityBreakdown: dict | None = None


class ExperimentOut(BaseModel):
    id: str
    companyId: str
    opportunityId: str | None
    strategyId: str | None = None
    diagnosticFindingId: str | None
    name: str
    description: str
    hypothesis: str
    problem: str
    action: str
    targetAudience: str
    successMetric: str
    baseline: str
    target: str
    guardrailMetrics: list[str]
    startDate: datetime | None
    endDate: datetime | None
    owner: str
    status: ExperimentStatus
    decisionHistory: list[dict]
    approvedAt: datetime | None
    approvedBy: str | None
    completedAt: datetime | None
    outcome: str | None
    actualOutcome: str | None
    source: str = "manual"
    priorityScore: int | None = None
    executionTaskCount: int = 0
    openExecutionTaskCount: int = 0
    design: ExperimentDesignOut | None = None
    createdAt: datetime
    updatedAt: datetime


class ExperimentDetailOut(BaseModel):
    """Everything needed to run one experiment, without extra page requests."""

    experiment: ExperimentOut
    tasks: list[TaskOut]
    results: list[ExperimentResultOut]
    learning: LearningOut | None


def _design_out(design: dict | None) -> ExperimentDesignOut | None:
    if not design:
        return None
    return ExperimentDesignOut(
        primaryMetric=design.get("primaryMetric", ""),
        secondaryMetrics=design.get("secondaryMetrics") or [],
        measurementMethodology=design.get("measurementMethodology", ""),
        durationDays=design.get("durationDays"),
        effortLevel=design.get("effortLevel"),
        costLevel=design.get("costLevel"),
        timeToLearnDays=design.get("timeToLearnDays"),
        dependencies=design.get("dependencies") or [],
        risks=design.get("risks") or [],
        assumptions=design.get("assumptions") or [],
        successCriteria=design.get("successCriteria", ""),
        failureCriteria=design.get("failureCriteria", ""),
        inconclusiveCriteria=design.get("inconclusiveCriteria", ""),
        evidenceIds=design.get("evidenceIds") or [],
        reasoning=design.get("reasoning", ""),
        baselineMetric=design.get("baselineMetric", ""),
        baselineValue=design.get("baselineValue", ""),
        baselineEvidenceId=design.get("baselineEvidenceId", ""),
        baselineContext=design.get("baselineContext", ""),
        baselineGuidance=design.get("baselineGuidance", ""),
        baselineRejected=design.get("baselineRejected", ""),
        priorityBreakdown=design.get("priorityBreakdown"),
    )


def experiment_out(experiment: Experiment, execution_counts: dict | None = None) -> ExperimentOut:
    execution_counts = execution_counts or {}
    return ExperimentOut(
        id=experiment.id,
        companyId=experiment.company_id,
        opportunityId=experiment.opportunity_id,
        strategyId=experiment.strategy_id,
        diagnosticFindingId=experiment.diagnostic_finding_id,
        name=experiment.name or experiment.hypothesis[:200],
        description=experiment.description or "",
        hypothesis=experiment.hypothesis,
        problem=experiment.problem or "",
        action=experiment.action or "",
        targetAudience=experiment.target_audience or "",
        successMetric=experiment.success_metric or "",
        baseline=experiment.baseline or "",
        target=experiment.target or "",
        guardrailMetrics=experiment.guardrail_metrics or [],
        startDate=experiment.start_date,
        endDate=experiment.end_date,
        owner=experiment.owner or "",
        status=experiment.status,
        decisionHistory=experiment.decision_history or [],
        approvedAt=experiment.approved_at,
        approvedBy=experiment.approved_by,
        completedAt=experiment.completed_at,
        outcome=experiment.outcome,
        actualOutcome=experiment.actual_outcome,
        source=experiment.source or "manual",
        priorityScore=experiment.priority_score,
        executionTaskCount=execution_counts.get("total", 0),
        openExecutionTaskCount=execution_counts.get("open", 0),
        design=_design_out(experiment.design_json),
        createdAt=experiment.created_at,
        updatedAt=experiment.updated_at,
    )
