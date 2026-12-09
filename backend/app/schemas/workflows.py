"""Workflow Audit API schemas - mirror frontend types."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models import (
    Workflow,
    WorkflowAudit,
    WorkflowFinding,
    WorkflowImprovement,
    WorkflowStep,
)

FindingStatus = Literal["proposed", "accepted", "rejected", "deferred"]


class WorkflowStepOut(BaseModel):
    id: str
    workflowId: str
    sequence: int
    name: str
    description: str
    ownerRole: str
    tools: list[str]
    inputs: list[str]
    outputs: list[str]
    handoffTo: str
    automationLevel: str
    approvalPoint: bool
    dependencies: list[str]
    bottleneckNotes: str
    evidenceIds: list[str]
    isInferred: bool


class WorkflowImprovementOut(BaseModel):
    id: str
    findingId: str
    improvementType: str
    description: str
    expectedBenefit: str
    benefitBasis: str
    requiredTools: list[str]
    dependencies: list[str]
    risks: list[str]
    effort: int
    requiresApproval: bool
    automationOpportunity: bool
    successMeasure: str


class WorkflowFindingOut(BaseModel):
    id: str
    auditId: str
    workflowId: str
    stepId: str | None
    companyId: str
    diagnosticFindingId: str | None
    category: str
    problem: str
    businessImpact: str
    affectedStakeholders: list[str]
    rootCauseHypothesis: str
    confidence: float
    confidenceBasis: str
    evidenceLimitations: str
    validationMethod: str
    dependencies: list[str]
    impact: int
    urgency: int
    frequencyScale: int
    effort: int
    timeToValidateDays: int
    priorityScore: int
    priorityBreakdown: dict | None
    status: str
    evidenceIds: list[str]
    metadata: dict | None
    improvements: list[WorkflowImprovementOut]
    executionTaskCount: int = 0
    openExecutionTaskCount: int = 0
    createdAt: datetime
    updatedAt: datetime


class WorkflowOut(BaseModel):
    id: str
    auditId: str
    companyId: str
    name: str
    category: str
    objective: str
    trigger: str
    expectedOutcome: str
    status: str
    confidence: float
    rationale: str
    evidenceIds: list[str]
    metadata: dict | None
    steps: list[WorkflowStepOut]
    findingCount: int
    createdAt: datetime
    updatedAt: datetime


class AuditCounts(BaseModel):
    workflows: int = 0
    supportedWorkflows: int = 0
    steps: int = 0
    findings: int = 0
    improvements: int = 0
    automationOpportunities: int = 0


class WorkflowAuditOut(BaseModel):
    id: str
    companyId: str
    status: str
    summary: str
    model: str | None
    counts: AuditCounts
    createdAt: datetime
    updatedAt: datetime


class WorkflowAuditDetailOut(BaseModel):
    audit: WorkflowAuditOut
    workflows: list[WorkflowOut]
    findings: list[WorkflowFindingOut]


class RejectedAuditItem(BaseModel):
    kind: str
    title: str
    reason: str


class WorkflowAuditGenerationOut(BaseModel):
    audit: WorkflowAuditOut
    reused: bool
    workflows: int
    supportedWorkflows: int
    findings: int
    improvements: int
    rejected: list[RejectedAuditItem]


class FindingUpdate(BaseModel):
    status: FindingStatus


def improvement_out(improvement: WorkflowImprovement) -> WorkflowImprovementOut:
    return WorkflowImprovementOut(
        id=improvement.id,
        findingId=improvement.finding_id,
        improvementType=improvement.improvement_type,
        description=improvement.description,
        expectedBenefit=improvement.expected_benefit,
        benefitBasis=improvement.benefit_basis,
        requiredTools=improvement.required_tools or [],
        dependencies=improvement.dependencies or [],
        risks=improvement.risks or [],
        effort=improvement.effort,
        requiresApproval=improvement.requires_approval,
        automationOpportunity=improvement.automation_opportunity,
        successMeasure=improvement.success_measure,
    )


def step_out(step: WorkflowStep) -> WorkflowStepOut:
    return WorkflowStepOut(
        id=step.id,
        workflowId=step.workflow_id,
        sequence=step.sequence,
        name=step.name,
        description=step.description,
        ownerRole=step.owner_role,
        tools=step.tools or [],
        inputs=step.inputs or [],
        outputs=step.outputs or [],
        handoffTo=step.handoff_to,
        automationLevel=step.automation_level,
        approvalPoint=step.approval_point,
        dependencies=step.dependencies or [],
        bottleneckNotes=step.bottleneck_notes,
        evidenceIds=step.evidence_ids or [],
        isInferred=step.is_inferred,
    )


def finding_out(
    finding: WorkflowFinding,
    improvements: list[WorkflowImprovement] | None = None,
    execution_counts: dict | None = None,
) -> WorkflowFindingOut:
    execution_counts = execution_counts or {}
    return WorkflowFindingOut(
        id=finding.id,
        auditId=finding.audit_id,
        workflowId=finding.workflow_id,
        stepId=finding.step_id,
        companyId=finding.company_id,
        diagnosticFindingId=finding.diagnostic_finding_id,
        category=finding.category,
        problem=finding.problem,
        businessImpact=finding.business_impact,
        affectedStakeholders=finding.affected_stakeholders or [],
        rootCauseHypothesis=finding.root_cause_hypothesis,
        confidence=finding.confidence,
        confidenceBasis=finding.confidence_basis,
        evidenceLimitations=finding.evidence_limitations,
        validationMethod=finding.validation_method,
        dependencies=finding.dependencies or [],
        impact=finding.impact,
        urgency=finding.urgency,
        frequencyScale=finding.frequency_scale,
        effort=finding.effort,
        timeToValidateDays=finding.time_to_validate_days,
        priorityScore=finding.priority_score,
        priorityBreakdown=finding.priority_breakdown,
        status=finding.status,
        evidenceIds=finding.evidence_ids or [],
        metadata=finding.metadata_json,
        improvements=[improvement_out(item) for item in improvements or []],
        executionTaskCount=execution_counts.get("total", 0),
        openExecutionTaskCount=execution_counts.get("open", 0),
        createdAt=finding.created_at,
        updatedAt=finding.updated_at,
    )


def workflow_out(
    workflow: Workflow,
    steps: list[WorkflowStep] | None = None,
    finding_count: int = 0,
) -> WorkflowOut:
    return WorkflowOut(
        id=workflow.id,
        auditId=workflow.audit_id,
        companyId=workflow.company_id,
        name=workflow.name,
        category=workflow.category,
        objective=workflow.objective,
        trigger=workflow.trigger,
        expectedOutcome=workflow.expected_outcome,
        status=workflow.status,
        confidence=workflow.confidence,
        rationale=workflow.rationale,
        evidenceIds=workflow.evidence_ids or [],
        metadata=workflow.metadata_json,
        steps=[step_out(step) for step in steps or []],
        findingCount=finding_count,
        createdAt=workflow.created_at,
        updatedAt=workflow.updated_at,
    )


def audit_out(audit: WorkflowAudit, counts: AuditCounts | None = None) -> WorkflowAuditOut:
    return WorkflowAuditOut(
        id=audit.id,
        companyId=audit.company_id,
        status=audit.status,
        summary=audit.summary,
        model=audit.model,
        counts=counts or AuditCounts(),
        createdAt=audit.created_at,
        updatedAt=audit.updated_at,
    )
