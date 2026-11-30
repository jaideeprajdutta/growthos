"""Add first-party product analytics and customer feedback tables.

This is a forward-only Phase 5 schema addition. It creates two new tables and
adds optional research attribution columns; no existing rows are rewritten.
Every step is guarded so a database repaired by hand can still upgrade safely.

Revision ID: 20261202_phase5_product_feedback
Revises: 20261123_authentication
"""

import sqlalchemy as sa
from alembic import op

revision = "20261202_phase5_product_feedback"
down_revision = "20261123_authentication"
branch_labels = None
depends_on = None


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(item["name"] == column for item in _inspector().get_columns(table))


def _has_index(table: str, name: str) -> bool:
    return any(item["name"] == name for item in _inspector().get_indexes(table))


def upgrade() -> None:
    if not _has_table("product_events"):
        op.create_table(
            "product_events",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("workspace_id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.String(length=36), nullable=False),
            sa.Column("company_id", sa.String(length=36), nullable=True),
            sa.Column("event_type", sa.String(length=80), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("dedupe_key", sa.String(length=255), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("dedupe_key", name="uq_product_events_dedupe_key"),
        )
    for name, column in (
        ("ix_product_events_workspace_id", "workspace_id"),
        ("ix_product_events_user_id", "user_id"),
        ("ix_product_events_company_id", "company_id"),
        ("ix_product_events_event_type", "event_type"),
        ("ix_product_events_dedupe_key", "dedupe_key"),
    ):
        if not _has_index("product_events", name):
            op.create_index(name, "product_events", [column], unique=False)

    if not _has_table("feedback"):
        op.create_table(
            "feedback",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("workspace_id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.String(length=36), nullable=False),
            sa.Column("category", sa.String(length=20), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("context", sa.Text(), nullable=True),
            sa.Column("rating", sa.Integer(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
    for name, column in (
        ("ix_feedback_workspace_id", "workspace_id"),
        ("ix_feedback_user_id", "user_id"),
        ("ix_feedback_category", "category"),
        ("ix_feedback_status", "status"),
    ):
        if not _has_index("feedback", name):
            op.create_index(name, "feedback", [column], unique=False)

    if not _has_column("research_runs", "requested_by_user_id"):
        op.add_column("research_runs", sa.Column("requested_by_user_id", sa.String(length=36), nullable=True))
    if not _has_column("research_runs", "workspace_id"):
        op.add_column("research_runs", sa.Column("workspace_id", sa.String(length=36), nullable=True))
    if not _has_index("research_runs", "ix_research_runs_workspace_id"):
        op.create_index("ix_research_runs_workspace_id", "research_runs", ["workspace_id"], unique=False)


def downgrade() -> None:
    """Rollback for local development only; production uses forward-only upgrades."""
    if _has_index("research_runs", "ix_research_runs_workspace_id"):
        op.drop_index("ix_research_runs_workspace_id", table_name="research_runs")
    with op.batch_alter_table("research_runs") as batch:
        if _has_column("research_runs", "workspace_id"):
            batch.drop_column("workspace_id")
        if _has_column("research_runs", "requested_by_user_id"):
            batch.drop_column("requested_by_user_id")

    if _has_table("feedback"):
        op.drop_table("feedback")
    if _has_table("product_events"):
        op.drop_table("product_events")
