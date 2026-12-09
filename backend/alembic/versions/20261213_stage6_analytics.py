"""Stage 6: company metrics, time-series observations and experiment outcomes.

Guarded and forward-only. Existing Stage 1-5 tables and production records are
untouched.

Revision ID: 20261213_stage6_metrics_analytics
Revises: 20261212_stage5_execution_tasks
"""

import sqlalchemy as sa
from alembic import op

revision = "20261213_stage6_analytics"
down_revision = "20261212_stage5_execution_tasks"
branch_labels = None
depends_on = None

INDEXES = {
    "metrics": (
        ("ix_metrics_company_id", "company_id"),
        ("ix_metrics_growth_objective_id", "growth_objective_id"),
        ("ix_metrics_experiment_id", "experiment_id"),
        ("ix_metrics_workflow_improvement_id", "workflow_improvement_id"),
        ("ix_metrics_owner_user_id", "owner_user_id"),
        ("ix_metrics_status", "status"),
    ),
    "metric_observations": (
        ("ix_metric_observations_metric_id", "metric_id"),
        ("ix_metric_observations_company_id", "company_id"),
        ("ix_metric_observations_period_start", "period_start"),
        ("ix_metric_observations_period_end", "period_end"),
        ("ix_metric_observations_superseded_by_id", "superseded_by_id"),
        ("ix_metric_observations_observation_key", "observation_key"),
    ),
    "experiment_outcomes": (
        ("ix_experiment_outcomes_company_id", "company_id"),
        ("ix_experiment_outcomes_experiment_id", "experiment_id"),
        ("ix_experiment_outcomes_outcome_key", "outcome_key"),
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
    if not _has_table("metrics"):
        op.create_table(
            "metrics",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("growth_objective_id", sa.String(length=36), sa.ForeignKey("growth_objectives.id"), nullable=True),
            sa.Column("experiment_id", sa.String(length=36), sa.ForeignKey("experiments.id"), nullable=True),
            sa.Column("workflow_improvement_id", sa.String(length=36), sa.ForeignKey("workflow_improvements.id"), nullable=True),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("unit", sa.String(length=50), nullable=False),
            sa.Column("direction", sa.String(length=20), nullable=False),
            sa.Column("definition", sa.Text(), nullable=False),
            sa.Column("frequency", sa.String(length=30), nullable=False),
            sa.Column("target_value", sa.Float(), nullable=True),
            sa.Column("baseline_value", sa.Float(), nullable=True),
            sa.Column("owner_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("owner_name", sa.String(length=255), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            *_timestamps(),
        )
    if not _has_table("metric_observations"):
        op.create_table(
            "metric_observations",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("metric_id", sa.String(length=36), sa.ForeignKey("metrics.id"), nullable=False),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
            sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
            sa.Column("value", sa.Float(), nullable=False),
            sa.Column("value_type", sa.String(length=20), nullable=False),
            sa.Column("source", sa.String(length=200), nullable=False),
            sa.Column("evidence_ref", sa.String(length=500), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("supersedes_id", sa.String(length=36), sa.ForeignKey("metric_observations.id"), nullable=True),
            sa.Column("superseded_by_id", sa.String(length=36), sa.ForeignKey("metric_observations.id"), nullable=True),
            sa.Column("observation_key", sa.String(length=64), nullable=False, unique=True),
            sa.Column("recorded_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("recorded_by_name", sa.String(length=255), nullable=False),
            sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
            *_timestamps(),
        )
    if not _has_table("experiment_outcomes"):
        op.create_table(
            "experiment_outcomes",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("experiment_id", sa.String(length=36), sa.ForeignKey("experiments.id"), nullable=False),
            sa.Column("outcome_key", sa.String(length=64), nullable=False, unique=True),
            sa.Column("classification", sa.String(length=20), nullable=False),
            sa.Column("primary_metric", sa.String(length=500), nullable=False),
            sa.Column("baseline_value", sa.Float(), nullable=True),
            sa.Column("target_value", sa.Float(), nullable=True),
            sa.Column("observed_value", sa.Float(), nullable=True),
            sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
            sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
            sa.Column("evidence_ids", sa.JSON(), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("limitations", sa.Text(), nullable=False),
            sa.Column("criteria_json", sa.JSON(), nullable=True),
            sa.Column("source_result_id", sa.String(length=36), sa.ForeignKey("experiment_results.id"), nullable=True),
            sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
            *_timestamps(),
        )

    for table, indexes in INDEXES.items():
        for index, column in indexes:
            if _has_table(table) and not _has_index(table, index):
                op.create_index(index, table, [column])


def downgrade() -> None:
    for table in ("experiment_outcomes", "metric_observations", "metrics"):
        if not _has_table(table):
            continue
        for index, _column in reversed(INDEXES[table]):
            if _has_index(table, index):
                op.drop_index(index, table_name=table)
        op.drop_table(table)
