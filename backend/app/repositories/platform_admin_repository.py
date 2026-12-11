"""Platform administrator grants - trusted, UUID-based, server-side.

The only source of admin truth is an active row in ``platform_admins`` keyed to
the authenticated ``users.id``. Grants are never inferred from emails, request
parameters, headers or frontend flags.
"""

from __future__ import annotations

import threading
import zlib
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import DomainValidationError, DuplicateError, NotFoundError
from app.models import PlatformAdmin, PlatformAdminBootstrap, User, utc_now

BOOTSTRAP_ID = "initial"
BOOTSTRAP_REASON = "Initial platform administrator bootstrap"
_ADVISORY_KEY = zlib.crc32(b"growthos:platform-admins") & 0x7FFFFFFF
_LOCAL_LOCK = threading.Lock()


@contextmanager
def _serialized(db: Session):
    """Serialize grant changes; PostgreSQL uses a transaction advisory lock."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _ADVISORY_KEY})
        yield
        return
    with _LOCAL_LOCK:
        yield


def canonical_user_id(user_id: str) -> str:
    """Validate and normalise an explicitly supplied user UUID."""
    try:
        return str(UUID(str(user_id).strip()))
    except (ValueError, AttributeError, TypeError) as exc:
        raise DomainValidationError("A valid user UUID is required.") from exc


def _require_active_user(db: Session, user_id: str) -> User:
    canonical = canonical_user_id(user_id)
    user = db.execute(
        select(User).where(User.id == canonical, User.is_active.is_(True))
    ).scalar_one_or_none()
    if user is None:
        raise DomainValidationError("The supplied UUID does not belong to an active GrowthOS user.")
    return user


def active_grant(db: Session, user_id: str) -> PlatformAdmin | None:
    return db.execute(
        select(PlatformAdmin)
        .where(PlatformAdmin.user_id == user_id, PlatformAdmin.revoked_at.is_(None))
        .order_by(PlatformAdmin.granted_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def is_platform_admin(db: Session, user_id: str | None) -> bool:
    if not user_id:
        return False
    return db.execute(
        select(PlatformAdmin.id)
        .where(PlatformAdmin.user_id == user_id, PlatformAdmin.revoked_at.is_(None))
        .limit(1)
    ).scalar_one_or_none() is not None


def active_admin_count(db: Session) -> int:
    return int(
        db.execute(
            select(func.count(PlatformAdmin.id)).where(PlatformAdmin.revoked_at.is_(None))
        ).scalar_one()
        or 0
    )


def bootstrap_platform_admin(db: Session, user_id: str) -> PlatformAdmin:
    """Grant the very first platform admin exactly once.

    The singleton marker and the grant commit together. A repeated attempt -
    even after the grant is revoked - is rejected.
    """
    with _serialized(db):
        if db.get(PlatformAdminBootstrap, BOOTSTRAP_ID) is not None:
            raise DomainValidationError("The platform administrator bootstrap has already been completed.")
        user = _require_active_user(db, user_id)
        now = utc_now()
        db.add(PlatformAdminBootstrap(id=BOOTSTRAP_ID, user_id=user.id, completed_at=now))
        grant = PlatformAdmin(
            user_id=user.id,
            granted_at=now,
            granted_by_user_id=None,
            reason=BOOTSTRAP_REASON,
        )
        db.add(grant)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise DomainValidationError(
                "The platform administrator bootstrap has already been completed."
            ) from exc
        db.refresh(grant)
        return grant


def grant_platform_admin(
    db: Session, target_user_id: str, actor_user_id: str, reason: str = ""
) -> PlatformAdmin:
    """Grant admin to one explicit UUID; only an existing admin may do this."""
    with _serialized(db):
        actor = _require_active_user(db, actor_user_id)
        if not is_platform_admin(db, actor.id):
            raise DomainValidationError("Only an active platform administrator can grant admin access.")
        target = _require_active_user(db, target_user_id)
        if active_grant(db, target.id) is not None:
            raise DuplicateError("That user is already an active platform administrator.")
        grant = PlatformAdmin(
            user_id=target.id,
            granted_at=utc_now(),
            granted_by_user_id=actor.id,
            reason=(reason or "Platform administrator grant")[:200],
        )
        db.add(grant)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise DuplicateError("That user is already an active platform administrator.") from exc
        db.refresh(grant)
        return grant


def revoke_platform_admin(db: Session, target_user_id: str, actor_user_id: str) -> PlatformAdmin:
    """Revoke one active grant while preserving its audit row.

    The last active administrator cannot be revoked, so the platform cannot be
    locked out accidentally.
    """
    with _serialized(db):
        actor = _require_active_user(db, actor_user_id)
        if not is_platform_admin(db, actor.id):
            raise DomainValidationError("Only an active platform administrator can revoke admin access.")
        target = _require_active_user(db, target_user_id)
        grant = active_grant(db, target.id)
        if grant is None:
            raise NotFoundError("That user is not an active platform administrator.")
        if active_admin_count(db) <= 1:
            raise DomainValidationError("The last active platform administrator cannot be revoked.")
        grant.revoked_at = utc_now()
        grant.revoked_by_user_id = actor.id
        db.commit()
        db.refresh(grant)
        return grant


def list_platform_admins(db: Session, include_revoked: bool = False) -> list[PlatformAdmin]:
    query = select(PlatformAdmin)
    if not include_revoked:
        query = query.where(PlatformAdmin.revoked_at.is_(None))
    return list(
        db.execute(query.order_by(PlatformAdmin.granted_at.desc(), PlatformAdmin.id.desc()))
        .scalars()
        .all()
    )
