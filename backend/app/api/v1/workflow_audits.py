"""Workflow Audit routes: run, history, detail, maps, findings and status updates."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user, get_workspace
from app.db.session import get_db
from app.models.workspaces import User, Workspace
from app.repositories import (
    activity_log_repository,
    company_repository,
    execution_task_repository,
    workflow_repository,
)
from app.schemas.workflows import (
    AuditCounts,
    FindingUpdate,
    RejectedAuditItem,
    WorkflowAuditDetailOut,
    WorkflowAuditGenerationOut,
    WorkflowAuditOut,
    WorkflowFindingOut,
    WorkflowOut,
    audit_out,
    finding_out,
    workflow_out,
)
from app.services.limits import usage_scope
from app.workflows import generate_workflow_audit

router = APIRouter(tags=["workflow-audits"])


def _counts(db: Session, audit_id: str) -> AuditCounts:
    return AuditCounts(**workflow_repository.counts(db, audit_id))


@router.post(
    "/companies/{company_id}/workflow-audits/generate",
    response_model=WorkflowAuditGenerationOut,
)
def generate_audit(
    company_id: str,
    force: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> WorkflowAuditGenerationOut:
    """Run a workflow audit from existing evidence, reusing identical results.

    ``force=true`` creates a new audit snapshot; earlier audits are preserved.
    """
    company_repository.require_company(db, company_id, workspace.id)
    with usage_scope(workspace.id, current_user.id):
        result = generate_workflow_audit(db, company_id, force=force)
    if not result.reused:
        activity_log_repository.log_activity(
            db,
            company_id,
            "workflow_audit_completed",
            f"Workflow audit {result.status}: {result.workflows} workflows mapped",
            (
                f"{result.supported_workflows} mapped workflows, {result.findings} findings, "
                f"{result.improvements} improvements, {len(result.rejected)} rejected items."
            ),
        )
        db.commit()
    return WorkflowAuditGenerationOut(
        audit=audit_out(result.audit, _counts(db, result.audit.id)),
        reused=result.reused,
        workflows=result.workflows,
        supportedWorkflows=result.supported_workflows,
        findings=result.findings,
        improvements=result.improvements,
        rejected=[RejectedAuditItem(**item) for item in result.rejected],
    )


@router.get("/companies/{company_id}/workflow-audits", response_model=list[WorkflowAuditOut])
def list_audits(
    company_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[WorkflowAuditOut]:
    company_repository.require_company(db, company_id, workspace.id)
    return [
        audit_out(audit, _counts(db, audit.id))
        for audit in workflow_repository.list_audits(db, company_id)
    ]


@router.get(
    "/companies/{company_id}/workflow-audits/{audit_id}",
    response_model=WorkflowAuditDetailOut,
)
def get_audit_detail(
    company_id: str,
    audit_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> WorkflowAuditDetailOut:
    company_repository.require_company(db, company_id, workspace.id)
    audit = workflow_repository.require_audit(db, audit_id, company_id)
    workflows = workflow_repository.list_workflows(db, audit_id, company_id)
    steps = workflow_repository.steps_by_workflow(db, audit_id, company_id)
    finding_counts = workflow_repository.finding_counts_by_workflow(db, audit_id)
    findings = workflow_repository.list_findings(db, audit_id, company_id)
    improvements = workflow_repository.improvements_by_finding(db, audit_id)
    execution_counts = execution_task_repository.source_counts(db, company_id, "workflow_finding")
    return WorkflowAuditDetailOut(
        audit=audit_out(audit, _counts(db, audit.id)),
        workflows=[
            workflow_out(workflow, steps.get(workflow.id, []), finding_counts.get(workflow.id, 0))
            for workflow in workflows
        ],
        findings=[
            finding_out(finding, improvements.get(finding.id, []), execution_counts.get(finding.id))
            for finding in findings
        ],
    )


@router.get(
    "/companies/{company_id}/workflow-audits/{audit_id}/workflows",
    response_model=list[WorkflowOut],
)
def list_workflow_maps(
    company_id: str,
    audit_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[WorkflowOut]:
    company_repository.require_company(db, company_id, workspace.id)
    workflow_repository.require_audit(db, audit_id, company_id)
    workflows = workflow_repository.list_workflows(db, audit_id, company_id)
    steps = workflow_repository.steps_by_workflow(db, audit_id, company_id)
    finding_counts = workflow_repository.finding_counts_by_workflow(db, audit_id)
    return [
        workflow_out(workflow, steps.get(workflow.id, []), finding_counts.get(workflow.id, 0))
        for workflow in workflows
    ]


@router.get(
    "/companies/{company_id}/workflow-audits/{audit_id}/findings",
    response_model=list[WorkflowFindingOut],
)
def list_audit_findings(
    company_id: str,
    audit_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[WorkflowFindingOut]:
    company_repository.require_company(db, company_id, workspace.id)
    workflow_repository.require_audit(db, audit_id, company_id)
    findings = workflow_repository.list_findings(db, audit_id, company_id)
    improvements = workflow_repository.improvements_by_finding(db, audit_id)
    execution_counts = execution_task_repository.source_counts(db, company_id, "workflow_finding")
    return [
        finding_out(finding, improvements.get(finding.id, []), execution_counts.get(finding.id))
        for finding in findings
    ]


@router.get(
    "/companies/{company_id}/workflow-audits/{audit_id}/findings/{finding_id}",
    response_model=WorkflowFindingOut,
)
def get_audit_finding(
    company_id: str,
    audit_id: str,
    finding_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> WorkflowFindingOut:
    company_repository.require_company(db, company_id, workspace.id)
    workflow_repository.require_audit(db, audit_id, company_id)
    finding = workflow_repository.require_finding(db, finding_id, audit_id, company_id)
    improvements = workflow_repository.improvements_by_finding(db, audit_id)
    execution_counts = execution_task_repository.source_counts(db, company_id, "workflow_finding")
    return finding_out(finding, improvements.get(finding.id, []), execution_counts.get(finding.id))


@router.put(
    "/companies/{company_id}/workflow-audits/{audit_id}/findings/{finding_id}",
    response_model=WorkflowFindingOut,
)
def update_finding(
    company_id: str,
    audit_id: str,
    finding_id: str,
    data: FindingUpdate,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> WorkflowFindingOut:
    """Accept, reject or defer one finding. Audit history is otherwise immutable."""
    company_repository.require_company(db, company_id, workspace.id)
    workflow_repository.require_audit(db, audit_id, company_id)
    finding = workflow_repository.update_finding_status(
        db, finding_id, audit_id, company_id, data.status
    )
    activity_log_repository.log_activity(
        db,
        company_id,
        "workflow_finding_status_changed",
        f"Workflow finding marked {finding.status}",
        finding.problem[:300],
    )
    db.commit()
    improvements = workflow_repository.improvements_by_finding(db, audit_id)
    execution_counts = execution_task_repository.source_counts(db, company_id, "workflow_finding")
    return finding_out(finding, improvements.get(finding.id, []), execution_counts.get(finding.id))
