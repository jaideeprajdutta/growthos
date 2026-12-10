"""Research durability: page provenance/link metadata and run/url uniqueness.

Adds nullable ``agent_key`` and ``links_json`` to ``research_pages`` so a resumed
run can rebuild its dependency graph from PostgreSQL, then deduplicates any
legacy ``(run_id, url)`` page rows (merging the richest values into one keeper)
before adding a unique index.

Revision ID: 20261215_research_durability
Revises: 20261214_intelligence_quality
"""

import sqlalchemy as sa
from alembic import op

revision = "20261215_research_durability"
down_revision = "20261214_intelligence_quality"
branch_labels = None
depends_on = None

UNIQUE_INDEX = "uq_research_pages_run_url"


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(item["name"] == column for item in _inspector().get_columns(table))


def _has_index(table: str, index: str) -> bool:
    return any(item["name"] == index for item in _inspector().get_indexes(table))


def _deduplicate_pages(bind) -> int:
    """Merge duplicate (run_id, url) rows into the richest row; return removed count."""
    groups = bind.execute(
        sa.text(
            "SELECT run_id, url FROM research_pages "
            "GROUP BY run_id, url HAVING COUNT(*) > 1"
        )
    ).fetchall()
    removed = 0
    for run_id, url in groups:
        rows = bind.execute(
            sa.text(
                "SELECT id, status, status_detail, title, extracted_text, word_count, "
                "extracted_at, duration_ms, agent_key, created_at "
                "FROM research_pages WHERE run_id = :run_id AND url = :url"
            ),
            {"run_id": run_id, "url": url},
        ).mappings().all()
        if len(rows) < 2:
            continue

        def richness(row):
            return (
                1 if row["status"] == "scanned" else 0,
                row["word_count"] or 0,
                len(row["extracted_text"] or ""),
                row["extracted_at"] or "",
                row["created_at"] or "",
            )

        keeper = max(rows, key=richness)
        others = [row for row in rows if row["id"] != keeper["id"]]
        richest_text = max((row["extracted_text"] or "" for row in rows), key=len)
        word_count = max((row["word_count"] or 0 for row in rows), default=0)
        title = keeper["title"] or next((row["title"] for row in rows if row["title"]), None)
        status_detail = keeper["status_detail"] or next(
            (row["status_detail"] for row in rows if row["status_detail"]), None
        )
        agent_key = keeper["agent_key"] or next((row["agent_key"] for row in rows if row["agent_key"]), None)
        extracted_at = max((row["extracted_at"] for row in rows if row["extracted_at"]), default=None) or None
        duration_ms = max((row["duration_ms"] or 0 for row in rows), default=0) or None
        status = "scanned" if any(row["status"] == "scanned" for row in rows) else keeper["status"]

        bind.execute(
            sa.text(
                "UPDATE research_pages SET status = :status, status_detail = :status_detail, "
                "title = :title, extracted_text = :extracted_text, word_count = :word_count, "
                "extracted_at = :extracted_at, duration_ms = :duration_ms, agent_key = :agent_key "
                "WHERE id = :id"
            ),
            {
                "status": status,
                "status_detail": status_detail,
                "title": title,
                "extracted_text": richest_text or None,
                "word_count": word_count,
                "extracted_at": extracted_at,
                "duration_ms": duration_ms,
                "agent_key": agent_key,
                "id": keeper["id"],
            },
        )
        for row in others:
            bind.execute(sa.text("DELETE FROM research_pages WHERE id = :id"), {"id": row["id"]})
            removed += 1
    return removed


def upgrade() -> None:
    if _has_table("research_pages"):
        if not _has_column("research_pages", "agent_key"):
            op.add_column("research_pages", sa.Column("agent_key", sa.String(length=50), nullable=True))
        if not _has_column("research_pages", "links_json"):
            op.add_column("research_pages", sa.Column("links_json", sa.JSON(), nullable=True))
        _deduplicate_pages(op.get_bind())
        if not _has_index("research_pages", UNIQUE_INDEX):
            op.create_index(UNIQUE_INDEX, "research_pages", ["run_id", "url"], unique=True)


def downgrade() -> None:
    if not _has_table("research_pages"):
        return
    if _has_index("research_pages", UNIQUE_INDEX):
        op.drop_index(UNIQUE_INDEX, table_name="research_pages")
    for column in ("links_json", "agent_key"):
        if _has_column("research_pages", column):
            op.drop_column("research_pages", column)
