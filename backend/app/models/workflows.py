"""Workflow Audit models - Stage 4 process mapping, findings and improvements.

An audit is an immutable snapshot of one AI-assisted analysis: workflows,
their ordered steps, evidence-backed findings and proposed improvements.
Re-running an audit creates a new ``WorkflowAudit`` row so history is kept;
finding status is the only mutable field.
"""

from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id


class WorkflowAudit(Base, TimestampMixin):
    __tablename__ = "workflow_audits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="completed")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ai_usage_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    input_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Fingerprint of the inputs (company + latest Stage 1/2/3 records + evidence
    #: count) so a repeated request reuses this audit instead of duplicating it.
    generation_key: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="ai")


class Workflow(Base, TimestampMixin):
    __tablename__ = "workflows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    audit_id: Mapped[str] = mapped_column(String(36), ForeignKey("workflow_audits.id"), nullable=False, index=True)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False, default="")
    trigger: Mapped[str] = mapped_column(Text, nullable=False, default="")
    expected_outcome: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="insufficient_evidence")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.2)
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_ids: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class WorkflowStep(Base, TimestampMixin):
    __tablename__ = "workflow_steps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workflow_id: Mapped[str] = mapped_column(String(36), ForeignKey("workflows.id"), nullable=False, index=True)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    owner_role: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    tools: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    inputs: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    outputs: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    handoff_to: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    automation_level: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")
    approval_point: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dependencies: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    bottleneck_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_ids: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    is_inferred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class WorkflowFinding(Base, TimestampMixin):
    __tablename__ = "workflow_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    audit_id: Mapped[str] = mapped_column(String(36), ForeignKey("workflow_audits.id"), nullable=False, index=True)
    workflow_id: Mapped[str] = mapped_column(String(36), ForeignKey("workflows.id"), nullable=False, index=True)
    step_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("workflow_steps.id"), nullable=True, index=True)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    diagnostic_finding_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("diagnostic_findings.id"), nullable=True, index=True
    )
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    problem: Mapped[str] = mapped_column(Text, nullable=False)
    business_impact: Mapped[str] = mapped_column(Text, nullable=False, default="")
    affected_stakeholders: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    root_cause_hypothesis: Mapped[str] = mapped_column(Text, nullable=False, default="")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.3)
    confidence_basis: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_limitations: Mapped[str] = mapped_column(Text, nullable=False, default="")
    validation_method: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dependencies: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    #: Deterministic prioritisation inputs; model proposals live in metadata.
    impact: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    urgency: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    frequency_scale: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    effort: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    time_to_validate_days: Mapped[int] = mapped_column(Integer, nullable=False, default=14)
    priority_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    priority_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="proposed")
    evidence_ids: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class WorkflowImprovement(Base, TimestampMixin):
    __tablename__ = "workflow_improvements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workflow_findings.id"), nullable=False, index=True
    )
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    improvement_type: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    expected_benefit: Mapped[str] = mapped_column(Text, nullable=False, default="")
    benefit_basis: Mapped[str] = mapped_column(String(20), nullable=False, default="hypothesis")
    required_tools: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    dependencies: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    risks: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    effort: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    automation_opportunity: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    success_measure: Mapped[str] = mapped_column(Text, nullable=False, default="")
