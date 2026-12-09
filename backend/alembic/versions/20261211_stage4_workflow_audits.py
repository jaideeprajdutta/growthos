"""Stage 4: workflow audits, workflow maps, steps, findings and improvements.

Forward-only and guarded: every object is created only when the live schema
does not already have it, so a development database built from the models can
still run the migration. Existing Stage 1-3 tables and data are untouched.

Revision ID: 20261211_stage4_workflow_audits
Revises: 20261210_stage3_strategies
"""

import sqlalchemy as sa
from alembic import op

revision = "20261211_stage4_workflow_audits"
down_revision = "20261210_stage3_strategies"
branch_labels = None
depends_on = None

INDEXES = {
    "workflow_audits": (("ix_workflow_audits_company_id", "company_id"), ("ix_workflow_audits_generation_key", "generation_key")),
    "workflows": (("ix_workflows_audit_id", "audit_id"), ("ix_workflows_company_id", "company_id")),
    "workflow_steps": (("ix_workflow_steps_workflow_id", "workflow_id"), ("ix_workflow_steps_company_id", "company_id")),
    "workflow_findings": (
        ("ix_workflow_findings_audit_id", "audit_id"),
        ("ix_workflow_findings_workflow_id", "workflow_id"),
        ("ix_workflow_findings_step_id", "step_id"),
        ("ix_workflow_findings_company_id", "company_id"),
        ("ix_workflow_findings_diagnostic_finding_id", "diagnostic_finding_id"),
    ),
    "workflow_improvements": (
        ("ix_workflow_improvements_finding_id", "finding_id"),
        ("ix_workflow_improvements_company_id", "company_id"),
    ),
}


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_index(table: str, index: str) -> bool:
    return any(item["name"] == index for item in _inspector().get_indexes(table))


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    if not _has_table("workflow_audits"):
        op.create_table(
            "workflow_audits",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("status", sa.String(length=50), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("model", sa.String(length=100), nullable=True),
            sa.Column("ai_usage_json", sa.JSON(), nullable=True),
            sa.Column("input_summary", sa.Text(), nullable=True),
            sa.Column("generation_key", sa.String(length=64), nullable=True),
            sa.Column("source", sa.String(length=20), nullable=False),
            *_timestamps(),
        )
    if not _has_table("workflows"):
        op.create_table(
            "workflows",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("audit_id", sa.String(length=36), sa.ForeignKey("workflow_audits.id"), nullable=False),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("objective", sa.Text(), nullable=False),
            sa.Column("trigger", sa.Text(), nullable=False),
            sa.Column("expected_outcome", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("rationale", sa.Text(), nullable=False),
            sa.Column("evidence_ids", sa.JSON(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            *_timestamps(),
        )
    if not _has_table("workflow_steps"):
        op.create_table(
            "workflow_steps",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workflow_id", sa.String(length=36), sa.ForeignKey("workflows.id"), nullable=False),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("sequence", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("owner_role", sa.String(length=200), nullable=False),
            sa.Column("tools", sa.JSON(), nullable=True),
            sa.Column("inputs", sa.JSON(), nullable=True),
            sa.Column("outputs", sa.JSON(), nullable=True),
            sa.Column("handoff_to", sa.String(length=200), nullable=False),
            sa.Column("automation_level", sa.String(length=30), nullable=False),
            sa.Column("approval_point", sa.Boolean(), nullable=False),
            sa.Column("dependencies", sa.JSON(), nullable=True),
            sa.Column("bottleneck_notes", sa.Text(), nullable=False),
            sa.Column("evidence_ids", sa.JSON(), nullable=True),
            sa.Column("is_inferred", sa.Boolean(), nullable=False),
            *_timestamps(),
        )
    if not _has_table("workflow_findings"):
        op.create_table(
            "workflow_findings",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("audit_id", sa.String(length=36), sa.ForeignKey("workflow_audits.id"), nullable=False),
            sa.Column("workflow_id", sa.String(length=36), sa.ForeignKey("workflows.id"), nullable=False),
            sa.Column("step_id", sa.String(length=36), sa.ForeignKey("workflow_steps.id"), nullable=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column(
                "diagnostic_finding_id",
                sa.String(length=36),
                sa.ForeignKey("diagnostic_findings.id"),
                nullable=True,
            ),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("problem", sa.Text(), nullable=False),
            sa.Column("business_impact", sa.Text(), nullable=False),
            sa.Column("affected_stakeholders", sa.JSON(), nullable=True),
            sa.Column("root_cause_hypothesis", sa.Text(), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("confidence_basis", sa.Text(), nullable=False),
            sa.Column("evidence_limitations", sa.Text(), nullable=False),
            sa.Column("validation_method", sa.Text(), nullable=False),
            sa.Column("dependencies", sa.JSON(), nullable=True),
            sa.Column("impact", sa.Integer(), nullable=False),
            sa.Column("urgency", sa.Integer(), nullable=False),
            sa.Column("frequency_scale", sa.Integer(), nullable=False),
            sa.Column("effort", sa.Integer(), nullable=False),
            sa.Column("time_to_validate_days", sa.Integer(), nullable=False),
            sa.Column("priority_score", sa.Integer(), nullable=False),
            sa.Column("priority_breakdown", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(length=30), nullable=False),
            sa.Column("evidence_ids", sa.JSON(), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            *_timestamps(),
        )
    if not _has_table("workflow_improvements"):
        op.create_table(
            "workflow_improvements",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("finding_id", sa.String(length=36), sa.ForeignKey("workflow_findings.id"), nullable=False),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("improvement_type", sa.String(length=50), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("expected_benefit", sa.Text(), nullable=False),
            sa.Column("benefit_basis", sa.String(length=20), nullable=False),
            sa.Column("required_tools", sa.JSON(), nullable=True),
            sa.Column("dependencies", sa.JSON(), nullable=True),
            sa.Column("risks", sa.JSON(), nullable=True),
            sa.Column("effort", sa.Integer(), nullable=False),
            sa.Column("requires_approval", sa.Boolean(), nullable=False),
            sa.Column("automation_opportunity", sa.Boolean(), nullable=False),
            sa.Column("success_measure", sa.Text(), nullable=False),
            *_timestamps(),
        )

    for table, indexes in INDEXES.items():
        for index, column in indexes:
            if _has_table(table) and not _has_index(table, index):
                op.create_index(index, table, [column])


def downgrade() -> None:
    for table in reversed(list(INDEXES)):
        if not _has_table(table):
            continue
        for index, _column in reversed(INDEXES[table]):
            if _has_index(table, index):
                op.drop_index(index, table_name=table)
        op.drop_table(table)
