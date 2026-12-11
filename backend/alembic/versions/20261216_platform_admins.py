"""UUID-based platform administrators and the one-time bootstrap marker.

Global platform-admin grants are stored separately from workspace membership.
No email allowlist is used. Existing data is untouched.

Revision ID: 20261216_platform_admins
Revises: 20261215_research_durability
"""

import sqlalchemy as sa
from alembic import op

revision = "20261216_platform_admins"
down_revision = "20261215_research_durability"
branch_labels = None
depends_on = None

INDEXES = {
    "platform_admins": (
        ("ix_platform_admins_user_id", "user_id", False),
        ("ix_platform_admins_revoked_at", "revoked_at", False),
        (
            "uq_platform_admins_active_user",
            "user_id",
            True,
        ),
    ),
}


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _has_index(table: str, index: str) -> bool:
    return any(item["name"] == index for item in _inspector().get_indexes(table))


def upgrade() -> None:
    if not _has_table("platform_admins"):
        op.create_table(
            "platform_admins",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "granted_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True
            ),
            sa.Column("reason", sa.String(length=200), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "revoked_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True
            ),
        )
    if not _has_table("platform_admin_bootstrap"):
        op.create_table(
            "platform_admin_bootstrap",
            sa.Column("id", sa.String(length=20), primary_key=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        )
    if _has_table("platform_admins"):
        for index, column, unique in INDEXES["platform_admins"]:
            if _has_index("platform_admins", index):
                continue
            if unique:
                op.create_index(
                    index,
                    "platform_admins",
                    [column],
                    unique=True,
                    postgresql_where=sa.text("revoked_at IS NULL"),
                    sqlite_where=sa.text("revoked_at IS NULL"),
                )
            else:
                op.create_index(index, "platform_admins", [column])


def downgrade() -> None:
    if _has_table("platform_admins"):
        for index, _column, _unique in reversed(INDEXES["platform_admins"]):
            if _has_index("platform_admins", index):
                op.drop_index(index, table_name="platform_admins")
        op.drop_table("platform_admins")
    if _has_table("platform_admin_bootstrap"):
        op.drop_table("platform_admin_bootstrap")
