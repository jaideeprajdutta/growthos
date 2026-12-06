"""Opportunity repository — CRUD scoped by company."""

from collections.abc import Sequence

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models import Experiment, Opportunity, OpportunityEvidence
from app.opportunities import scoring
from app.schemas.opportunities import OpportunityCreate, OpportunityUpdate


def get_opportunity(db: Session, opportunity_id: str, company_id: str) -> Opportunity | None:
    return db.execute(
        select(Opportunity).where(Opportunity.id == opportunity_id, Opportunity.company_id == company_id)
    ).scalar_one_or_none()


def create_opportunity(db: Session, company_id: str, data: OpportunityCreate) -> Opportunity:
    opportunity = Opportunity(
        company_id=company_id,
        title=data.title,
        description=data.description or "",
        supporting_evidence=data.supportingEvidence or "",
        expected_impact=data.expectedImpact or "",
        confidence=data.confidence,
        effort=data.effort,
        risk=data.risk or "",
        priority_score=data.priorityScore,
        status=data.status,
        recommended_next_action=data.recommendedNextAction or "",
    )
    if opportunity.priority_score is None:
        # Derive the transparent score from recorded fields; an explicit score wins.
        opportunity.priority_score = scoring.score_opportunity(opportunity)
    db.add(opportunity)
    db.commit()
    db.refresh(opportunity)
    return opportunity


def list_opportunities(db: Session, company_id: str) -> Sequence[Opportunity]:
    return db.execute(
        select(Opportunity)
        .where(Opportunity.company_id == company_id)
        .order_by(Opportunity.created_at.desc(), Opportunity.id.desc())
    ).scalars().all()


def _get_scoped(db: Session, opportunity_id: str, company_id: str) -> Opportunity:
    opportunity = db.execute(
        select(Opportunity).where(Opportunity.id == opportunity_id, Opportunity.company_id == company_id)
    ).scalar_one_or_none()
    if opportunity is None:
        raise NotFoundError(f"Opportunity {opportunity_id} not found.")
    return opportunity


def update_opportunity(db: Session, opportunity_id: str, company_id: str, data: OpportunityUpdate) -> Opportunity:
    opportunity = _get_scoped(db, opportunity_id, company_id)
    if data.title is not None:
        opportunity.title = data.title
    if data.description is not None:
        opportunity.description = data.description
    if data.supportingEvidence is not None:
        opportunity.supporting_evidence = data.supportingEvidence
    if data.expectedImpact is not None:
        opportunity.expected_impact = data.expectedImpact
    if data.confidence is not None:
        opportunity.confidence = data.confidence
    if data.effort is not None:
        opportunity.effort = data.effort
    if data.risk is not None:
        opportunity.risk = data.risk
    if data.priorityScore is not None:
        opportunity.priority_score = data.priorityScore
    if data.status is not None:
        opportunity.status = data.status
    if data.recommendedNextAction is not None:
        opportunity.recommended_next_action = data.recommendedNextAction
    if data.priorityScore is not None:
        opportunity.priority_score = data.priorityScore
    elif any(value is not None for value in (data.confidence, data.effort, data.status)):
        # Keep the score in step with the inputs it is derived from.
        opportunity.priority_score = scoring.score_with_learning(opportunity)
    db.commit()
    db.refresh(opportunity)
    return opportunity


def delete_opportunity(db: Session, opportunity_id: str, company_id: str) -> None:
    """Delete an opportunity and its evidence links without deleting its experiments.

    Linked experiments are real records of work already done, so they are detached
    rather than removed. Deleting the join rows first keeps the foreign keys valid
    on databases that enforce them (PostgreSQL).
    """
    opportunity = _get_scoped(db, opportunity_id, company_id)
    db.execute(
        update(Experiment)
        .where(Experiment.opportunity_id == opportunity.id, Experiment.company_id == company_id)
        .values(opportunity_id=None)
    )
    db.execute(delete(OpportunityEvidence).where(OpportunityEvidence.opportunity_id == opportunity.id))
    db.delete(opportunity)
    db.commit()
