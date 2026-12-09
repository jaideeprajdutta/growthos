"""Strategy repository - company-scoped CRUD, version history and experiment handoff."""

from collections.abc import Sequence

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.constants import LOCAL_ACTOR
from app.core.exceptions import DomainValidationError, DuplicateError, NotFoundError
from app.models import (
    DiagnosticFinding,
    Evidence,
    Experiment,
    GrowthStrategy,
    StrategyVersion,
    utc_now,
)
from app.schemas.strategies import StrategyCreate, StrategyExperimentCreate, StrategyUpdate
from app.strategies import scoring
from app.strategies.snapshots import strategy_snapshot

SCORING_FIELDS = ("impact", "confidence", "urgency", "effort", "cost", "timeToLearnDays", "dependencies")

#: API (camelCase) field -> model attribute.
FIELD_MAP = {
    "targetSegment": "target_segment",
    "growthMechanism": "growth_mechanism",
    "supportingDiagnosis": "supporting_diagnosis",
    "expectedImpact": "expected_impact",
    "timeToLearnDays": "time_to_learn_days",
    "diagnosticFindingId": "diagnostic_finding_id",
}


def get_strategy(db: Session, strategy_id: str, company_id: str) -> GrowthStrategy | None:
    return db.execute(
        select(GrowthStrategy).where(GrowthStrategy.id == strategy_id, GrowthStrategy.company_id == company_id)
    ).scalar_one_or_none()


def require_strategy(db: Session, strategy_id: str, company_id: str) -> GrowthStrategy:
    strategy = get_strategy(db, strategy_id, company_id)
    if strategy is None:
        raise NotFoundError(f"Strategy {strategy_id} not found.")
    return strategy


def list_strategies(db: Session, company_id: str) -> Sequence[GrowthStrategy]:
    return db.execute(
        select(GrowthStrategy)
        .where(GrowthStrategy.company_id == company_id)
        .order_by(GrowthStrategy.priority_score.desc(), GrowthStrategy.created_at.desc(), GrowthStrategy.id.desc())
    ).scalars().all()


def experiment_counts(db: Session, company_id: str) -> dict[str, int]:
    rows = db.execute(
        select(Experiment.strategy_id, func.count(Experiment.id))
        .where(Experiment.company_id == company_id, Experiment.strategy_id.is_not(None))
        .group_by(Experiment.strategy_id)
    ).all()
    return {strategy_id: int(count) for strategy_id, count in rows}


def list_strategy_experiments(db: Session, strategy_id: str, company_id: str) -> Sequence[Experiment]:
    return db.execute(
        select(Experiment)
        .where(Experiment.strategy_id == strategy_id, Experiment.company_id == company_id)
        .order_by(Experiment.created_at.desc(), Experiment.id.desc())
    ).scalars().all()


def list_versions(db: Session, strategy_id: str, company_id: str) -> Sequence[StrategyVersion]:
    return db.execute(
        select(StrategyVersion)
        .where(StrategyVersion.strategy_id == strategy_id, StrategyVersion.company_id == company_id)
        .order_by(StrategyVersion.created_at.desc(), StrategyVersion.id.desc())
    ).scalars().all()


def _validate_links(
    db: Session,
    company_id: str,
    diagnostic_finding_id: str | None,
    evidence_ids: list[str],
) -> None:
    if diagnostic_finding_id:
        exists = db.execute(
            select(DiagnosticFinding.id).where(
                DiagnosticFinding.id == diagnostic_finding_id,
                DiagnosticFinding.company_id == company_id,
            )
        ).scalar_one_or_none()
        if exists is None:
            raise DomainValidationError("The linked diagnostic finding does not exist for this company.")
    if evidence_ids:
        valid = set(
            db.execute(select(Evidence.id).where(Evidence.company_id == company_id, Evidence.id.in_(evidence_ids)))
            .scalars()
            .all()
        )
        invalid = [evidence_id for evidence_id in evidence_ids if evidence_id not in valid]
        if invalid:
            raise DomainValidationError(f"Evidence does not exist for this company: {', '.join(invalid[:5])}.")


def _apply_priority(strategy: GrowthStrategy) -> None:
    strategy.priority_breakdown = scoring.explain_strategy(strategy)
    strategy.priority_score = strategy.priority_breakdown["score"]


def create_strategy(db: Session, company_id: str, data: StrategyCreate) -> GrowthStrategy:
    _validate_links(db, company_id, data.diagnosticFindingId, data.evidenceIds)
    strategy = GrowthStrategy(
        company_id=company_id,
        diagnostic_finding_id=data.diagnosticFindingId,
        title=data.title,
        objective=data.objective,
        target_segment=data.targetSegment,
        growth_mechanism=data.growthMechanism,
        growth_lever=data.growthLever,
        supporting_diagnosis=data.supportingDiagnosis,
        assumptions=data.assumptions,
        dependencies=data.dependencies,
        risks=data.risks,
        expected_impact=data.expectedImpact,
        impact=data.impact,
        confidence=data.confidence,
        urgency=data.urgency,
        effort=data.effort,
        cost=data.cost,
        time_to_learn_days=data.timeToLearnDays,
        status="proposed",
        source="manual",
        version=1,
        evidence_ids=data.evidenceIds,
    )
    _apply_priority(strategy)
    db.add(strategy)
    db.commit()
    db.refresh(strategy)
    return strategy


def update_strategy(db: Session, strategy_id: str, company_id: str, data: StrategyUpdate) -> GrowthStrategy:
    strategy = require_strategy(db, strategy_id, company_id)
    if data.diagnosticFindingId is not None:
        _validate_links(db, company_id, data.diagnosticFindingId, [])
    changes = data.model_dump(exclude_unset=True, exclude={"note"})
    if not changes:
        return strategy
    db.add(
        StrategyVersion(
            strategy_id=strategy.id,
            company_id=company_id,
            version=strategy.version,
            snapshot=strategy_snapshot(strategy),
            change_reason=(data.note or "Manual edit").strip()[:200],
        )
    )
    for field, value in changes.items():
        setattr(strategy, FIELD_MAP.get(field, field), value)
    strategy.version += 1
    if any(field in changes for field in SCORING_FIELDS):
        _apply_priority(strategy)
    db.commit()
    db.refresh(strategy)
    return strategy


def delete_strategy(db: Session, strategy_id: str, company_id: str) -> None:
    """Delete a strategy and its version history but keep its experiments.

    Experiments are real records of work; they are detached, never destroyed.
    """
    strategy = require_strategy(db, strategy_id, company_id)
    db.execute(
        update(Experiment)
        .where(Experiment.strategy_id == strategy.id, Experiment.company_id == company_id)
        .values(strategy_id=None)
    )
    db.execute(delete(StrategyVersion).where(StrategyVersion.strategy_id == strategy.id))
    db.delete(strategy)
    db.commit()


def create_experiment_from_strategy(
    db: Session,
    strategy: GrowthStrategy,
    data: StrategyExperimentCreate,
    company_id: str,
) -> Experiment:
    """Turn a strategy into a runnable experiment record.

    Uses the strategy's latest AI-designed experiment as a template when one
    exists; explicit request overrides always win. Baseline values are never
    invented: they stay empty until the founder records a real measurement.
    """
    existing = list_strategy_experiments(db, strategy.id, company_id)
    template = next((experiment for experiment in existing if experiment.design_json), None)
    design = dict(template.design_json or {}) if template is not None else {}

    hypothesis = (data.hypothesis or (template.hypothesis if template else "") or "").strip()
    if not hypothesis:
        hypothesis = (
            f"If we address the diagnosed constraint behind '{strategy.title}' "
            f"through {strategy.growth_mechanism or 'the proposed mechanism'}, "
            f"the target segment ({strategy.target_segment or 'defined before launch'}) will show a measurable change."
        )
    duplicate = next(
        (experiment for experiment in existing if (experiment.hypothesis or "").strip().lower() == hypothesis.lower()),
        None,
    )
    if duplicate is not None:
        raise DuplicateError("An experiment with this hypothesis already exists for the strategy.")

    guardrail_metrics = data.guardrailMetrics or (template.guardrail_metrics if template else []) or []
    experiment = Experiment(
        company_id=company_id,
        strategy_id=strategy.id,
        diagnostic_finding_id=strategy.diagnostic_finding_id,
        name=(data.name or (template.name if template else "") or strategy.title)[:200],
        description=(template.description if template else "") or f"Created from strategy: {strategy.title}",
        hypothesis=hypothesis[:1000],
        problem=(strategy.supporting_diagnosis or "")[:2000],
        action=(data.action or (template.action if template else "") or strategy.growth_mechanism)[:2000],
        target_audience=(data.targetAudience or strategy.target_segment)[:2000],
        success_metric=(
            data.successMetric or design.get("primaryMetric") or "Primary metric must be defined before launch."
        )[:2000],
        baseline=(data.baseline or "")[:2000],
        target=(data.target or "")[:2000],
        guardrail_metrics=guardrail_metrics,
        owner=(data.owner or "")[:200],
        status="proposed",
        source="manual",
        priority_score=scoring.score_experiment(
            strategy_priority=strategy.priority_score,
            effort=design.get("effortLevel", 3),
            cost=design.get("costLevel", 3),
            time_to_learn_days=design.get("timeToLearnDays", 30),
        ),
        design_json={
            **design,
            "primaryMetric": data.successMetric or design.get("primaryMetric", ""),
            "evidenceIds": design.get("evidenceIds") or (strategy.evidence_ids or []),
            "assumptions": design.get("assumptions") or (strategy.assumptions or []),
        },
        decision_history=[
            {
                "from": None,
                "to": "proposed",
                "status": "proposed",
                "actor": LOCAL_ACTOR,
                "note": f"Created from strategy: {strategy.title}",
                "at": utc_now().isoformat(),
            }
        ],
    )
    db.add(experiment)
    db.commit()
    db.refresh(experiment)
    return experiment
