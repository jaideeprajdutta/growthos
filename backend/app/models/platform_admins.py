"""Platform administrator grants - global identity, separate from workspace roles.

A grant is a database row keyed to ``users.id``. Membership is never inferred
from an email address, a frontend flag or a workspace role. Grants are revoked
by setting ``revoked_at`` so the audit history is preserved.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, new_id, utc_now


class PlatformAdmin(Base):
    __tablename__ = "platform_admins"
    __table_args__ = (
        # At most one active grant per user; revoked rows remain as history.
        Index(
            "uq_platform_admins_active_user",
            "user_id",
            unique=True,
            sqlite_where=text("revoked_at IS NULL"),
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("ix_platform_admins_user_id", "user_id"),
        Index("ix_platform_admins_revoked_at", "revoked_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    granted_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True
    )
    reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True
    )


class PlatformAdminBootstrap(Base):
    """Singleton marker proving the one-time bootstrap already ran."""

    __tablename__ = "platform_admin_bootstrap"

    id: Mapped[str] = mapped_column(String(20), primary_key=True, default="initial")
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
