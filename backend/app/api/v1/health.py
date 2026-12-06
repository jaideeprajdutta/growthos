"""Health-check routes."""

import os

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.db.session import get_db

router = APIRouter(tags=["health"])


def _deployed_commit() -> str:
    """The commit this process was built from, when the platform provides it."""
    return os.getenv("RENDER_GIT_COMMIT") or os.getenv("GIT_COMMIT") or "unknown"


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe — always returns OK, plus the deployed commit when known."""
    return {"status": "ok", "commit": _deployed_commit()}


@router.get("/health/ready")
def readiness(db: Session = Depends(get_db)) -> dict[str, str]:
    """Readiness probe — confirms the database connection and migrated schema are usable."""
    db.execute(text("SELECT 1"))
    db.execute(text("SELECT id FROM users LIMIT 1"))
    try:
        revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except (OperationalError, ProgrammingError):
        # Databases created with ``metadata.create_all()`` (tests, some local setups)
        # have no Alembic bookkeeping table.
        revision = None
    return {
        "status": "ready",
        "migration": revision or "unknown",
        "commit": _deployed_commit(),
    }
