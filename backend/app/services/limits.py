"""Persistent rolling-window usage limits.

Every limit is counted from ``usage_records`` rows in the last 24 hours, so a
restart or a second Render process sees the same usage. Enforcement is
serialized per workspace/operation:

- PostgreSQL takes a transaction-scoped advisory lock, released on commit. Two
  processes cannot both pass the count-then-insert check.
- Tests on SQLite use a process-local lock; SQLite itself serializes writers,
  and production always runs PostgreSQL.

Research runs are counted once, when the run is created. Resuming a run does
not consume another research-run unit (it was already counted); it only
re-checks the concurrency ceiling. AI usage is counted once per logical
``AIService.generate_json`` call, not once per provider fallback attempt.
"""

import math
import threading
import zlib
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterator

from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import DuplicateError
from app.db import session as session_module
from app.models import ResearchRun, UsageRecord, User, utc_now
from app.repositories import platform_admin_repository

WINDOW = timedelta(hours=24)

OPERATION_RESEARCH_RUN = "research_run"
#: Audit-only operation for admin runs. It is deliberately excluded from the
#: rolling research counters so an admin's runs never consume another user's
#: workspace quota.
OPERATION_RESEARCH_RUN_ADMIN = "research_run_admin"
OPERATION_RESEARCH_RESUME = "research_resume"
OPERATION_AI_REQUEST = "ai_request"

_ACTIVE_RESEARCH_STATUSES = ("pending", "running")

# The per-user daily research cap is enforced again after Stage 1 validation.
# Usage is recorded, and the workspace, concurrency and AI-request limits are
# enforced independently.
ENFORCE_USER_RESEARCH_DAILY_CAP = True

# TEMPORARY (ongoing development/testing): the workspace-wide 10-runs/day cap
# is disabled until public release is announced. The per-user cap, concurrency
# ceiling and AI-request meter stay enforced. Restore to True before launch.
ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP = False


class LimitExceeded(Exception):
    """A rolling-window limit was hit; carries a user-safe message and retry hint."""

    def __init__(
        self,
        message: str,
        *,
        retry_after: int = 60,
        limit: int | None = None,
        operation: str | None = None,
        scope: str | None = None,
    ) -> None:
        super().__init__(message)
        self.retry_after = max(1, int(retry_after))
        self.limit = limit
        self.operation = operation
        self.scope = scope


@dataclass(frozen=True)
class UsageScope:
    """Request/background context used by the AI layer to meter requests."""

    workspace_id: str
    user_id: str | None = None


_usage_scope: ContextVar[UsageScope | None] = ContextVar("usage_scope", default=None)


@contextmanager
def usage_scope(workspace_id: str, user_id: str | None = None) -> Iterator[UsageScope]:
    """Meter AI calls made inside this block (same thread/context)."""
    scope = UsageScope(workspace_id=workspace_id, user_id=user_id)
    token = _usage_scope.set(scope)
    try:
        yield scope
    finally:
        _usage_scope.reset(token)


# -- locking -----------------------------------------------------------------

_local_locks: dict[str, threading.Lock] = {}
_local_locks_guard = threading.Lock()


def _local_lock(key: str) -> threading.Lock:
    with _local_locks_guard:
        return _local_locks.setdefault(key, threading.Lock())


def _advisory_key(key: str) -> int:
    # crc32 is stable across processes (unlike hash()).
    return zlib.crc32(key.encode("utf-8")) & 0x7FFFFFFF


@contextmanager
def _serialized(db: Session, key: str) -> Iterator[None]:
    """Hold a limit lock until the surrounding transaction ends.

    PostgreSQL uses a transaction-scoped advisory lock, so a second process
    blocks until this transaction commits or rolls back. SQLite (tests) uses a
    process lock released by the same transaction-end event, mirroring that
    behaviour for concurrent threads.
    """
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _advisory_key(key)})
        yield
        return

    lock = _local_lock(key)
    lock.acquire()
    released = False

    def _release(session: Session, transaction) -> None:
        # The listener stays registered (removing it mid-dispatch is unsafe);
        # the flag makes it a no-op after the outer transaction ends.
        nonlocal released
        if released or transaction.parent is not None:
            return
        released = True
        lock.release()

    event.listen(db, "after_transaction_end", _release)
    yield


# -- counting ----------------------------------------------------------------


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _window_start(now: datetime) -> datetime:
    return now - WINDOW


def _is_verified_admin(db: Session, workspace_id: str, user_id: str | None) -> bool:
    """True only for an active workspace member with an active UUID grant.

    Admin status is resolved from the persisted user record and the
    ``platform_admins`` table. No request parameter, frontend flag, email
    string or client-supplied role can influence it.
    """
    if not user_id:
        return False
    member_id = db.execute(
        select(User.id).where(
            User.id == user_id,
            User.workspace_id == workspace_id,
            User.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if member_id is None:
        return False
    return platform_admin_repository.is_platform_admin(db, member_id)


def _used(db: Session, column, value: str, operation: str, since: datetime) -> int:
    total = db.execute(
        select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
            column == value,
            UsageRecord.operation == operation,
            UsageRecord.created_at > since,
        )
    ).scalar_one()
    return int(total or 0)


def _retry_after(db: Session, column, value: str, operation: str, now: datetime) -> int:
    """Seconds until the oldest counted record leaves the rolling window."""
    oldest = db.execute(
        select(UsageRecord.created_at)
        .where(
            column == value,
            UsageRecord.operation == operation,
            UsageRecord.created_at > _window_start(now),
        )
        .order_by(UsageRecord.created_at)
        .limit(1)
    ).scalar_one_or_none()
    if oldest is None:
        return 60
    remaining = (_as_utc(oldest) + WINDOW - now).total_seconds()
    return max(1, math.ceil(remaining))


def _window_message(operation: str, limit: int, retry_after: int) -> str:
    label = {
        OPERATION_RESEARCH_RUN: "research runs",
        OPERATION_AI_REQUEST: "AI requests",
    }.get(operation, operation.replace("_", " "))
    minutes = max(1, math.ceil(retry_after / 60))
    return (
        f"Daily limit reached: {limit} {label} per workspace in a rolling 24-hour window. "
        f"Try again in about {minutes} minute{'s' if minutes != 1 else ''}."
    )


def _check_daily(
    db: Session,
    *,
    workspace_id: str,
    user_id: str | None,
    operation: str,
    workspace_limit: int | None,
    user_limit: int | None,
    quantity: int,
    now: datetime,
) -> None:
    since = _window_start(now)
    if workspace_limit is not None:
        used = _used(db, UsageRecord.workspace_id, workspace_id, operation, since)
        if used + quantity > workspace_limit:
            retry = _retry_after(db, UsageRecord.workspace_id, workspace_id, operation, now)
            raise LimitExceeded(
                _window_message(operation, workspace_limit, retry),
                retry_after=retry,
                limit=workspace_limit,
                operation=operation,
                scope="workspace",
            )
    if user_limit is not None and user_id:
        used_by_user = _used(db, UsageRecord.user_id, user_id, operation, since)
        if used_by_user + quantity > user_limit:
            retry = _retry_after(db, UsageRecord.user_id, user_id, operation, now)
            raise LimitExceeded(
                f"Daily limit reached: {user_limit} {operation.replace('_', ' ')} per user in a "
                f"rolling 24-hour window. Try again in about {max(1, math.ceil(retry / 60))} minutes.",
                retry_after=retry,
                limit=user_limit,
                operation=operation,
                scope="user",
            )


def _record(
    db: Session,
    *,
    workspace_id: str,
    user_id: str | None,
    operation: str,
    quantity: int = 1,
    research_run_id: str | None = None,
) -> UsageRecord:
    record = UsageRecord(
        workspace_id=workspace_id,
        user_id=user_id,
        operation=operation,
        quantity=quantity,
        research_run_id=research_run_id,
        created_at=utc_now(),
    )
    db.add(record)
    db.flush()
    return record


# -- public enforcement ------------------------------------------------------


def enforce_research_start(
    db: Session,
    *,
    workspace_id: str,
    user_id: str | None,
    research_run_id: str | None = None,
    company_id: str | None = None,
) -> UsageRecord:
    """Check daily + concurrency limits and record one research run.

    Must be called in the same transaction that creates the run so the
    advisory lock covers both. The run row is excluded from the concurrency
    count when ``research_run_id`` is supplied. When ``company_id`` is given,
    the one-active-run-per-company rule is re-checked under the same lock, so
    two processes cannot both create an active run for one company.

    Verified workspace admins are exempt from the rolling workspace/user
    run-count caps only. Concurrency, duplicate-run prevention, ownership and
    every other safeguard still apply. Their runs are recorded under an
    audit-only operation so they do not consume the shared workspace quota.
    """
    now = utc_now()
    with _serialized(db, f"{workspace_id}:research"):
        if company_id:
            duplicate = select(ResearchRun.id).where(
                ResearchRun.company_id == company_id,
                ResearchRun.status.in_(_ACTIVE_RESEARCH_STATUSES),
            )
            if research_run_id:
                duplicate = duplicate.where(ResearchRun.id != research_run_id)
            if db.execute(duplicate.limit(1)).scalar_one_or_none() is not None:
                raise DuplicateError("A research run is already in progress for this company.")
        is_admin = _is_verified_admin(db, workspace_id, user_id)
        if not is_admin:
            _check_daily(
                db,
                workspace_id=workspace_id,
                user_id=user_id,
                operation=OPERATION_RESEARCH_RUN,
                workspace_limit=(
                    settings.research_runs_per_workspace_per_day
                    if ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP
                    else None
                ),
                user_limit=(
                    settings.research_runs_per_user_per_day
                    if ENFORCE_USER_RESEARCH_DAILY_CAP
                    else None
                ),
                quantity=1,
                now=now,
            )
        query = select(func.count(ResearchRun.id)).where(
            ResearchRun.workspace_id == workspace_id,
            ResearchRun.status.in_(_ACTIVE_RESEARCH_STATUSES),
        )
        if research_run_id:
            query = query.where(ResearchRun.id != research_run_id)
        active = int(db.execute(query).scalar_one() or 0)
        if active >= settings.max_concurrent_research:
            raise LimitExceeded(
                f"Too many research runs are already in progress ({active}). "
                "Wait for one to finish, then try again.",
                retry_after=60,
                limit=settings.max_concurrent_research,
                operation=OPERATION_RESEARCH_RUN,
                scope="concurrency",
            )
        return _record(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            operation=OPERATION_RESEARCH_RUN_ADMIN if is_admin else OPERATION_RESEARCH_RUN,
            research_run_id=research_run_id,
        )


def enforce_research_resume(
    db: Session,
    *,
    workspace_id: str,
    user_id: str | None,
    research_run_id: str,
    company_id: str | None = None,
) -> UsageRecord:
    """Re-check concurrency for a resume without consuming another run unit.

    The run was already counted when it started, so resuming records an audit
    entry under a different operation that the daily research limits ignore.
    A paused run cannot resume while another run for the same company is
    active, or two workers would crawl the same company at once.
    """
    with _serialized(db, f"{workspace_id}:research"):
        if company_id:
            duplicate = db.execute(
                select(ResearchRun.id)
                .where(
                    ResearchRun.company_id == company_id,
                    ResearchRun.status.in_(_ACTIVE_RESEARCH_STATUSES),
                    ResearchRun.id != research_run_id,
                )
                .limit(1)
            ).scalar_one_or_none()
            if duplicate is not None:
                raise DuplicateError("A research run is already in progress for this company.")
        active = int(
            db.execute(
                select(func.count(ResearchRun.id)).where(
                    ResearchRun.workspace_id == workspace_id,
                    ResearchRun.status.in_(_ACTIVE_RESEARCH_STATUSES),
                    ResearchRun.id != research_run_id,
                )
            ).scalar_one()
            or 0
        )
        if active >= settings.max_concurrent_research:
            raise LimitExceeded(
                f"Too many research runs are already in progress ({active}). "
                "Wait for one to finish, then resume.",
                retry_after=60,
                limit=settings.max_concurrent_research,
                operation=OPERATION_RESEARCH_RUN,
                scope="concurrency",
            )
        return _record(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            operation=OPERATION_RESEARCH_RESUME,
            research_run_id=research_run_id,
        )


def enforce_ai_request(
    db: Session,
    *,
    workspace_id: str,
    user_id: str | None = None,
) -> UsageRecord:
    """Count one logical AI request for the workspace's rolling day."""
    now = utc_now()
    with _serialized(db, f"{workspace_id}:ai"):
        _check_daily(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            operation=OPERATION_AI_REQUEST,
            workspace_limit=settings.ai_requests_per_workspace_per_day,
            user_limit=None,
            quantity=1,
            now=now,
        )
        return _record(db, workspace_id=workspace_id, user_id=user_id, operation=OPERATION_AI_REQUEST)


def ai_usage_guard(workspace_id: str, user_id: str | None = None) -> Callable[[], None]:
    """Return a guard that meters one AI request in its own short transaction.

    A fresh session per call keeps the guard thread-safe for research workers.
    """

    def guard() -> None:
        db = session_module.SessionLocal()
        try:
            enforce_ai_request(db, workspace_id=workspace_id, user_id=user_id)
            db.commit()
        finally:
            db.close()

    return guard


def record_ai_usage_if_scoped() -> None:
    """Meter an AI request when a ``usage_scope`` is active, else do nothing."""
    scope = _usage_scope.get()
    if scope is None:
        return
    db = session_module.SessionLocal()
    try:
        enforce_ai_request(db, workspace_id=scope.workspace_id, user_id=scope.user_id)
        db.commit()
    finally:
        db.close()
