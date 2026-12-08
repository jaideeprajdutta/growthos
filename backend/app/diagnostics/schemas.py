"""AI payload schemas for the diagnostics engine.

The ten dimensions cover the growth engine rather than a generic SaaS funnel;
the business-model lens in ``run.py`` adapts what each dimension means. Every
finding must be honest about its epistemic basis and what is still unknown.
"""

from typing import Literal

from pydantic import BaseModel, Field

DiagnosticDimension = Literal[
    "icp_segments",
    "positioning",
    "acquisition",
    "conversion",
    "activation",
    "retention",
    "monetization",
    "expansion",
    "sales_gtm",
    "growth_operations",
]

EvidenceBasis = Literal["verified_fact", "evidence_inference", "hypothesis"]

DimensionStatus = Literal[
    "problem_identified",
    "opportunity_identified",
    "no_substantiated_problem",
    "insufficient_evidence",
    "not_applicable",
]


class DimensionAssessmentPayload(BaseModel):
    """Explicit status for one growth dimension - never silently 'healthy'."""

    dimension: DiagnosticDimension
    status: DimensionStatus
    rationale: str = Field(default="", max_length=2000)
    evidence_ids: list[str] = Field(default_factory=list)


class SummaryRepairPayload(BaseModel):
    """Corrected overall summary after grounding feedback."""

    summary: str = Field(min_length=1, max_length=5000)


class DiagnosticFindingPayload(BaseModel):
    """One evidence-backed diagnostic finding."""

    dimension: DiagnosticDimension
    problem_statement: str = Field(min_length=1, max_length=4000)
    description: str = Field(min_length=1, max_length=4000)
    why_it_matters: str = Field(default="", max_length=3000)
    category: Literal["confirmed_issue", "potential_bottleneck", "recommendation", "unknown_area"]
    evidence_basis: EvidenceBasis = "evidence_inference"
    #: Legacy field kept so older clients/payloads remain valid. New output
    #: uses impact/urgency/effort; persisted severity mirrors impact.
    severity: int | None = Field(default=None, ge=1, le=5)
    impact: int | None = Field(default=None, ge=1, le=5)
    urgency: int = Field(ge=1, le=5, default=3)
    effort: int = Field(ge=1, le=5, default=3)
    confidence: float = Field(ge=0, le=1, default=0.5)
    confidence_basis: str = Field(default="", max_length=2000)
    root_cause_hypothesis: str = Field(default="", max_length=4000)
    validation_method: str = Field(default="", max_length=4000)
    suggested_next_step: str = Field(default="", max_length=2000)
    missing_information: str = Field(default="", max_length=3000)
    evidence_ids: list[str] = Field(default_factory=list)


class DiagnosticsPayload(BaseModel):
    """Full diagnostic output for a company."""

    summary: str = Field(default="", max_length=5000)
    overall_confidence: float = Field(ge=0, le=1, default=0.5)
    findings: list[DiagnosticFindingPayload] = Field(default_factory=list)
    #: One explicit assessment per growth dimension. Missing entries are
    #: filled deterministically as insufficient evidence.
    dimension_assessments: list[DimensionAssessmentPayload] = Field(default_factory=list)
