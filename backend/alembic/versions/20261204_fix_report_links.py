"""Repair historical intelligence finding attribution.

Before report scoping was added, a report and its findings were written in the
same flush. SQLAlchemy could insert the findings before the report, so the
migration that added ``report_id`` attributed each generation's findings to the
*previous* report and left the first generation unattached.

This one-time repair re-links every finding to the report generated closest in
time for the same company (findings are created within seconds of their own
report), then recomputes ``findings_count`` from the actual links. It only
rewrites attribution metadata; finding text and report text are untouched.
Guarded so databases without the tables are skipped.

Revision ID: 20261204_fix_report_links
Revises: 20261203_finding_report_ids
"""

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "20261204_fix_report_links"
down_revision = "20261203_finding_report_ids"
branch_labels = None
depends_on = None

FINDINGS = "intelligence_findings"
REPORTS = "intelligence_reports"


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(item["name"] == column for item in _inspector().get_columns(table))


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def upgrade() -> None:
    if not _has_table(FINDINGS) or not _has_table(REPORTS):
        return
    if not _has_column(FINDINGS, "report_id") or not _has_column(REPORTS, "findings_count"):
        return

    bind = op.get_bind()
    metadata = sa.MetaData()
    findings = sa.Table(FINDINGS, metadata, autoload_with=bind)
    reports = sa.Table(REPORTS, metadata, autoload_with=bind)

    reports_by_company: dict[str, list[tuple[str, datetime]]] = {}
    for report_id, company_id, generated_at in bind.execute(
        sa.select(reports.c.id, reports.c.company_id, reports.c.generated_at)
    ):
        generated = _as_utc(generated_at)
        if generated is None:
            continue
        reports_by_company.setdefault(company_id, []).append((report_id, generated))

    updates: list[dict] = []
    for finding_id, company_id, report_id, created_at in bind.execute(
        sa.select(findings.c.id, findings.c.company_id, findings.c.report_id, findings.c.created_at)
    ):
        created = _as_utc(created_at)
        candidates = reports_by_company.get(company_id)
        if created is None or not candidates:
            continue
        nearest_id = min(
            candidates,
            key=lambda item: (abs((item[1] - created).total_seconds()), item[1]),
        )[0]
        if nearest_id != report_id:
            updates.append({"finding_id": finding_id, "report_id": nearest_id})

    for update in updates:
        bind.execute(
            sa.update(findings)
            .where(findings.c.id == update["finding_id"])
            .values(report_id=update["report_id"])
        )

    linked_count = (
        sa.select(sa.func.count())
        .where(findings.c.report_id == reports.c.id)
        .scalar_subquery()
    )
    bind.execute(sa.update(reports).values(findings_count=linked_count))


def downgrade() -> None:
    """Attribution repair is not reversible; report text and findings are intact."""
    return
