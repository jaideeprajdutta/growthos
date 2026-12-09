"""Stage 5: execution tasks, dependencies and immutable activity history.

Guarded and forward-only: existing Stage 1-4 tables and data are untouched.
Execution actions and experiment tasks remain in place; this adds the
human-controlled delivery layer.

Revision ID: 20261212_stage5_execution_tasks
Revises: 20261211_stage4_workflow_audits
"""

import sqlalchemy as sa
from alembic import op

revision = "20261212_stage5_execution_tasks"
down_revision = "20261211_stage4_workflow_audits"
branch_labels = None
depends_on = None

INDEXES = {
    "execution_tasks": (
        ("ix_execution_tasks_company_id", "company_id"),
        ("ix_execution_tasks_owner_user_id", "owner_user_id"),
        ("ix_execution_tasks_status", "status"),
        ("ix_execution_tasks_due_date", "due_date"),
        ("ix_execution_tasks_source_type", "source_type"),
        ("ix_execution_tasks_source_id", "source_id"),
        ("ix_execution_tasks_source_key", "source_key"),
    ),
    "execution_task_dependencies": (
        ("ix_execution_task_dependencies_company_id", "company_id"),
        ("ix_execution_task_dependencies_task_id", "task_id"),
        ("ix_execution_task_dependencies_depends_on_task_id", "depends_on_task_id"),
    ),
    "execution_task_activities": (
        ("ix_execution_task_activities_company_id", "company_id"),
        ("ix_execution_task_activities_task_id", "task_id"),
        ("ix_execution_task_activities_created_at", "created_at"),
    ),
}


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_index(table: str, index: str) -> bool:
    return any(item["name"] == index for item in _inspector().get_indexes(table))


def upgrade() -> None:
    if not _has_table("execution_tasks"):
        op.create_table(
            "execution_tasks",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("objective", sa.Text(), nullable=False),
            sa.Column("expected_deliverable", sa.Text(), nullable=False),
            sa.Column("owner_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("owner_name", sa.String(length=255), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False),
            sa.Column("priority", sa.Integer(), nullable=False),
            sa.Column("priority_rationale", sa.Text(), nullable=False),
            sa.Column("start_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("estimated_effort_hours", sa.Float(), nullable=True),
            sa.Column("actual_effort_hours", sa.Float(), nullable=True),
            sa.Column("acceptance_criteria", sa.Text(), nullable=False),
            sa.Column("progress_percent", sa.Integer(), nullable=False),
            sa.Column("blocker_reason", sa.Text(), nullable=False),
            sa.Column("completion_notes", sa.Text(), nullable=False),
            sa.Column("evidence_json", sa.JSON(), nullable=True),
            sa.Column("source_type", sa.String(length=30), nullable=False),
            sa.Column("source_id", sa.String(length=36), nullable=True),
            sa.Column("source_label", sa.String(length=300), nullable=False),
            sa.Column("source_context", sa.JSON(), nullable=True),
            sa.Column("source_key", sa.String(length=64), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("created_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_by_name", sa.String(length=255), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    if not _has_table("execution_task_dependencies"):
        op.create_table(
            "execution_task_dependencies",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("execution_tasks.id"), nullable=False),
            sa.Column(
                "depends_on_task_id", sa.String(length=36), sa.ForeignKey("execution_tasks.id"), nullable=False
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("task_id", "depends_on_task_id", name="uq_execution_dependency"),
        )
    if not _has_table("execution_task_activities"):
        op.create_table(
            "execution_task_activities",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("company_id", sa.String(length=36), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("execution_tasks.id"), nullable=False),
            sa.Column("actor_user_id", sa.String(length=36), nullable=True),
            sa.Column("actor_name", sa.String(length=255), nullable=False),
            sa.Column("kind", sa.String(length=40), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    for table, indexes in INDEXES.items():
        for index, column in indexes:
            if _has_table(table) and not _has_index(table, index):
                op.create_index(index, table, [column])


def downgrade() -> None:
    for table in ("execution_task_activities", "execution_task_dependencies", "execution_tasks"):
        if not _has_table(table):
            continue
        for index, _column in reversed(INDEXES[table]):
            if _has_index(table, index):
                op.drop_index(index, table_name=table)
        op.drop_table(table)
