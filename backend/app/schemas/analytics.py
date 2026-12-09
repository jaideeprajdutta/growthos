"""Analytics API schemas - deterministic, evidence-backed views."""

from datetime import datetime

from pydantic import BaseModel, Field


class MetricOverviewOut(BaseModel):
    id: str
    name: str
    category: str
    unit: str
    direction: str
    status: str
    currentValue: float | None
    currentPeriodEnd: datetime | None
    targetValue: float | None
    baselineValue: float | None
    observationCount: int
    targetStatus: str
    changeInRange: float | None
    changePctInRange: float | None
    growthObjectiveId: str | None
    experimentId: str | None
    workflowImprovementId: str | None


class TrendPointOut(BaseModel):
    observationId: str
    periodStart: datetime
    periodEnd: datetime
    value: float
    valueType: str
    source: str
    recordedAt: datetime
    revision: int


class MetricTrendOut(BaseModel):
    metricId: str
    name: str
    unit: str
    direction: str
    baselineValue: float | None
    targetValue: float | None
    truncated: bool
    points: list[TrendPointOut]


class ExperimentAnalyticsOut(BaseModel):
    experimentId: str
    experimentName: str
    experimentStatus: str
    strategyId: str | None
    strategyTitle: str | None
    hypothesis: str
    primaryMetric: str
    secondaryMetrics: list[str]
    guardrailMetrics: list[str]
    classification: str
    baselineValue: float | None
    targetValue: float | None
    observedValue: float | None
    periodStart: datetime | None
    periodEnd: datetime | None
    evidenceIds: list[str]
    confidence: float
    limitations: str
    latestDataSource: str | None
    targetAttainmentPct: float | None
    learningOutcome: str | None
    criteria: dict
    outcomeKey: str
    sourceResultId: str | None
    recordedAt: datetime | None
    executionTaskCount: int
    executionCompletedCount: int
    experimentTasksTotal: int
    experimentTasksCompleted: int
    persistedOutcomeId: str | None


class StrategyPerformanceOut(BaseModel):
    strategyId: str
    title: str
    status: str
    priorityScore: int | None
    experimentCount: int
    experimentsWithOutcome: int
    successCount: int
    failureCount: int
    inconclusiveCount: int
    executionTaskCount: int
    executionCompleted: int
    executionOpen: int
    executionBlocked: int
    executionOverdue: int
    hasOutcomeEvidence: bool


class ExecutionAnalyticsOut(BaseModel):
    total: int
    open: int
    inProgress: int
    blocked: int
    ready: int
    backlog: int
    completed: int
    cancelled: int
    overdue: int
    completionRate: float
    overdueRate: float
    averageDaysToComplete: float | None
    estimatedHours: float
    actualHours: float
    effortVarianceHours: float | None
    effortPairedCount: int
    tasksWithSource: int
    byStatus: dict[str, int]


class WorkflowMetricComparisonOut(BaseModel):
    metricId: str
    name: str
    unit: str
    direction: str
    baselineValue: float | None
    baselinePeriodEnd: datetime | None
    latestValue: float | None
    latestPeriodEnd: datetime | None
    change: float | None
    changePct: float | None
    classification: str
    beforeCount: int
    afterCount: int
    evidenceCount: int
    limitations: str


class WorkflowImprovementAnalyticsOut(BaseModel):
    improvementId: str
    findingId: str
    findingProblem: str
    findingStatus: str
    improvementType: str
    description: str
    expectedBenefit: str
    benefitBasis: str
    automationOpportunity: bool
    changeDate: datetime
    metrics: list[WorkflowMetricComparisonOut]
    overallClassification: str
    attributionConfidence: str
    limitations: str


class MissingDataOut(BaseModel):
    kind: str
    id: str
    title: str
    detail: str
    href: str | None = None


class InsightValueOut(BaseModel):
    label: str
    value: str


class InsightOut(BaseModel):
    id: str
    kind: str
    title: str
    whatChanged: str
    periodStart: datetime | None
    periodEnd: datetime | None
    metricId: str | None
    metricName: str | None
    values: list[InsightValueOut]
    observationIds: list[str]
    confidence: float
    limitations: str
    suggestedNextAction: str
    evidenceType: str


class AnalyticsDashboardOut(BaseModel):
    companyId: str
    fromDate: datetime
    toDate: datetime
    generatedAt: datetime
    metricOverview: list[MetricOverviewOut]
    metricTrends: list[MetricTrendOut]
    experiments: list[ExperimentAnalyticsOut]
    strategies: list[StrategyPerformanceOut]
    execution: ExecutionAnalyticsOut
    workflowImprovements: list[WorkflowImprovementAnalyticsOut]
    missingData: list[MissingDataOut]
    insights: list[InsightOut]


class ExperimentOutcomeOut(BaseModel):
    id: str
    companyId: str
    experimentId: str
    classification: str
    primaryMetric: str
    baselineValue: float | None
    targetValue: float | None
    observedValue: float | None
    periodStart: datetime | None
    periodEnd: datetime | None
    evidenceIds: list[str]
    confidence: float
    limitations: str
    criteria: dict | None
    sourceResultId: str | None
    computedAt: datetime


class ExperimentOutcomeSnapshotOut(BaseModel):
    outcome: ExperimentOutcomeOut
    created: bool


def experiment_outcome_out(outcome) -> ExperimentOutcomeOut:
    return ExperimentOutcomeOut(
        id=outcome.id,
        companyId=outcome.company_id,
        experimentId=outcome.experiment_id,
        classification=outcome.classification,
        primaryMetric=outcome.primary_metric,
        baselineValue=outcome.baseline_value,
        targetValue=outcome.target_value,
        observedValue=outcome.observed_value,
        periodStart=outcome.period_start,
        periodEnd=outcome.period_end,
        evidenceIds=outcome.evidence_ids or [],
        confidence=outcome.confidence,
        limitations=outcome.limitations,
        criteria=outcome.criteria_json,
        sourceResultId=outcome.source_result_id,
        computedAt=outcome.computed_at,
    )
