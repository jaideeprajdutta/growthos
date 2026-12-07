"""Database-backed ownership leases for research workers.

A research run may be executed by exactly one worker, even when several Render
processes are alive. Ownership is a row claim on ``research_runs``:

- ``worker_id`` identifies the process instance (host:pid:token),
- ``lease_expires_at`` is renewed by a heartbeat while the worker runs.

Acquisition is a single conditional ``UPDATE``, so two processes can never both
win. Startup recovery ignores runs with a live lease; a crashed worker's lease
expires and the run can then be paused or resumed safely.
"""

import logging
import os
import socket
import threading
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.models import ResearchRun
from app.models.base import as_utc, utc_now

logger = logging.getLogger("growthos.research")

LEASE_SECONDS = 120.0
HEARTBEAT_SECONDS = 30.0

_WORKER_ID = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"


def current_worker_id() -> str:
    """Stable id for this process instance."""
    return _WORKER_ID


def lease_deadline(seconds: float = LEASE_SECONDS, now: datetime | None = None) -> datetime:
    return (now or utc_now()) + timedelta(seconds=seconds)


def acquire(db: Session, run_id: str, worker_id: str, *, lease_seconds: float = LEASE_SECONDS) -> bool:
    """Atomically claim (or renew) a run; False when another worker holds a live lease."""
    now = utc_now()
    claimed = db.execute(
        update(ResearchRun)
        .where(
            ResearchRun.id == run_id,
            or_(
                ResearchRun.worker_id.is_(None),
                ResearchRun.worker_id == worker_id,
                ResearchRun.lease_expires_at.is_(None),
                ResearchRun.lease_expires_at < now,
            ),
        )
        .values(worker_id=worker_id, lease_expires_at=lease_deadline(lease_seconds, now))
    ).rowcount
    return claimed == 1


def renew(db: Session, run_id: str, worker_id: str, *, lease_seconds: float = LEASE_SECONDS) -> bool:
    """Extend a lease this worker owns; False means ownership was lost."""
    now = utc_now()
    renewed = db.execute(
        update(ResearchRun)
        .where(ResearchRun.id == run_id, ResearchRun.worker_id == worker_id)
        .values(lease_expires_at=lease_deadline(lease_seconds, now))
    ).rowcount
    return renewed == 1


def release(db: Session, run_id: str, worker_id: str) -> None:
    """Give up a lease (only if this worker still owns it)."""
    db.execute(
        update(ResearchRun)
        .where(ResearchRun.id == run_id, ResearchRun.worker_id == worker_id)
        .values(worker_id=None, lease_expires_at=None)
    )


def has_live_lease(run: ResearchRun, now: datetime | None = None) -> bool:
    """True when another process is actively heartbeating this run."""
    expiry = as_utc(run.lease_expires_at)
    return bool(run.worker_id) and expiry is not None and expiry > (now or utc_now())


def owns(run: ResearchRun, worker_id: str, now: datetime | None = None) -> bool:
    return run.worker_id == worker_id and has_live_lease(run, now)


class LeaseHeartbeat:
    """Renew a run's lease from a daemon thread until stopped.

    Uses the supplied session factory (a fresh session per beat), so it is safe
    next to the worker's own session and in tests that patch the factory.
    """

    def __init__(
        self,
        run_id: str,
        worker_id: str,
        session_factory,
        *,
        interval: float = HEARTBEAT_SECONDS,
        lease_seconds: float = LEASE_SECONDS,
    ) -> None:
        self.run_id = run_id
        self.worker_id = worker_id
        self.session_factory = session_factory
        self.interval = interval
        self.lease_seconds = lease_seconds
        self.lost = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> "LeaseHeartbeat":
        self._thread = threading.Thread(
            target=self._beat, daemon=True, name=f"lease-{self.run_id[:8]}"
        )
        self._thread.start()
        return self

    def _beat(self) -> None:
        while not self._stop.wait(self.interval):
            session = self.session_factory()
            try:
                if not renew(session, self.run_id, self.worker_id, lease_seconds=self.lease_seconds):
                    self.lost.set()
                    logger.warning("Research run %s lease was lost", self.run_id[:8])
                    return
                session.commit()
            except Exception:  # a transient DB failure keeps the worker going
                session.rollback()
                logger.exception("Could not renew the research lease for %s", self.run_id[:8])
            finally:
                session.close()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
