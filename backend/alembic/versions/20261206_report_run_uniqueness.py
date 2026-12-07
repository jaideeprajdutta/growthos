"""Guarantee one intelligence report per research run.

Existing databases may already hold several reports for one run (force
refreshes and historical races). The newest report keeps the run link; older
duplicates keep their rows, findings and company attribution but get
``run_id = NULL`` so they remain readable as legacy company-level reports.
Nothing is deleted.

The plain ``run_id`` index is replaced by a unique one. NULL run ids are not
compared, so legacy reports stay compatible.

Revision ID: 20261206_report_run_uniqueness
Revises: 20261205_usage_limits
"""

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "20261206_report_run_uniqueness"
down_revision = "20261205_usage_limits"
branch_labels = None
depends_on = None

REPORTS = "intelligence_reports"
UNIQUE_INDEX = "uq_intelligence_reports_run_id"
OLD_INDEX = "ix_intelligence_reports_run_id"


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(item["name"] == column for item in _inspector().get_columns(table))


def _has_index(table: str, name: str) -> bool:
    return any(item["name"] == name for item in _inspector().get_indexes(table))


def _timestamp(value: datetime | None) -> float:
    if value is None:
        return 0.0
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def upgrade() -> None:
    if not _has_table(REPORTS) or not _has_column(REPORTS, "run_id"):
        return
    bind = op.get_bind()
    metadata = sa.MetaData()
    reports = sa.Table(REPORTS, metadata, autoload_with=bind)

    rows = bind.execute(
        sa.select(reports.c.id, reports.c.run_id, reports.c.version, reports.c.generated_at).where(
            reports.c.run_id.is_not(None)
        )
    ).all()
    grouped: dict[str, list[tuple[int, float, str]]] = {}
    for report_id, run_id, version, generated_at in rows:
        grouped.setdefault(run_id, []).append((int(version or 0), _timestamp(generated_at), report_id))
    for entries in grouped.values():
        if len(entries) < 2:
            continue
        entries.sort(reverse=True)  # newest version, then newest report
        for _version, _generated, duplicate_id in entries[1:]:
            bind.execute(sa.update(reports).where(reports.c.id == duplicate_id).values(run_id=None))

    if _has_index(REPORTS, OLD_INDEX):
        op.drop_index(OLD_INDEX, table_name=REPORTS)
    if not _has_index(REPORTS, UNIQUE_INDEX):
        op.create_index(UNIQUE_INDEX, REPORTS, ["run_id"], unique=True)


def downgrade() -> None:
    if not _has_table(REPORTS):
        return
    if _has_index(REPORTS, UNIQUE_INDEX):
        op.drop_index(UNIQUE_INDEX, table_name=REPORTS)
    if not _has_index(REPORTS, OLD_INDEX):
        op.create_index(OLD_INDEX, REPORTS, ["run_id"], unique=False)
