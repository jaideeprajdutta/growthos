"""Deterministic experiment outcome classification for Stage 6.

The classification is a criteria check over recorded numbers, never an AI
judgement and never a significance claim:

- no numeric observed value -> inconclusive
- no numeric target -> inconclusive (success cannot be defined)
- target met -> success
- target missed and the value moved away from the baseline -> failure
- target missed but the value improved over the baseline -> inconclusive
  (partial signal, more data needed)
- target missed with no baseline -> inconclusive

Execution task completion is deliberately not an input.
"""

from __future__ import annotations

import hashlib
from datetime import timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Experiment, ExperimentLearning, ExperimentOutcome, ExperimentResult, utc_now
from app.schemas.experiment_results import calculate_result

CLASSIFICATIONS = ("success", "failure", "inconclusive")


def _as_utc(value):
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _results(db: Session, experiment_id: str) -> list[ExperimentResult]:
    return list(
        db.execute(
            select(ExperimentResult)
            .where(ExperimentResult.experiment_id == experiment_id)
            .order_by(ExperimentResult.recorded_at.desc(), ExperimentResult.id.desc())
        ).scalars().all()
    )


def _learning(db: Session, experiment_id: str) -> ExperimentLearning | None:
    return db.execute(
        select(ExperimentLearning).where(ExperimentLearning.experiment_id == experiment_id)
    ).scalar_one_or_none()


def metric_names(experiment: Experiment) -> dict:
    design = experiment.design_json or {}
    return {
        "primary": design.get("primaryMetric") or experiment.success_metric or "",
        "secondary": design.get("secondaryMetrics") or [],
        "guardrails": design.get("guardrailMetrics") or experiment.guardrail_metrics or [],
    }


def evaluate_experiment(db: Session, experiment: Experiment) -> dict:
    """Return a deterministic outcome dict for one experiment."""
    results = _results(db, experiment.id)
    latest = results[0] if results else None
    learning = _learning(db, experiment.id)
    names = metric_names(experiment)

    classification = "inconclusive"
    baseline = target = observed = None
    direction = "increase"
    met_target = None
    reason = ""
    limitations: list[str] = []

    if latest is None or latest.observed_value is None:
        reason = "No numeric observed value has been recorded."
    else:
        observed = float(latest.observed_value)
        baseline = latest.baseline_value
        target = latest.target_value
        direction = latest.direction or "increase"
        if target is None:
            reason = "No numeric target is recorded, so success cannot be determined."
        else:
            met_target = observed >= target if direction == "increase" else observed <= target
            if met_target:
                classification = "success"
                reason = "The observed value met the recorded target."
            elif baseline is not None:
                improved = observed > baseline if direction == "increase" else observed < baseline
                if improved:
                    classification = "inconclusive"
                    reason = "The target was missed, but the value improved over the baseline; more data is needed."
                else:
                    classification = "failure"
                    reason = "The target was missed and the value did not improve over the baseline."
            else:
                reason = "The target was missed and no baseline is recorded to interpret the change."

    limitations.append(
        "Classification compares the latest recorded numeric result with the recorded target; "
        "free-text success/failure criteria were not parsed."
    )
    limitations.append("No statistical significance test was performed; this is a criteria check, not proof.")
    if names["guardrails"]:
        limitations.append("Guardrail metrics are textual and were not numerically evaluated.")
    if learning is not None:
        limitations.append(
            f"A human learning outcome ({learning.outcome}) exists for context but does not override this classification."
        )
    if latest is not None and (latest.measurement_start is None or latest.measurement_end is None):
        limitations.append("The measurement period is incomplete.")

    confidence = 0.2
    if target is not None:
        confidence += 0.15
    if baseline is not None:
        confidence += 0.1
    if latest is not None and latest.measurement_start and latest.measurement_end:
        confidence += 0.1
    if latest is not None and latest.evidence_ids:
        confidence += 0.1
    if len(results) >= 2:
        confidence += 0.1
    if classification == "inconclusive":
        confidence = min(confidence, 0.45)
    confidence = round(min(0.8, confidence), 2)

    evidence_ids = list(latest.evidence_ids or []) if latest is not None else []
    calculated = (
        calculate_result(baseline, observed, target, direction) if latest is not None else {}
    )
    criteria = {
        "rule": "latest numeric result vs recorded target; baseline used only to distinguish failure from inconclusive",
        "baseline": baseline,
        "target": target,
        "observed": observed,
        "direction": direction,
        "metTarget": met_target,
        "resultId": latest.id if latest is not None else None,
        "resultCount": len(results),
        "manualLearningOutcome": learning.outcome if learning is not None else None,
        "reason": reason,
    }
    key = hashlib.sha256(
        "|".join(
            str(part)
            for part in (
                experiment.id,
                latest.id if latest is not None else "",
                baseline,
                target,
                observed,
                direction,
                classification,
            )
        ).encode("utf-8")
    ).hexdigest()

    return {
        "experimentId": experiment.id,
        "experimentName": experiment.name or experiment.hypothesis[:200],
        "experimentStatus": experiment.status,
        "strategyId": experiment.strategy_id,
        "hypothesis": experiment.hypothesis,
        "primaryMetric": names["primary"],
        "secondaryMetrics": names["secondary"],
        "guardrailMetrics": names["guardrails"],
        "classification": classification,
        "baselineValue": baseline,
        "targetValue": target,
        "observedValue": observed,
        "periodStart": _as_utc(latest.measurement_start) if latest is not None else None,
        "periodEnd": _as_utc(latest.measurement_end) if latest is not None else None,
        "evidenceIds": evidence_ids,
        "confidence": confidence,
        "limitations": " ".join(limitations),
        "latestDataSource": latest.data_source if latest is not None else None,
        "targetAttainmentPct": calculated.get("targetAttainmentPct"),
        "learningOutcome": learning.outcome if learning is not None else None,
        "criteria": criteria,
        "outcomeKey": key,
        "sourceResultId": latest.id if latest is not None else None,
        "recordedAt": _as_utc(latest.recorded_at) if latest is not None else None,
    }


def evaluate_all(db: Session, company_id: str, experiment_ids: list[str] | None = None) -> list[dict]:
    query = select(Experiment).where(Experiment.company_id == company_id)
    if experiment_ids is not None:
        query = query.where(Experiment.id.in_(experiment_ids))
    experiments = db.execute(query.order_by(Experiment.created_at.desc(), Experiment.id.desc())).scalars().all()
    return [evaluate_experiment(db, experiment) for experiment in experiments]


def persist_outcome(db: Session, company_id: str, experiment_id: str) -> tuple[ExperimentOutcome, bool]:
    experiment = db.execute(
        select(Experiment).where(Experiment.id == experiment_id, Experiment.company_id == company_id)
    ).scalar_one_or_none()
    if experiment is None:
        from app.core.exceptions import NotFoundError

        raise NotFoundError(f"Experiment {experiment_id} not found.")
    evaluated = evaluate_experiment(db, experiment)
    existing = db.execute(
        select(ExperimentOutcome).where(
            ExperimentOutcome.company_id == company_id,
            ExperimentOutcome.outcome_key == evaluated["outcomeKey"],
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False
    outcome = ExperimentOutcome(
        company_id=company_id,
        experiment_id=experiment.id,
        outcome_key=evaluated["outcomeKey"],
        classification=evaluated["classification"],
        primary_metric=evaluated["primaryMetric"][:500],
        baseline_value=evaluated["baselineValue"],
        target_value=evaluated["targetValue"],
        observed_value=evaluated["observedValue"],
        period_start=evaluated["periodStart"],
        period_end=evaluated["periodEnd"],
        evidence_ids=evaluated["evidenceIds"],
        confidence=evaluated["confidence"],
        limitations=evaluated["limitations"],
        criteria_json=evaluated["criteria"],
        source_result_id=evaluated["sourceResultId"],
        computed_at=utc_now(),
    )
    db.add(outcome)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.execute(
            select(ExperimentOutcome).where(ExperimentOutcome.outcome_key == evaluated["outcomeKey"])
        ).scalar_one()
        return existing, False
    db.refresh(outcome)
    return outcome, True


def list_outcomes(db: Session, company_id: str, experiment_id: str | None = None) -> list[ExperimentOutcome]:
    query = select(ExperimentOutcome).where(ExperimentOutcome.company_id == company_id)
    if experiment_id:
        query = query.where(ExperimentOutcome.experiment_id == experiment_id)
    return list(
        db.execute(query.order_by(ExperimentOutcome.computed_at.desc(), ExperimentOutcome.id.desc()))
        .scalars()
        .all()
    )
