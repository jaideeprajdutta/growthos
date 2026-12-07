"""Guarantee one evidence row per research run and source URL.

Existing duplicates are preserved rather than deleted: the richest/newest row
keeps the canonical URL, and each duplicate is re-addressed with a
``#legacy-<id>`` suffix while its reliability metadata records the original URL
and the row it duplicates. Legacy/company-level evidence is untouched
(Evidence always belongs to a run).

Memory safety: only duplicate *group keys* and the rows of one group at a time
are read from the database, in bounded batches. No query loads the evidence
table into Python. Everything runs inside Alembic's transaction, so a failure
leaves the database unchanged and the migration is safe to retry.

Revision ID: 20261208_evidence_uniqueness
Revises: 20261207_research_run_ownership
"""

import sqlalchemy as sa
from alembic import op

revision = "20261208_evidence_uniqueness"
down_revision = "20261207_research_run_ownership"
branch_labels = None
depends_on = None

TABLE = "evidence"
INDEX = "uq_evidence_run_source"
MAX_SOURCE_URL = 2048
GROUP_BATCH = 100
DUPLICATE_BATCH = 100


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_index(table: str, name: str) -> bool:
    return any(item["name"] == name for item in _inspector().get_indexes(table))


def _next_group_keys(
    bind, evidence: sa.Table, last: tuple[str, str] | None
) -> list[tuple[str, str]]:
    """One bounded page of (run_id, source_url) keys that still have duplicates."""
    query = (
        sa.select(evidence.c.run_id, evidence.c.source_url)
        .group_by(evidence.c.run_id, evidence.c.source_url)
        .having(sa.func.count() > 1)
        .order_by(evidence.c.run_id, evidence.c.source_url)
        .limit(GROUP_BATCH)
    )
    if last is not None:
        run_id, source_url = last
        query = query.where(
            sa.or_(
                evidence.c.run_id > run_id,
                sa.and_(evidence.c.run_id == run_id, evidence.c.source_url > source_url),
            )
        )
    return [(row[0], row[1]) for row in bind.execute(query)]


def _keeper_id(bind, evidence: sa.Table, run_id: str, source_url: str) -> str:
    """Richest row first, then newest, then highest id (the existing policy)."""
    return bind.execute(
        sa.select(evidence.c.id)
        .where(evidence.c.run_id == run_id, evidence.c.source_url == source_url)
        .order_by(
            sa.case((evidence.c.supporting_excerpt.is_not(None), 0), else_=1),
            # Portable NULLS LAST: SQLite versions before 3.30 lack the clause.
            sa.case((evidence.c.collected_at.is_(None), 1), else_=0),
            evidence.c.collected_at.desc(),
            evidence.c.id.desc(),
        )
        .limit(1)
    ).scalar_one()


def _duplicate_ids(
    bind,
    evidence: sa.Table,
    run_id: str,
    source_url: str,
    keeper_id: str,
    after: str | None,
) -> list[str]:
    query = (
        sa.select(evidence.c.id)
        .where(
            evidence.c.run_id == run_id,
            evidence.c.source_url == source_url,
            evidence.c.id != keeper_id,
        )
        .order_by(evidence.c.id)
        .limit(DUPLICATE_BATCH)
    )
    if after is not None:
        query = query.where(evidence.c.id > after)
    return list(bind.execute(query).scalars())


def _candidate_url(bind, evidence: sa.Table, run_id: str, base: str, row_id: str) -> str:
    """Deterministic, length-safe URL that does not collide with existing rows."""
    suffix = f"#legacy-{row_id}"
    stem = base[: max(1, MAX_SOURCE_URL - len(suffix))]
    candidate = stem + suffix
    counter = 1
    while bind.execute(
        sa.select(evidence.c.id)
        .where(evidence.c.run_id == run_id, evidence.c.source_url == candidate)
        .limit(1)
    ).first() is not None:
        extra = f"-{counter}"
        candidate = stem[: max(1, MAX_SOURCE_URL - len(suffix) - len(extra))] + suffix + extra
        counter += 1
    return candidate


def _dedupe_group(bind, evidence: sa.Table, run_id: str, source_url: str) -> None:
    """Re-address one group's duplicates in bounded pages; keep every row."""
    keeper_id = _keeper_id(bind, evidence, run_id, source_url)
    after: str | None = None
    while True:
        ids = _duplicate_ids(bind, evidence, run_id, source_url, keeper_id, after)
        if not ids:
            return
        rows = bind.execute(
            sa.select(evidence.c.id, evidence.c.reliability_json).where(evidence.c.id.in_(ids))
        ).all()
        for row in rows:
            reliability = row.reliability_json
            if not isinstance(reliability, dict):
                reliability = {"legacyReliability": reliability} if reliability else {}
            reliability = dict(reliability)
            reliability["deduplicatedFrom"] = source_url
            reliability["duplicateOf"] = keeper_id
            candidate = _candidate_url(bind, evidence, run_id, source_url, row.id)
            bind.execute(
                sa.update(evidence)
                .where(evidence.c.id == row.id)
                .values(source_url=candidate, reliability_json=reliability)
            )
        after = ids[-1]


def upgrade() -> None:
    if not _has_table(TABLE):
        return
    bind = op.get_bind()
    metadata = sa.MetaData()
    evidence = sa.Table(TABLE, metadata, autoload_with=bind)

    last: tuple[str, str] | None = None
    while True:
        groups = _next_group_keys(bind, evidence, last)
        if not groups:
            break
        for run_id, source_url in groups:
            _dedupe_group(bind, evidence, run_id, source_url)
        last = groups[-1]

    if not _has_index(TABLE, INDEX):
        op.create_index(INDEX, TABLE, ["run_id", "source_url"], unique=True)


def downgrade() -> None:
    if _has_table(TABLE) and _has_index(TABLE, INDEX):
        op.drop_index(INDEX, table_name=TABLE)
    # Re-addressed duplicate URLs and their metadata are intentionally kept:
    # they still identify the original source in reliability_json.
