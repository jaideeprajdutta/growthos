"""Stage 3: growth strategies, version history and experiment design fields.

Forward-only and guarded: existing databases may already have some of these
objects (for example a development database created from the models), so every
step checks the live schema first. No existing row is rewritten.

Revision ID: 20261210_stage3_strategies
Revises: 20261209_growth_diagnostics
"""

import sqlalchemy as sa
from alembic import op

revision = "20261210_stage3_strategies"
down_revision = "20261209_growth_diagnostics"
branch_labels = None
depends_on = None

EXPERIMENT_CHANGES = (
    ("strategy_id", sa.String(length=36)),
    ("design_json", sa.JSON()),
    ("source", sa.String(length=20)),
    ("generation_key", sa.String(length=64)),
    ("priority_score", sa.Integer()),
)


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(item["name"] == column for item in _inspector().get_columns(table))


def _has_index(table: str, index: str) -> bool:
    return any(item["name"] == index for item in _inspector().get_indexes(table))


def upgrade() -> None:
    if not _has_table("growth_strategies"):
        op.create_table(
            "growth_strategies",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column(
                "diagnostic_finding_id",
                sa.String(length=36),
                sa.ForeignKey("diagnostic_findings.id"),
                nullable=True,
            ),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("objective", sa.Text(), nullable=False),
            sa.Column("target_segment", sa.Text(), nullable=False),
            sa.Column("growth_mechanism", sa.Text(), nullable=False),
            sa.Column("growth_lever", sa.String(length=100), nullable=False),
            sa.Column("supporting_diagnosis", sa.Text(), nullable=False),
            sa.Column("assumptions", sa.JSON(), nullable=True),
            sa.Column("dependencies", sa.JSON(), nullable=True),
            sa.Column("risks", sa.JSON(), nullable=True),
            sa.Column("expected_impact", sa.Text(), nullable=False),
            sa.Column("impact", sa.Integer(), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("urgency", sa.Integer(), nullable=False),
            sa.Column("effort", sa.Integer(), nullable=False),
            sa.Column("cost", sa.Integer(), nullable=False),
            sa.Column("time_to_learn_days", sa.Integer(), nullable=False),
            sa.Column("priority_score", sa.Integer(), nullable=False),
            sa.Column("priority_breakdown", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(length=50), nullable=False),
            sa.Column("source", sa.String(length=20), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("generation_key", sa.String(length=64), nullable=True),
            sa.Column("superseded_by", sa.String(length=36), nullable=True),
            sa.Column("evidence_ids", sa.JSON(), nullable=True),
            sa.Column("model", sa.String(length=100), nullable=True),
            sa.Column("ai_usage_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    for index, column in (
        ("ix_growth_strategies_company_id", "company_id"),
        ("ix_growth_strategies_diagnostic_finding_id", "diagnostic_finding_id"),
        ("ix_growth_strategies_generation_key", "generation_key"),
    ):
        if not _has_index("growth_strategies", index):
            op.create_index(index, "growth_strategies", [column])

    if not _has_table("strategy_versions"):
        op.create_table(
            "strategy_versions",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "strategy_id", sa.String(length=36), sa.ForeignKey("growth_strategies.id"), nullable=False
            ),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("snapshot", sa.JSON(), nullable=True),
            sa.Column("change_reason", sa.String(length=200), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    for index, column in (
        ("ix_strategy_versions_strategy_id", "strategy_id"),
        ("ix_strategy_versions_company_id", "company_id"),
    ):
        if not _has_index("strategy_versions", index):
            op.create_index(index, "strategy_versions", [column])

    if _has_table("experiments"):
        for column, column_type in EXPERIMENT_CHANGES:
            if not _has_column("experiments", column):
                op.add_column("experiments", sa.Column(column, column_type, nullable=True))
        # New column only: existing experiments predate Stage 3 and were all
        # recorded manually. No other value is inferred for them.
        if _has_column("experiments", "source"):
            op.execute("UPDATE experiments SET source = 'manual' WHERE source IS NULL")
        for index, column in (
            ("ix_experiments_strategy_id", "strategy_id"),
            ("ix_experiments_generation_key", "generation_key"),
        ):
            if not _has_index("experiments", index):
                op.create_index(index, "experiments", [column])


def downgrade() -> None:
    if _has_table("experiments"):
        for index in ("ix_experiments_generation_key", "ix_experiments_strategy_id"):
            if _has_index("experiments", index):
                op.drop_index(index, table_name="experiments")
        for column, _column_type in reversed(EXPERIMENT_CHANGES):
            if _has_column("experiments", column):
                op.drop_column("experiments", column)

    if _has_table("strategy_versions"):
        for index in ("ix_strategy_versions_company_id", "ix_strategy_versions_strategy_id"):
            if _has_index("strategy_versions", index):
                op.drop_index(index, table_name="strategy_versions")
        op.drop_table("strategy_versions")

    if _has_table("growth_strategies"):
        for index in (
            "ix_growth_strategies_generation_key",
            "ix_growth_strategies_diagnostic_finding_id",
            "ix_growth_strategies_company_id",
        ):
            if _has_index("growth_strategies", index):
                op.drop_index(index, table_name="growth_strategies")
        op.drop_table("growth_strategies")
