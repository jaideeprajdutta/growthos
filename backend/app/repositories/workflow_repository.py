"""Workflow Audit repository - company-scoped reads and finding status updates."""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models import Workflow, WorkflowAudit, WorkflowFinding, WorkflowImprovement, WorkflowStep


def get_audit(db: Session, audit_id: str, company_id: str) -> WorkflowAudit | None:
    return db.execute(
        select(WorkflowAudit).where(WorkflowAudit.id == audit_id, WorkflowAudit.company_id == company_id)
    ).scalar_one_or_none()


def require_audit(db: Session, audit_id: str, company_id: str) -> WorkflowAudit:
    audit = get_audit(db, audit_id, company_id)
    if audit is None:
        raise NotFoundError(f"Workflow audit {audit_id} not found.")
    return audit


def list_audits(db: Session, company_id: str) -> Sequence[WorkflowAudit]:
    return db.execute(
        select(WorkflowAudit)
        .where(WorkflowAudit.company_id == company_id)
        .order_by(WorkflowAudit.created_at.desc(), WorkflowAudit.id.desc())
    ).scalars().all()


def counts(db: Session, audit_id: str) -> dict:
    workflows = int(
        db.execute(select(func.count(Workflow.id)).where(Workflow.audit_id == audit_id)).scalar_one() or 0
    )
    supported = int(
        db.execute(
            select(func.count(Workflow.id)).where(
                Workflow.audit_id == audit_id, Workflow.status.in_(("supported", "inferred"))
            )
        ).scalar_one()
        or 0
    )
    steps = int(
        db.execute(
            select(func.count(WorkflowStep.id))
            .join(Workflow, WorkflowStep.workflow_id == Workflow.id)
            .where(Workflow.audit_id == audit_id)
        ).scalar_one()
        or 0
    )
    findings = int(
        db.execute(
            select(func.count(WorkflowFinding.id)).where(WorkflowFinding.audit_id == audit_id)
        ).scalar_one()
        or 0
    )
    improvements = int(
        db.execute(
            select(func.count(WorkflowImprovement.id))
            .join(WorkflowFinding, WorkflowImprovement.finding_id == WorkflowFinding.id)
            .where(WorkflowFinding.audit_id == audit_id)
        ).scalar_one()
        or 0
    )
    automation = int(
        db.execute(
            select(func.count(WorkflowImprovement.id))
            .join(WorkflowFinding, WorkflowImprovement.finding_id == WorkflowFinding.id)
            .where(
                WorkflowFinding.audit_id == audit_id,
                WorkflowImprovement.automation_opportunity.is_(True),
            )
        ).scalar_one()
        or 0
    )
    return {
        "workflows": workflows,
        "supportedWorkflows": supported,
        "steps": steps,
        "findings": findings,
        "improvements": improvements,
        "automationOpportunities": automation,
    }


def list_workflows(db: Session, audit_id: str, company_id: str) -> Sequence[Workflow]:
    return db.execute(
        select(Workflow)
        .where(Workflow.audit_id == audit_id, Workflow.company_id == company_id)
        .order_by(Workflow.created_at, Workflow.id)
    ).scalars().all()


def steps_by_workflow(db: Session, audit_id: str, company_id: str) -> dict[str, list[WorkflowStep]]:
    rows = db.execute(
        select(WorkflowStep)
        .join(Workflow, WorkflowStep.workflow_id == Workflow.id)
        .where(Workflow.audit_id == audit_id, WorkflowStep.company_id == company_id)
        .order_by(WorkflowStep.sequence, WorkflowStep.id)
    ).scalars().all()
    grouped: dict[str, list[WorkflowStep]] = {}
    for row in rows:
        grouped.setdefault(row.workflow_id, []).append(row)
    return grouped


def list_findings(db: Session, audit_id: str, company_id: str) -> Sequence[WorkflowFinding]:
    return db.execute(
        select(WorkflowFinding)
        .where(WorkflowFinding.audit_id == audit_id, WorkflowFinding.company_id == company_id)
        .order_by(WorkflowFinding.priority_score.desc(), WorkflowFinding.created_at.desc(), WorkflowFinding.id.desc())
    ).scalars().all()


def finding_counts_by_workflow(db: Session, audit_id: str) -> dict[str, int]:
    rows = db.execute(
        select(WorkflowFinding.workflow_id, func.count(WorkflowFinding.id))
        .where(WorkflowFinding.audit_id == audit_id)
        .group_by(WorkflowFinding.workflow_id)
    ).all()
    return {workflow_id: int(count) for workflow_id, count in rows}


def improvements_by_finding(db: Session, audit_id: str) -> dict[str, list[WorkflowImprovement]]:
    rows = db.execute(
        select(WorkflowImprovement)
        .join(WorkflowFinding, WorkflowImprovement.finding_id == WorkflowFinding.id)
        .where(WorkflowFinding.audit_id == audit_id)
        .order_by(WorkflowImprovement.created_at, WorkflowImprovement.id)
    ).scalars().all()
    grouped: dict[str, list[WorkflowImprovement]] = {}
    for row in rows:
        grouped.setdefault(row.finding_id, []).append(row)
    return grouped


def require_finding(db: Session, finding_id: str, audit_id: str, company_id: str) -> WorkflowFinding:
    finding = db.execute(
        select(WorkflowFinding).where(
            WorkflowFinding.id == finding_id,
            WorkflowFinding.audit_id == audit_id,
            WorkflowFinding.company_id == company_id,
        )
    ).scalar_one_or_none()
    if finding is None:
        raise NotFoundError(f"Workflow finding {finding_id} not found.")
    return finding


def update_finding_status(db: Session, finding_id: str, audit_id: str, company_id: str, status: str) -> WorkflowFinding:
    finding = require_finding(db, finding_id, audit_id, company_id)
    finding.status = status
    db.commit()
    db.refresh(finding)
    return finding
