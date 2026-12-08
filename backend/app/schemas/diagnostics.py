"""Diagnostic API schemas — mirror frontend types."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel

from app.models import DiagnosticFinding, DiagnosticRun


class DiagnosticRunOut(BaseModel):
    id: str
    companyId: str
    runAt: datetime
    model: Optional[str]
    aiUsage: Optional[dict]
    inputSummary: Optional[str]
    summary: Optional[str] = None
    overallConfidence: Optional[float] = None
    #: Explicit status for all ten dimensions (not hidden in ai_usage).
    dimensionAssessments: list[dict] = []
    createdAt: datetime
    updatedAt: datetime


def diagnostic_run_out(run: DiagnosticRun) -> DiagnosticRunOut:
    usage = run.ai_usage_json or {}
    return DiagnosticRunOut(
        id=run.id,
        companyId=run.company_id,
        runAt=run.run_at,
        model=run.model,
        aiUsage=usage or None,
        inputSummary=run.input_summary,
        summary=run.summary,
        overallConfidence=usage.get("overall_confidence"),
        dimensionAssessments=usage.get("dimension_assessments") or [],
        createdAt=run.created_at,
        updatedAt=run.updated_at,
    )


class DiagnosticFindingOut(BaseModel):
    id: str
    runId: str
    companyId: str
    dimension: str
    problemStatement: Optional[str]
    description: Optional[str]
    category: str
    severity: Optional[int]
    confidence: Optional[float]
    evidenceIds: list[str]
    rootCauseHypothesis: Optional[str]
    validationMethod: Optional[str]
    suggestedNextStep: Optional[str]
    # Structured Stage 2 attributes (older rows leave these null).
    impact: Optional[int] = None
    urgency: Optional[int] = None
    effort: Optional[int] = None
    priorityScore: Optional[float] = None
    evidenceBasis: Optional[str] = None
    whyItMatters: Optional[str] = None
    confidenceBasis: Optional[str] = None
    missingInformation: Optional[str] = None
    createdAt: datetime
    updatedAt: datetime


def diagnostic_finding_out(finding: DiagnosticFinding) -> DiagnosticFindingOut:
    metadata = finding.metadata_json or {}
    return DiagnosticFindingOut(
        id=finding.id,
        runId=finding.run_id,
        companyId=finding.company_id,
        dimension=finding.dimension,
        problemStatement=finding.problem_statement,
        description=finding.description,
        category=finding.category,
        severity=finding.severity,
        confidence=finding.confidence,
        evidenceIds=finding.evidence_ids or [],
        rootCauseHypothesis=finding.root_cause_hypothesis,
        validationMethod=finding.validation_method,
        suggestedNextStep=finding.suggested_next_step,
        impact=metadata.get("impact"),
        urgency=metadata.get("urgency"),
        effort=metadata.get("effort"),
        priorityScore=metadata.get("priority"),
        evidenceBasis=metadata.get("evidenceBasis"),
        whyItMatters=metadata.get("whyItMatters"),
        confidenceBasis=metadata.get("confidenceBasis"),
        missingInformation=metadata.get("missingInformation"),
        createdAt=finding.created_at,
        updatedAt=finding.updated_at,
    )
