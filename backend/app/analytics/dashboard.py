"""Stage 6 analytics: company dashboard, experiment/strategy/execution views and insights.

Every number is computed from persisted records. Nothing is estimated to fill a
gap, and operational progress (tasks, execution) is always reported separately
from measured business impact (metric observations, experiment criteria).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import experiments as experiment_analytics
from app.core.exceptions import DomainValidationError, NotFoundError
from app.models import (
    Company,
    ExecutionTask,
    Experiment,
    ExperimentTask,
    GrowthObjective,
    GrowthStrategy,
    Metric,
    MetricObservation,
    WorkflowFinding,
    WorkflowImprovement,
    utc_now,
)
from app.repositories import execution_task_repository, metric_repository

DEFAULT_RANGE_DAYS = 90
MAX_TREND_POINTS = 200


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _range(from_date: datetime | None, to_date: datetime | None) -> tuple[datetime, datetime]:
    end = _as_utc(to_date) or utc_now()
    start = _as_utc(from_date) or (end - timedelta(days=DEFAULT_RANGE_DAYS))
    if start > end:
        raise DomainValidationError("The start date must be before the end date.")
    return start, end


def _company(db: Session, company_id: str) -> Company:
    company = db.get(Company, company_id)
    if company is None:
        raise NotFoundError(f"Company {company_id} not found.")
    return company


def _observations_in_range(
    db: Session, company_id: str, start: datetime, end: datetime, metric_ids: set[str] | None
) -> list[MetricObservation]:
    query = select(MetricObservation).where(
        MetricObservation.company_id == company_id,
        MetricObservation.superseded_by_id.is_(None),
        MetricObservation.period_end >= start,
        MetricObservation.period_start <= end,
    )
    if metric_ids:
        query = query.where(MetricObservation.metric_id.in_(metric_ids))
    return list(
        db.execute(
            query.order_by(MetricObservation.period_start, MetricObservation.revision, MetricObservation.id)
        ).scalars().all()
    )


def _target_status(metric: Metric, value: float | None) -> str:
    if value is None:
        return "no_value"
    if metric.target_value is None:
        return "no_target"
    met = value >= metric.target_value if metric.direction == "increase" else value <= metric.target_value
    return "met" if met else "missed"


def _metric_overview(
    metrics: list[Metric],
    current: dict[str, MetricObservation],
    counts: dict[str, int],
    points_by_metric: dict[str, list[MetricObservation]],
) -> list[dict]:
    overview = []
    for metric in metrics:
        latest = current.get(metric.id)
        points = points_by_metric.get(metric.id, [])
        change = round(points[-1].value - points[0].value, 6) if len(points) >= 2 else None
        change_pct = (
            round(((points[-1].value - points[0].value) / abs(points[0].value)) * 100, 2)
            if len(points) >= 2 and points[0].value != 0
            else None
        )
        overview.append(
            {
                "id": metric.id,
                "name": metric.name,
                "category": metric.category,
                "unit": metric.unit,
                "direction": metric.direction,
                "status": metric.status,
                "currentValue": latest.value if latest is not None else None,
                "currentPeriodEnd": latest.period_end if latest is not None else None,
                "targetValue": metric.target_value,
                "baselineValue": metric.baseline_value,
                "observationCount": counts.get(metric.id, 0),
                "targetStatus": _target_status(metric, latest.value if latest is not None else None),
                "changeInRange": change,
                "changePctInRange": change_pct,
                "growthObjectiveId": metric.growth_objective_id,
                "experimentId": metric.experiment_id,
                "workflowImprovementId": metric.workflow_improvement_id,
            }
        )
    return overview


def _metric_trends(metrics: list[Metric], points_by_metric: dict[str, list[MetricObservation]]) -> list[dict]:
    trends = []
    for metric in metrics:
        points = points_by_metric.get(metric.id, [])
        if not points:
            continue
        trends.append(
            {
                "metricId": metric.id,
                "name": metric.name,
                "unit": metric.unit,
                "direction": metric.direction,
                "baselineValue": metric.baseline_value,
                "targetValue": metric.target_value,
                "truncated": len(points) > MAX_TREND_POINTS,
                "points": [
                    {
                        "observationId": point.id,
                        "periodStart": point.period_start,
                        "periodEnd": point.period_end,
                        "value": point.value,
                        "valueType": point.value_type,
                        "source": point.source,
                        "recordedAt": point.recorded_at,
                        "revision": point.revision,
                    }
                    for point in points[-MAX_TREND_POINTS:]
                ],
            }
        )
    return trends


def _execution_rows(db: Session, company_id: str) -> list[dict]:
    rows = db.execute(
        select(
            ExecutionTask.id,
            ExecutionTask.title,
            ExecutionTask.status,
            ExecutionTask.priority,
            ExecutionTask.source_type,
            ExecutionTask.source_id,
            ExecutionTask.created_at,
            ExecutionTask.completed_at,
            ExecutionTask.cancelled_at,
            ExecutionTask.due_date,
            ExecutionTask.estimated_effort_hours,
            ExecutionTask.actual_effort_hours,
            ExecutionTask.owner_name,
        ).where(ExecutionTask.company_id == company_id)
    ).all()
    return [
        {
            "id": row.id,
            "title": row.title,
            "status": row.status,
            "priority": row.priority,
            "sourceType": row.source_type,
            "sourceId": row.source_id,
            "createdAt": _as_utc(row.created_at),
            "completedAt": _as_utc(row.completed_at),
            "cancelledAt": _as_utc(row.cancelled_at),
            "dueDate": _as_utc(row.due_date),
            "estimatedEffortHours": row.estimated_effort_hours,
            "actualEffortHours": row.actual_effort_hours,
            "ownerName": row.owner_name,
        }
        for row in rows
    ]


def _execution_section(rows: list[dict], now: datetime) -> dict:
    total = len(rows)
    by_status: dict[str, int] = defaultdict(int)
    for row in rows:
        by_status[row["status"]] += 1
    cancelled = by_status.get("cancelled", 0)
    completed = by_status.get("completed", 0)
    open_count = total - completed - cancelled
    overdue = sum(
        1
        for row in rows
        if row["dueDate"] is not None
        and row["dueDate"] < now
        and row["status"] not in ("completed", "cancelled")
    )
    durations = [
        (row["completedAt"] - row["createdAt"]).total_seconds() / 86400
        for row in rows
        if row["completedAt"] is not None and row["createdAt"] is not None
    ]
    estimated = sum(row["estimatedEffortHours"] or 0 for row in rows)
    actual = sum(row["actualEffortHours"] or 0 for row in rows)
    paired = [
        row
        for row in rows
        if row["estimatedEffortHours"] is not None and row["actualEffortHours"] is not None
    ]
    paired_estimate = sum(row["estimatedEffortHours"] for row in paired)
    paired_actual = sum(row["actualEffortHours"] for row in paired)
    return {
        "total": total,
        "open": open_count,
        "inProgress": by_status.get("in_progress", 0),
        "blocked": by_status.get("blocked", 0),
        "ready": by_status.get("ready", 0),
        "backlog": by_status.get("backlog", 0),
        "completed": completed,
        "cancelled": cancelled,
        "overdue": overdue,
        "completionRate": round(completed / max(1, total - cancelled), 4),
        "overdueRate": round(overdue / max(1, open_count), 4),
        "averageDaysToComplete": round(mean(durations), 2) if durations else None,
        "estimatedHours": round(estimated, 2),
        "actualHours": round(actual, 2),
        "effortVarianceHours": round(paired_actual - paired_estimate, 2) if paired else None,
        "effortPairedCount": len(paired),
        "tasksWithSource": sum(1 for row in rows if row["sourceType"] != "manual"),
        "byStatus": dict(by_status),
    }


def _experiment_section(db: Session, company_id: str, strategy_titles: dict[str, str]) -> list[dict]:
    evaluated = experiment_analytics.evaluate_all(db, company_id)
    execution_counts = execution_task_repository.source_counts(db, company_id, "experiment")
    persisted = defaultdict(list)
    for outcome in experiment_analytics.list_outcomes(db, company_id):
        persisted[outcome.experiment_id].append(outcome.id)
    task_counts: dict[str, dict[str, int]] = {}
    for experiment_id, status in db.execute(
        select(ExperimentTask.experiment_id, ExperimentTask.status).where(
            ExperimentTask.company_id == company_id
        )
    ).all():
        entry = task_counts.setdefault(experiment_id, {"total": 0, "completed": 0})
        entry["total"] += 1
        if status == "completed":
            entry["completed"] += 1
    results = []
    for item in evaluated:
        counts = execution_counts.get(item["experimentId"], {})
        experiment_tasks = task_counts.get(item["experimentId"], {"total": 0, "completed": 0})
        results.append(
            {
                **item,
                "strategyTitle": strategy_titles.get(item["strategyId"]) if item["strategyId"] else None,
                "executionTaskCount": counts.get("total", 0),
                "executionCompletedCount": counts.get("completed", 0),
                "experimentTasksTotal": experiment_tasks["total"],
                "experimentTasksCompleted": experiment_tasks["completed"],
                "persistedOutcomeId": persisted.get(item["experimentId"], [None])[0],
                "periodStart": item["periodStart"],
                "periodEnd": item["periodEnd"],
            }
        )
    return results


def _strategy_section(
    db: Session,
    company_id: str,
    strategies: list[GrowthStrategy],
    experiment_section: list[dict],
    execution_rows: list[dict],
) -> list[dict]:
    execution_by_strategy: dict[str, list[dict]] = defaultdict(list)
    for row in execution_rows:
        if row["sourceType"] == "strategy" and row["sourceId"]:
            execution_by_strategy[row["sourceId"]].append(row)
    experiment_by_strategy: dict[str, list[dict]] = defaultdict(list)
    for item in experiment_section:
        if item["strategyId"]:
            experiment_by_strategy[item["strategyId"]].append(item)
    now = utc_now()
    results = []
    for strategy in strategies:
        experiments = experiment_by_strategy.get(strategy.id, [])
        executed = execution_by_strategy.get(strategy.id, [])
        outcomes = [item for item in experiments if item["observedValue"] is not None]
        results.append(
            {
                "strategyId": strategy.id,
                "title": strategy.title,
                "status": strategy.status,
                "priorityScore": strategy.priority_score,
                "experimentCount": len(experiments),
                "experimentsWithOutcome": len(outcomes),
                "successCount": sum(1 for item in experiments if item["classification"] == "success"),
                "failureCount": sum(1 for item in experiments if item["classification"] == "failure"),
                "inconclusiveCount": sum(1 for item in experiments if item["classification"] == "inconclusive"),
                "executionTaskCount": len(executed),
                "executionCompleted": sum(1 for row in executed if row["status"] == "completed"),
                "executionOpen": sum(1 for row in executed if row["status"] not in ("completed", "cancelled")),
                "executionBlocked": sum(1 for row in executed if row["status"] == "blocked"),
                "executionOverdue": sum(
                    1
                    for row in executed
                    if row["dueDate"] is not None
                    and row["dueDate"] < now
                    and row["status"] not in ("completed", "cancelled")
                ),
                "hasOutcomeEvidence": len(outcomes) > 0,
            }
        )
    return results


def _workflow_improvements(
    db: Session, company_id: str, change_date_override: datetime | None
) -> list[dict]:
    pairs = db.execute(
        select(WorkflowImprovement, WorkflowFinding)
        .join(WorkflowFinding, WorkflowImprovement.finding_id == WorkflowFinding.id)
        .where(
            WorkflowImprovement.company_id == company_id,
            WorkflowFinding.company_id == company_id,
        )
        .order_by(WorkflowFinding.priority_score.desc(), WorkflowImprovement.created_at.desc())
    ).all()
    improvement_ids = [improvement.id for improvement, _finding in pairs]
    metrics = (
        list(
            db.execute(
                select(Metric).where(
                    Metric.company_id == company_id,
                    Metric.workflow_improvement_id.in_(improvement_ids),
                )
            ).scalars().all()
        )
        if improvement_ids
        else []
    )
    metric_ids = [metric.id for metric in metrics]
    observations = (
        list(
            db.execute(
                select(MetricObservation)
                .where(
                    MetricObservation.company_id == company_id,
                    MetricObservation.metric_id.in_(metric_ids),
                    MetricObservation.superseded_by_id.is_(None),
                )
                .order_by(MetricObservation.period_start, MetricObservation.id)
            ).scalars().all()
        )
        if metric_ids
        else []
    )
    obs_by_metric: dict[str, list[MetricObservation]] = defaultdict(list)
    for observation in observations:
        obs_by_metric[observation.metric_id].append(observation)
    metrics_by_improvement: dict[str, list[Metric]] = defaultdict(list)
    for metric in metrics:
        metrics_by_improvement[metric.workflow_improvement_id].append(metric)

    results = []
    for improvement, finding in pairs:
        change_date = _as_utc(change_date_override) or _as_utc(improvement.created_at) or utc_now()
        comparisons = []
        for metric in metrics_by_improvement.get(improvement.id, []):
            points = obs_by_metric.get(metric.id, [])
            before = [point for point in points if (_as_utc(point.period_end) or utc_now()) <= change_date]
            after = [point for point in points if (_as_utc(point.period_end) or utc_now()) > change_date]
            baseline = before[-1] if before else None
            latest = after[-1] if after else None
            classification = "insufficient_data"
            change = change_pct = None
            if baseline is not None and latest is not None:
                change = round(latest.value - baseline.value, 6)
                change_pct = round((change / abs(baseline.value)) * 100, 2) if baseline.value != 0 else None
                if change == 0:
                    classification = "no_change"
                else:
                    improved = change > 0 if metric.direction == "increase" else change < 0
                    classification = "improved" if improved else "declined"
            elif baseline is not None:
                classification = "no_post_change_data"
            elif latest is not None:
                classification = "no_baseline"
            comparisons.append(
                {
                    "metricId": metric.id,
                    "name": metric.name,
                    "unit": metric.unit,
                    "direction": metric.direction,
                    "baselineValue": baseline.value if baseline is not None else metric.baseline_value,
                    "baselinePeriodEnd": baseline.period_end if baseline is not None else None,
                    "latestValue": latest.value if latest is not None else None,
                    "latestPeriodEnd": latest.period_end if latest is not None else None,
                    "change": change,
                    "changePct": change_pct,
                    "classification": classification,
                    "beforeCount": len(before),
                    "afterCount": len(after),
                    "evidenceCount": len({p.evidence_ref for p in [*before, *after] if p.evidence_ref}),
                    "limitations": (
                        "Before/after association only. Other changes in the period may explain it; "
                        "this is not causal evidence."
                    ),
                }
            )
        classifications = {item["classification"] for item in comparisons}
        if not comparisons:
            overall = "insufficient_data"
        elif "improved" in classifications and "declined" in classifications:
            overall = "mixed"
        elif "improved" in classifications:
            overall = "improved"
        elif "declined" in classifications:
            overall = "declined"
        elif classifications <= {"no_change"}:
            overall = "no_change"
        else:
            overall = "insufficient_data"
        complete = [
            item
            for item in comparisons
            if item["classification"] in ("improved", "declined", "no_change")
        ]
        attribution = (
            "medium"
            if complete
            and all(item["beforeCount"] >= 3 and item["afterCount"] >= 3 for item in complete)
            and overall in ("improved", "declined")
            else "low"
        )
        results.append(
            {
                "improvementId": improvement.id,
                "findingId": finding.id,
                "findingProblem": finding.problem,
                "findingStatus": finding.status,
                "improvementType": improvement.improvement_type,
                "description": improvement.description,
                "expectedBenefit": improvement.expected_benefit,
                "benefitBasis": improvement.benefit_basis,
                "automationOpportunity": improvement.automation_opportunity,
                "changeDate": change_date,
                "metrics": comparisons,
                "overallClassification": overall,
                "attributionConfidence": attribution,
                "limitations": (
                    "Workflow improvements are evaluated with before/after observations, not a controlled test. "
                    "No causal claim is made."
                ),
            }
        )
    return results


def _missing_data(
    metrics: list[Metric],
    counts: dict[str, int],
    experiment_section: list[dict],
    objectives: list[GrowthObjective],
    metrics_by_objective: dict[str, int],
    workflow_section: list[dict],
) -> list[dict]:
    missing: list[dict] = []
    for metric in metrics:
        if counts.get(metric.id, 0) == 0:
            missing.append(
                {
                    "kind": "metric_without_observations",
                    "id": metric.id,
                    "title": metric.name,
                    "detail": "The metric is defined but has no recorded observations.",
                    "href": "/analytics",
                }
            )
    for item in experiment_section:
        if item["observedValue"] is None:
            missing.append(
                {
                    "kind": "experiment_without_measurement",
                    "id": item["experimentId"],
                    "title": item["experimentName"],
                    "detail": "No numeric measurement is recorded, so the outcome is inconclusive.",
                    "href": f"/experiments/{item['experimentId']}",
                }
            )
    for objective in objectives:
        if metrics_by_objective.get(objective.id, 0) == 0:
            missing.append(
                {
                    "kind": "objective_without_metric",
                    "id": objective.id,
                    "title": objective.custom_objective or objective.objective_type,
                    "detail": "The growth objective has no linked metric.",
                    "href": "/analytics",
                }
            )
    for item in workflow_section:
        if not item["metrics"]:
            missing.append(
                {
                    "kind": "improvement_without_metric",
                    "id": item["improvementId"],
                    "title": item["description"][:160],
                    "detail": "The workflow improvement has no linked metric, so before/after evidence is unavailable.",
                    "href": "/workflow-audit",
                }
            )
    return missing[:50]


def _insights(
    overview: list[dict],
    trends: list[dict],
    experiment_section: list[dict],
    execution: dict,
    workflow_section: list[dict],
    missing: list[dict],
) -> list[dict]:
    insights: list[dict] = []
    trend_by_metric = {trend["metricId"]: trend for trend in trends}
    for item in overview:
        trend = trend_by_metric.get(item["id"])
        if trend is None or len(trend["points"]) < 2:
            continue
        points = trend["points"]
        first, last = points[0], points[-1]
        change = last["value"] - first["value"]
        if change == 0:
            continue
        improved = change > 0 if item["direction"] == "increase" else change < 0
        estimates = any(point["valueType"] == "estimate" for point in points)
        confidence = round(max(0.2, min(0.8, 0.4 + 0.05 * len(points) - (0.15 if estimates else 0))), 2)
        insights.append(
            {
                "id": f"metric:{item['id']}:{first['observationId']}:{last['observationId']}",
                "kind": "metric_improved" if improved else "metric_declined",
                "title": f"{item['name']} {'improved' if improved else 'declined'}",
                "whatChanged": (
                    f"{item['name']} moved from {first['value']} to {last['value']} {item['unit']} "
                    f"({'desired' if improved else 'undesired'} direction for a metric that should {item['direction']})."
                ),
                "periodStart": first["periodStart"],
                "periodEnd": last["periodEnd"],
                "metricId": item["id"],
                "metricName": item["name"],
                "values": [
                    {"label": "First in range", "value": str(first["value"])},
                    {"label": "Latest in range", "value": str(last["value"])},
                ],
                "observationIds": [point["observationId"] for point in points],
                "confidence": confidence,
                "limitations": (
                    "Manual observations over time; a change does not establish cause."
                    + (" Some points are estimates." if estimates else "")
                ),
                "suggestedNextAction": "Review what changed in this period and link an experiment or improvement before attributing cause.",
                "evidenceType": "measured",
            }
        )
    for item in experiment_section:
        if item["observedValue"] is None:
            continue
        kind = {
            "success": "experiment_success",
            "failure": "experiment_failure",
            "inconclusive": "experiment_inconclusive",
        }[item["classification"]]
        insights.append(
            {
                "id": f"experiment:{item['experimentId']}:{item['outcomeKey']}",
                "kind": kind,
                "title": f"{item['experimentName']}: {item['classification']}",
                "whatChanged": item["criteria"]["reason"],
                "periodStart": item["periodStart"],
                "periodEnd": item["periodEnd"],
                "metricId": None,
                "metricName": item["primaryMetric"],
                "values": [
                    {"label": "Baseline", "value": str(item["baselineValue"])},
                    {"label": "Target", "value": str(item["targetValue"])},
                    {"label": "Observed", "value": str(item["observedValue"])},
                ],
                "observationIds": [item["sourceResultId"]] if item["sourceResultId"] else [],
                "confidence": item["confidence"],
                "limitations": item["limitations"],
                "suggestedNextAction": (
                    "Record the learning and decide whether to scale, stop or redesign."
                    if item["classification"] == "success"
                    else "Review the failure criteria and decide whether to redesign or stop."
                    if item["classification"] == "failure"
                    else "Collect more data or extend the measurement period before deciding."
                ),
                "evidenceType": "measured",
            }
        )
    if execution["blocked"] > 0 or execution["overdue"] > 0:
        insights.append(
            {
                "id": f"execution:delays:{execution['blocked']}:{execution['overdue']}",
                "kind": "execution_delayed",
                "title": "Execution is delayed",
                "whatChanged": (
                    f"{execution['blocked']} task(s) are blocked and {execution['overdue']} are overdue."
                ),
                "periodStart": None,
                "periodEnd": utc_now(),
                "metricId": None,
                "metricName": None,
                "values": [
                    {"label": "Blocked", "value": str(execution["blocked"])},
                    {"label": "Overdue", "value": str(execution["overdue"])},
                ],
                "observationIds": [],
                "confidence": 0.8,
                "limitations": "Operational progress only; this is not a business-impact measurement.",
                "suggestedNextAction": "Unblock dependencies or reassign owners in the Execution workbench.",
                "evidenceType": "operational",
            }
        )
    for item in workflow_section:
        if item["overallClassification"] not in ("improved", "declined"):
            continue
        compared = [metric for metric in item["metrics"] if metric["change"] is not None]
        if not compared:
            continue
        insights.append(
            {
                "id": f"improvement:{item['improvementId']}:{item['overallClassification']}",
                "kind": "workflow_improvement_evidence",
                "title": f"Workflow improvement showed a {item['overallClassification']} association",
                "whatChanged": item["description"],
                "periodStart": min(metric["baselinePeriodEnd"] for metric in compared if metric["baselinePeriodEnd"]),
                "periodEnd": max(metric["latestPeriodEnd"] for metric in compared if metric["latestPeriodEnd"]),
                "metricId": compared[0]["metricId"],
                "metricName": compared[0]["name"],
                "values": [
                    {"label": "Before", "value": str(metric["baselineValue"])} for metric in compared[:4]
                ]
                + [{"label": "After", "value": str(metric["latestValue"])} for metric in compared[:4]],
                "observationIds": [],
                "confidence": 0.3 if item["attributionConfidence"] == "low" else 0.5,
                "limitations": item["limitations"],
                "suggestedNextAction": "Confirm with a controlled experiment before attributing the change to this improvement.",
                "evidenceType": "measured",
            }
        )
    for item in missing:
        if item["kind"] != "objective_without_metric":
            continue
        insights.append(
            {
                "id": f"missing:objective:{item['id']}",
                "kind": "measurement_gap",
                "title": "A growth objective has no measurement",
                "whatChanged": item["detail"],
                "periodStart": None,
                "periodEnd": None,
                "metricId": None,
                "metricName": None,
                "values": [],
                "observationIds": [],
                "confidence": 0.6,
                "limitations": "No metric is defined for this objective, so performance cannot be assessed.",
                "suggestedNextAction": "Define at least one metric and record its first observation.",
                "evidenceType": "missing",
            }
        )
    order = {
        "experiment_failure": 0,
        "metric_declined": 1,
        "execution_delayed": 2,
        "experiment_inconclusive": 3,
        "experiment_success": 4,
        "workflow_improvement_evidence": 5,
        "metric_improved": 6,
        "measurement_gap": 7,
    }
    insights.sort(key=lambda item: (order.get(item["kind"], 9), -item["confidence"]))
    return insights[:30]


def experiment_view(db: Session, company_id: str) -> list[dict]:
    _company(db, company_id)
    strategies = db.execute(select(GrowthStrategy).where(GrowthStrategy.company_id == company_id)).scalars().all()
    titles = {strategy.id: strategy.title for strategy in strategies}
    return _experiment_section(db, company_id, titles)


def workflow_improvement_view(
    db: Session, company_id: str, change_date: datetime | None = None
) -> list[dict]:
    _company(db, company_id)
    return _workflow_improvements(db, company_id, change_date)


def build_dashboard(
    db: Session,
    company_id: str,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    metric_ids: list[str] | None = None,
) -> dict:
    _company(db, company_id)
    start, end = _range(from_date, to_date)
    selected = set(metric_ids) if metric_ids else None

    metrics = list(metric_repository.list_metrics(db, company_id))
    if selected is not None:
        metrics = [metric for metric in metrics if metric.id in selected]
    counts = metric_repository.observation_counts(db, company_id)
    current = metric_repository.current_observations(db, company_id)
    observations = _observations_in_range(db, company_id, start, end, selected)
    points_by_metric: dict[str, list[MetricObservation]] = defaultdict(list)
    for observation in observations:
        points_by_metric[observation.metric_id].append(observation)

    overview = _metric_overview(metrics, current, counts, points_by_metric)
    trends = _metric_trends(metrics, points_by_metric)

    strategies = list(
        db.execute(
            select(GrowthStrategy)
            .where(GrowthStrategy.company_id == company_id)
            .order_by(GrowthStrategy.priority_score.desc(), GrowthStrategy.created_at.desc())
        ).scalars().all()
    )
    strategy_titles = {strategy.id: strategy.title for strategy in strategies}
    experiment_section = _experiment_section(db, company_id, strategy_titles)
    execution_rows = _execution_rows(db, company_id)
    execution = _execution_section(execution_rows, utc_now())
    strategy_section = _strategy_section(db, company_id, strategies, experiment_section, execution_rows)
    workflow_section = _workflow_improvements(db, company_id, None)

    objectives = list(
        db.execute(select(GrowthObjective).where(GrowthObjective.company_id == company_id)).scalars().all()
    )
    metrics_by_objective: dict[str, int] = defaultdict(int)
    for metric in metric_repository.list_metrics(db, company_id):
        if metric.growth_objective_id:
            metrics_by_objective[metric.growth_objective_id] += 1
    missing = _missing_data(metrics, counts, experiment_section, objectives, metrics_by_objective, workflow_section)
    insights = _insights(overview, trends, experiment_section, execution, workflow_section, missing)

    return {
        "companyId": company_id,
        "fromDate": start,
        "toDate": end,
        "generatedAt": utc_now(),
        "metricOverview": overview,
        "metricTrends": trends,
        "experiments": experiment_section,
        "strategies": strategy_section,
        "execution": execution,
        "workflowImprovements": workflow_section,
        "missingData": missing,
        "insights": insights,
    }
