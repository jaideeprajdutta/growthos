"""Intelligence report quality: research gaps and finding metadata.

Two nullable JSON columns. Existing reports/findings remain valid and are
returned unchanged (the API defaults the new fields).

Revision ID: 20261214_intelligence_quality
Revises: 20261213_stage6_analytics
"""

import sqlalchemy as sa
from alembic import op

revision = "20261214_intelligence_quality"
down_revision = "20261213_stage6_analytics"
branch_labels = None
depends_on = None

CHANGES = (
    ("intelligence_reports", "research_gaps"),
    ("intelligence_findings", "metadata_json"),
)


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(item["name"] == column for item in _inspector().get_columns(table))


def upgrade() -> None:
    for table, column in CHANGES:
        if _has_table(table) and not _has_column(table, column):
            op.add_column(table, sa.Column(column, sa.JSON(), nullable=True))


def downgrade() -> None:
    for table, column in reversed(CHANGES):
        if _has_table(table) and _has_column(table, column):
            op.drop_column(table, column)
