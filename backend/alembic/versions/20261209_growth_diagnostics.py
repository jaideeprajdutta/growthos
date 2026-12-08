"""Persist the Stage 2 growth assessment and structured diagnosis attributes.

Two nullable columns: the founder-facing overall assessment on
``diagnostic_runs`` and structured per-finding attributes (impact, urgency,
effort, priority, evidence basis, missing information) on
``diagnostic_findings``. Existing rows remain valid and no data is rewritten.

Revision ID: 20261209_growth_diagnostics
Revises: 20261208_evidence_uniqueness
"""

import sqlalchemy as sa
from alembic import op

revision = "20261209_growth_diagnostics"
down_revision = "20261208_evidence_uniqueness"
branch_labels = None
depends_on = None

CHANGES = (
    ("diagnostic_runs", "summary", sa.Text()),
    ("diagnostic_findings", "metadata_json", sa.JSON()),
)


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(item["name"] == column for item in _inspector().get_columns(table))


def upgrade() -> None:
    for table, column, column_type in CHANGES:
        if _has_table(table) and not _has_column(table, column):
            op.add_column(table, sa.Column(column, column_type, nullable=True))


def downgrade() -> None:
    for table, column, _column_type in reversed(CHANGES):
        if _has_table(table) and _has_column(table, column):
            op.drop_column(table, column)
