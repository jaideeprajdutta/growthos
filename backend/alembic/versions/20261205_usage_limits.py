"""Add usage_records for persistent rolling-window limits.

Forward-only: creates one append-only metering table with the indexes used by
the 24-hour limit queries. Guarded so a database repaired by hand still
upgrades safely.

Revision ID: 20261205_usage_limits
Revises: 20261204_fix_report_links
"""

import sqlalchemy as sa
from alembic import op

revision = "20261205_usage_limits"
down_revision = "20261204_fix_report_links"
branch_labels = None
depends_on = None

TABLE = "usage_records"
INDEXES = (
    ("ix_usage_records_workspace_id", ["workspace_id"]),
    ("ix_usage_records_user_id", ["user_id"]),
    ("ix_usage_records_operation", ["operation"]),
    ("ix_usage_records_research_run_id", ["research_run_id"]),
    ("ix_usage_records_created_at", ["created_at"]),
    ("ix_usage_records_workspace_operation_created", ["workspace_id", "operation", "created_at"]),
    ("ix_usage_records_user_operation_created", ["user_id", "operation", "created_at"]),
)


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_index(table: str, name: str) -> bool:
    return any(item["name"] == name for item in _inspector().get_indexes(table))


def upgrade() -> None:
    if not _has_table(TABLE):
        op.create_table(
            TABLE,
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("workspace_id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.String(length=36), nullable=True),
            sa.Column("operation", sa.String(length=50), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("research_run_id", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.ForeignKeyConstraint(["research_run_id"], ["research_runs.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
    for name, columns in INDEXES:
        if not _has_index(TABLE, name):
            op.create_index(name, TABLE, columns, unique=False)


def downgrade() -> None:
    if _has_table(TABLE):
        op.drop_table(TABLE)
