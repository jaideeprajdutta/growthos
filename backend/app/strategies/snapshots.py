"""Serialisation of a strategy into an immutable history snapshot."""

from app.models.strategies import GrowthStrategy


def strategy_snapshot(strategy: GrowthStrategy) -> dict:
    return {
        "title": strategy.title,
        "objective": strategy.objective,
        "targetSegment": strategy.target_segment,
        "growthMechanism": strategy.growth_mechanism,
        "growthLever": strategy.growth_lever,
        "supportingDiagnosis": strategy.supporting_diagnosis,
        "assumptions": strategy.assumptions or [],
        "dependencies": strategy.dependencies or [],
        "risks": strategy.risks or [],
        "expectedImpact": strategy.expected_impact,
        "impact": strategy.impact,
        "confidence": strategy.confidence,
        "urgency": strategy.urgency,
        "effort": strategy.effort,
        "cost": strategy.cost,
        "timeToLearnDays": strategy.time_to_learn_days,
        "priorityScore": strategy.priority_score,
        "priorityBreakdown": strategy.priority_breakdown,
        "evidenceIds": strategy.evidence_ids or [],
        "diagnosticFindingId": strategy.diagnostic_finding_id,
        "status": strategy.status,
        "version": strategy.version,
    }
