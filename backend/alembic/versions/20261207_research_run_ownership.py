"""Add worker ownership leases to research runs.

One process may execute a run at a time: ``worker_id`` identifies the process
and ``lease_expires_at`` is renewed by a heartbeat. Startup recovery only
touches runs without a live lease, so another process's healthy worker is
never paused.

Revision ID: 20261207_research_run_ownership
Revises: 20261206_report_run_uniqueness
"""

import sqlalchemy as sa
from alembic import op

revision = "20261207_research_run_ownership"
down_revision = "20261206_report_run_uniqueness"
branch_labels = None
depends_on = None

TABLE = "research_runs"
COLUMNS = (
    ("worker_id", sa.String(length=200)),
    ("lease_expires_at", sa.DateTime(timezone=True)),
)
INDEXES = (
    ("ix_research_runs_worker_id", ["worker_id"]),
    ("ix_research_runs_lease_expires_at", ["lease_expires_at"]),
)


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(item["name"] == column for item in _inspector().get_columns(table))


def _has_index(table: str, name: str) -> bool:
    return any(item["name"] == name for item in _inspector().get_indexes(table))


def upgrade() -> None:
    if not _has_table(TABLE):
        return
    for name, column_type in COLUMNS:
        if not _has_column(TABLE, name):
            op.add_column(TABLE, sa.Column(name, column_type, nullable=True))
    for name, columns in INDEXES:
        if not _has_index(TABLE, name):
            op.create_index(name, TABLE, columns, unique=False)


def downgrade() -> None:
    if not _has_table(TABLE):
        return
    for name, _columns in INDEXES:
        if _has_index(TABLE, name):
            op.drop_index(name, table_name=TABLE)
    for name, _column_type in COLUMNS:
        if _has_column(TABLE, name):
            op.drop_column(TABLE, name)
