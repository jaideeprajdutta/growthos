"""Scope intelligence findings to the report that produced them.

Adds ``intelligence_findings.report_id`` so every report returns exactly the
findings generated with it. Historical findings are backfilled to the most
recent report for the same company that existed when the finding was created;
rows that cannot be matched are left null rather than guessed. Every step is
guarded so a hand-repaired database still upgrades safely.

Revision ID: 20261203_intelligence_finding_report_ids
Revises: 20261202_phase5_product_feedback
"""

import sqlalchemy as sa
from alembic import op

revision = "20261203_intelligence_finding_report_ids"
down_revision = "20261202_phase5_product_feedback"
branch_labels = None
depends_on = None

TABLE = "intelligence_findings"
COLUMN = "report_id"
INDEX = "ix_intelligence_findings_report_id"
FK_NAME = "fk_intelligence_findings_report_id"

BACKFILL_SQL = """
UPDATE intelligence_findings
SET report_id = (
    SELECT intelligence_reports.id
    FROM intelligence_reports
    WHERE intelligence_reports.company_id = intelligence_findings.company_id
      AND intelligence_reports.generated_at <= intelligence_findings.created_at
    ORDER BY intelligence_reports.generated_at DESC, intelligence_reports.id DESC
    LIMIT 1
)
WHERE report_id IS NULL
"""


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(item["name"] == column for item in _inspector().get_columns(table))


def _has_index(table: str, name: str) -> bool:
    return any(item["name"] == name for item in _inspector().get_indexes(table))


def _report_fk() -> dict | None:
    if not _has_table(TABLE):
        return None
    for fk in _inspector().get_foreign_keys(TABLE):
        if fk.get("constrained_columns") == [COLUMN]:
            return fk
    return None


def upgrade() -> None:
    if not _has_table(TABLE) or not _has_table("intelligence_reports"):
        return

    if not _has_column(TABLE, COLUMN):
        with op.batch_alter_table(TABLE) as batch:
            batch.add_column(sa.Column(COLUMN, sa.String(length=36), nullable=True))

    if _report_fk() is None:
        with op.batch_alter_table(TABLE) as batch:
            batch.create_foreign_key(FK_NAME, "intelligence_reports", [COLUMN], ["id"])

    if not _has_index(TABLE, INDEX):
        op.create_index(INDEX, TABLE, [COLUMN], unique=False)

    # Backfill only actual, matchable history. Unmatched findings stay null.
    op.execute(sa.text(BACKFILL_SQL))


def downgrade() -> None:
    """Rollback for local development only; production uses forward-only upgrades."""
    if not _has_table(TABLE):
        return

    if _has_index(TABLE, INDEX):
        op.drop_index(INDEX, table_name=TABLE)

    fk = _report_fk()
    if fk is not None or _has_column(TABLE, COLUMN):
        with op.batch_alter_table(TABLE) as batch:
            if fk is not None:
                batch.drop_constraint(fk.get("name") or FK_NAME, type_="foreignkey")
            if _has_column(TABLE, COLUMN):
                batch.drop_column(COLUMN)
