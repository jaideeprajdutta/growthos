"""Persistent rolling-window limits: enforcement, accounting, concurrency, isolation."""

import threading
from datetime import timedelta
from uuid import uuid4

import pytest
from pydantic import BaseModel
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.ai.client import AIError, Usage
from app.ai.registry import AIService, ProviderEntry
from app.core.config import settings
from app.core.exceptions import DuplicateError
from app.models import Base, PlatformAdmin, ResearchRun, UsageRecord, User, Workspace, utc_now
from app.research import jobs
from app.services import limits
from tests.conftest import TestSessionLocal
from tests.helpers import make_company


class Answer(BaseModel):
    value: int


def _add_user(db, workspace: Workspace, email: str, *, is_active: bool = True) -> User:
    user = User(
        workspace_id=workspace.id,
        email=email,
        display_name="Limit Tester",
        auth_provider="local",
        password_hash="not-used",
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _workspace_user(db, email: str | None = None, *, is_active: bool = True) -> tuple[Workspace, User]:
    workspace = Workspace(name="Limits", slug=f"limits-{uuid4().hex[:10]}")
    db.add(workspace)
    db.flush()
    user = _add_user(db, workspace, email or f"user-{uuid4().hex[:8]}@example.com", is_active=is_active)
    return workspace, user


def _usage(db, operation: str) -> int:
    return int(
        db.execute(
            select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
                UsageRecord.operation == operation
            )
        ).scalar_one()
    )


def _grant_platform_admin(db, user: User) -> PlatformAdmin:
    grant = PlatformAdmin(user_id=user.id, granted_at=utc_now(), reason="test")
    db.add(grant)
    db.commit()
    return grant


def _run(db, workspace_id: str, status: str = "running") -> ResearchRun:
    company = make_company(db, name=f"Company {uuid4().hex[:8]}")
    run = ResearchRun(
        company_id=company.id,
        workspace_id=workspace_id,
        source_url="https://example.test/",
        status=status,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


# --- daily limits -----------------------------------------------------------


def test_workspace_research_limit_is_enforced(db, monkeypatch):
    # Temporarily disabled in production, but the enforcement must stay intact.
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 10)
    workspace, user = _workspace_user(db)

    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.commit()

    with pytest.raises(limits.LimitExceeded) as error:
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.rollback()

    assert error.value.scope == "workspace"
    assert error.value.retry_after >= 1
    assert "Daily limit reached" in str(error.value)


def test_user_research_limit_is_enforced(db, monkeypatch):
    # The cap is temporarily off in production but the enforcement itself
    # must stay intact so it can be restored.
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 10)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 1)
    workspace, user = _workspace_user(db)

    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.commit()

    with pytest.raises(limits.LimitExceeded) as error:
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.rollback()

    assert error.value.scope == "user"


def test_user_cap_can_be_temporarily_disabled(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", False)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 50)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 5)
    workspace, user = _workspace_user(db)

    for _ in range(6):  # more than the five-run cap
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
        db.commit()

    # Usage is still recorded; only the per-user ceiling is lifted.
    assert _usage(db, limits.OPERATION_RESEARCH_RUN) == 6


def test_workspace_and_concurrency_limits_remain_when_user_cap_disabled(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", False)
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 2)
    monkeypatch.setattr(settings, "max_concurrent_research", 5)
    workspace, user = _workspace_user(db)

    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.commit()
    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.commit()

    with pytest.raises(limits.LimitExceeded) as workspace_error:
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.rollback()
    assert workspace_error.value.scope == "workspace"

    # Concurrency is enforced independently of both daily caps.
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 50)
    monkeypatch.setattr(settings, "max_concurrent_research", 1)
    _run(db, workspace.id, status="running")
    with pytest.raises(limits.LimitExceeded) as concurrency_error:
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.rollback()
    assert concurrency_error.value.scope == "concurrency"


def test_limits_are_isolated_by_workspace_and_user(db, monkeypatch):
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 1)
    first_workspace, first_user = _workspace_user(db)
    second_workspace, second_user = _workspace_user(db)

    limits.enforce_research_start(db, workspace_id=first_workspace.id, user_id=first_user.id)
    db.commit()

    # The other workspace starts with a clean window.
    limits.enforce_research_start(db, workspace_id=second_workspace.id, user_id=second_user.id)
    db.commit()
    assert _usage(db, limits.OPERATION_RESEARCH_RUN) == 2


def test_records_expire_after_the_rolling_window(db, monkeypatch):
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    workspace, user = _workspace_user(db)
    db.add(
        UsageRecord(
            workspace_id=workspace.id,
            user_id=user.id,
            operation=limits.OPERATION_RESEARCH_RUN,
            quantity=1,
            created_at=utc_now() - timedelta(hours=25),
        )
    )
    db.commit()

    # The old row is outside the 24-hour window, so a new run is allowed.
    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.commit()
    assert _usage(db, limits.OPERATION_RESEARCH_RUN) == 2


def test_workspace_cap_can_be_temporarily_disabled(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", False)
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", False)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    workspace, user = _workspace_user(db)

    for _ in range(11):  # beyond the old 10-run workspace ceiling
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
        db.commit()

    assert _usage(db, limits.OPERATION_RESEARCH_RUN) == 11


def test_user_cap_still_applies_when_workspace_cap_disabled(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", False)
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 1)
    workspace, user = _workspace_user(db)

    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.commit()
    with pytest.raises(limits.LimitExceeded) as error:
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.rollback()

    assert error.value.scope == "user"


def test_concurrency_ceiling_counts_only_active_runs(db, monkeypatch):
    monkeypatch.setattr(settings, "max_concurrent_research", 1)
    workspace, user = _workspace_user(db)
    _run(db, workspace.id, status="running")

    with pytest.raises(limits.LimitExceeded) as error:
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.rollback()
    assert error.value.scope == "concurrency"

    # A finished run no longer occupies the slot.
    active = db.execute(select(ResearchRun).where(ResearchRun.workspace_id == workspace.id)).scalars().first()
    active.status = "failed"
    db.commit()
    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.commit()


def test_locked_company_check_rejects_a_second_active_run(db, monkeypatch):
    workspace, user = _workspace_user(db)
    company = make_company(db)
    db.add(
        ResearchRun(
            company_id=company.id,
            workspace_id=workspace.id,
            source_url="https://example.test/",
            status="running",
        )
    )
    db.commit()

    with pytest.raises(DuplicateError):
        limits.enforce_research_start(
            db, workspace_id=workspace.id, user_id=user.id, company_id=company.id
        )
    db.rollback()


def test_persistent_records_survive_a_new_session(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    workspace, user = _workspace_user(db)
    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.commit()

    fresh = TestSessionLocal()
    try:
        # A brand-new session (a restarted process) still sees the usage.
        assert (
            fresh.execute(
                select(func.count(UsageRecord.id)).where(UsageRecord.workspace_id == workspace.id)
            ).scalar_one()
            == 1
        )
        with pytest.raises(limits.LimitExceeded):
            limits.enforce_research_start(fresh, workspace_id=workspace.id, user_id=user.id)
    finally:
        fresh.rollback()
        fresh.close()


# --- resume accounting ------------------------------------------------------


def test_resume_does_not_consume_another_research_unit(db, monkeypatch):
    monkeypatch.setattr(settings, "max_concurrent_research", 5)
    workspace, user = _workspace_user(db)
    run = _run(db, workspace.id, status="paused")

    limits.enforce_research_resume(db, workspace_id=workspace.id, user_id=user.id, research_run_id=run.id)
    db.commit()

    assert _usage(db, limits.OPERATION_RESEARCH_RUN) == 0
    assert _usage(db, limits.OPERATION_RESEARCH_RESUME) == 1


def test_resume_is_rejected_while_another_run_is_active_for_the_company(db, monkeypatch):
    monkeypatch.setattr(settings, "max_concurrent_research", 5)
    workspace, user = _workspace_user(db)
    company = make_company(db, name=f"Resume Co {uuid4().hex[:6]}")
    paused = ResearchRun(
        company_id=company.id,
        workspace_id=workspace.id,
        source_url="https://example.test/",
        status="paused",
        config_json={"agents": [{"key": "website", "status": "completed"}]},
    )
    active = ResearchRun(
        company_id=company.id,
        workspace_id=workspace.id,
        source_url="https://example.test/",
        status="running",
    )
    db.add_all([paused, active])
    db.commit()

    with pytest.raises(DuplicateError):
        limits.enforce_research_resume(
            db,
            workspace_id=workspace.id,
            user_id=user.id,
            research_run_id=paused.id,
            company_id=company.id,
        )
    db.rollback()


def test_resume_respects_the_concurrency_ceiling(db, monkeypatch):
    monkeypatch.setattr(settings, "max_concurrent_research", 1)
    workspace, user = _workspace_user(db)
    paused = _run(db, workspace.id, status="paused")
    _run(db, workspace.id, status="running")

    with pytest.raises(limits.LimitExceeded):
        limits.enforce_research_resume(db, workspace_id=workspace.id, user_id=user.id, research_run_id=paused.id)
    db.rollback()


def test_workspace_ten_run_limit_is_enforced_and_admin_exempt(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 10)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 100)
    workspace, user = _workspace_user(db)

    for _ in range(10):
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
        db.commit()
    with pytest.raises(limits.LimitExceeded) as error:
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.rollback()
    assert error.value.scope == "workspace"
    assert error.value.limit == 10

    admin = _add_user(db, workspace, "admin@example.com")
    _grant_platform_admin(db, admin)
    record = limits.enforce_research_start(db, workspace_id=workspace.id, user_id=admin.id)
    db.commit()
    assert record.operation == limits.OPERATION_RESEARCH_RUN_ADMIN


# --- admin exemption --------------------------------------------------------


def test_verified_admin_is_exempt_from_user_and_workspace_research_limits(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 1)
    workspace, admin = _workspace_user(db, "Admin@Example.com")
    _grant_platform_admin(db, admin)

    for _ in range(3):
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=admin.id)
        db.commit()

    assert _usage(db, limits.OPERATION_RESEARCH_RUN) == 0
    assert _usage(db, limits.OPERATION_RESEARCH_RUN_ADMIN) == 3


def test_admin_runs_do_not_consume_regular_workspace_quota(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 10)
    workspace, admin = _workspace_user(db, "admin@example.com")
    _grant_platform_admin(db, admin)
    regular = _add_user(db, workspace, "regular@example.com")

    for _ in range(2):
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=admin.id)
        db.commit()

    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=regular.id)
    db.commit()
    with pytest.raises(limits.LimitExceeded) as error:
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=regular.id)
    db.rollback()

    assert error.value.scope == "workspace"


def test_admin_exemption_does_not_bypass_concurrency(db, monkeypatch):
    monkeypatch.setattr(settings, "max_concurrent_research", 1)
    workspace, admin = _workspace_user(db, "admin@example.com")
    _grant_platform_admin(db, admin)
    _run(db, workspace.id)

    with pytest.raises(limits.LimitExceeded) as error:
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=admin.id)
    db.rollback()

    assert error.value.scope == "concurrency"


def test_admin_exemption_still_prevents_duplicate_runs_for_a_company(db, monkeypatch):
    workspace, admin = _workspace_user(db, "admin@example.com")
    _grant_platform_admin(db, admin)
    run = _run(db, workspace.id)

    with pytest.raises(DuplicateError):
        limits.enforce_research_start(
            db,
            workspace_id=workspace.id,
            user_id=admin.id,
            company_id=run.company_id,
        )
    db.rollback()


def test_admin_exemption_is_scoped_to_the_admin_workspace(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", False)
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 1)
    _admin_workspace, admin = _workspace_user(db, "admin@example.com")
    _grant_platform_admin(db, admin)
    other = Workspace(name="Other", slug=f"other-{uuid4().hex[:8]}")
    db.add(other)
    db.commit()

    record = limits.enforce_research_start(db, workspace_id=other.id, user_id=admin.id)
    db.commit()
    assert record.operation == limits.OPERATION_RESEARCH_RUN
    with pytest.raises(limits.LimitExceeded) as error:
        limits.enforce_research_start(db, workspace_id=other.id, user_id=admin.id)
    db.rollback()

    assert error.value.scope == "user"


def test_inactive_admin_is_not_exempt(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 1)
    workspace, admin = _workspace_user(db, "admin@example.com", is_active=False)
    _grant_platform_admin(db, admin)

    record = limits.enforce_research_start(db, workspace_id=workspace.id, user_id=admin.id)
    db.commit()
    assert record.operation == limits.OPERATION_RESEARCH_RUN
    with pytest.raises(limits.LimitExceeded):
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=admin.id)
    db.rollback()


def test_non_admin_is_not_exempt_by_display_name(db, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 1)
    workspace, user = _workspace_user(db, "regular@example.com")
    user.display_name = "Admin"
    db.commit()

    limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.commit()
    with pytest.raises(limits.LimitExceeded):
        limits.enforce_research_start(db, workspace_id=workspace.id, user_id=user.id)
    db.rollback()


def test_concurrent_admin_starts_are_exempt_and_serialized(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(limits, "ENFORCE_USER_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 1)
    engine = create_engine(
        f"sqlite:///{tmp_path / 'admin-limits.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    LocalSession = sessionmaker(autoflush=False, autocommit=False, bind=engine)
    setup = LocalSession()
    workspace = Workspace(name="Admin Concurrent", slug=f"admin-concurrent-{uuid4().hex[:6]}")
    setup.add(workspace)
    setup.flush()
    admin = User(
        workspace_id=workspace.id,
        email="admin@example.com",
        display_name="Admin",
        auth_provider="local",
        password_hash="not-used",
        is_active=True,
    )
    setup.add(admin)
    setup.flush()
    setup.add(PlatformAdmin(user_id=admin.id, granted_at=utc_now(), reason="test"))
    setup.commit()
    workspace_id, admin_id = workspace.id, admin.id
    setup.close()

    results: list[str] = []
    errors: list[Exception] = []
    barrier = threading.Barrier(4)

    def worker() -> None:
        session = LocalSession()
        try:
            barrier.wait(timeout=10)
            limits.enforce_research_start(session, workspace_id=workspace_id, user_id=admin_id)
            session.commit()
            results.append("admitted")
        except limits.LimitExceeded:
            session.rollback()
            results.append("limited")
        except Exception as exc:  # pragma: no cover - surfaced by the assertion
            session.rollback()
            errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    verify = LocalSession()
    try:
        admin_usage = verify.execute(
            select(func.count(UsageRecord.id)).where(
                UsageRecord.operation == limits.OPERATION_RESEARCH_RUN_ADMIN
            )
        ).scalar_one()
    finally:
        verify.close()
    engine.dispose()

    assert errors == []
    assert results.count("admitted") == 4
    assert admin_usage == 4


# --- concurrency ------------------------------------------------------------


def test_concurrent_research_starts_admit_only_one(tmp_path, monkeypatch):
    """Four threads race the check+insert; the lock admits exactly one."""
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 10)
    engine = create_engine(
        f"sqlite:///{tmp_path / 'limits.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    LocalSession = sessionmaker(autoflush=False, autocommit=False, bind=engine)
    setup = LocalSession()
    workspace = Workspace(name="Concurrent", slug=f"concurrent-{uuid4().hex[:6]}")
    setup.add(workspace)
    setup.flush()
    user = User(
        workspace_id=workspace.id,
        email=f"race-{uuid4().hex[:6]}@example.com",
        display_name="Racer",
        auth_provider="local",
        password_hash="not-used",
        is_active=True,
    )
    setup.add(user)
    setup.commit()
    workspace_id, user_id = workspace.id, user.id
    setup.close()

    results: list[str] = []
    errors: list[Exception] = []
    barrier = threading.Barrier(4)

    def worker() -> None:
        session = LocalSession()
        try:
            barrier.wait(timeout=10)
            limits.enforce_research_start(session, workspace_id=workspace_id, user_id=user_id)
            session.commit()
            results.append("admitted")
        except limits.LimitExceeded:
            session.rollback()
            results.append("limited")
        except Exception as exc:  # pragma: no cover - surfaced by the assertion
            session.rollback()
            errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert results.count("admitted") == 1
    assert results.count("limited") == 3
    engine.dispose()


# --- AI accounting ----------------------------------------------------------


class ScriptedClient:
    provider = "fake"

    def __init__(self, name: str, outcomes: list[object]):
        self.name = name
        self.outcomes = outcomes
        self.calls = 0

    def generate_json(self, schema, prompt, system_prompt=None, timeout=60.0, images=None):
        self.calls += 1
        outcome = self.outcomes[min(self.calls - 1, len(self.outcomes) - 1)]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome, Usage(model=f"{self.name}-model")


def _service(*clients: ScriptedClient, attempts: int = 2) -> AIService:
    return AIService(
        [ProviderEntry(name=client.name, client=client, model=f"{client.name}-model") for client in clients],
        max_attempts_per_provider=attempts,
        sleep=lambda seconds: None,
        clock=lambda: 1000.0,
        rng=lambda: 0.5,
    )


def test_ai_guard_counts_one_logical_request_across_fallback():
    calls: list[int] = []
    first = ScriptedClient("first", [AIError("500 boom", 500)])
    second = ScriptedClient("second", [{"value": 1}])
    service = _service(first, second)

    service.generate_json(Answer, "prompt", usage_guard=lambda: calls.append(1))

    assert calls == [1]  # retries and the fallback stay one logical request
    assert first.calls == 2 and second.calls == 1


def test_ai_guard_rejection_is_not_silently_retried():
    calls: list[int] = []
    provider = ScriptedClient("only", [{"value": 1}])
    service = _service(provider)

    def reject() -> None:
        calls.append(1)
        raise limits.LimitExceeded("Daily AI limit reached.", retry_after=30)

    with pytest.raises(AIError) as error:
        service.generate_json(Answer, "prompt", usage_guard=reject)

    assert error.value.status_code == 429
    assert provider.calls == 0
    assert calls == [1]


def test_scoped_ai_usage_is_recorded_once_per_logical_request(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_requests_per_workspace_per_day", 10)
    workspace, user = _workspace_user(db)
    provider = ScriptedClient("only", [{"value": 1}])
    service = _service(provider)

    with limits.usage_scope(workspace.id, user.id):
        service.generate_json(Answer, "prompt")

    assert _usage(db, limits.OPERATION_AI_REQUEST) == 1


def test_limit_rejection_is_not_retried_and_keeps_429():
    from app.ai.structured import generate_structured

    calls: list[int] = []

    class LimitClient:
        def generate_json(self, *args, **kwargs):
            calls.append(1)
            raise AIError("Daily limit reached: 100 AI requests per workspace.", 429)

    with pytest.raises(AIError) as error:
        generate_structured(Answer, "prompt", client=LimitClient(), retries=3)

    assert error.value.status_code == 429
    assert len(calls) == 1  # one logical request, no outer retry loop


def test_ai_usage_guard_records_and_enforces(db, monkeypatch):
    monkeypatch.setattr(settings, "ai_requests_per_workspace_per_day", 1)
    workspace, user = _workspace_user(db)
    guard = limits.ai_usage_guard(workspace.id, user.id)

    guard()
    with pytest.raises(limits.LimitExceeded):
        guard()

    assert _usage(db, limits.OPERATION_AI_REQUEST) == 1


# --- API integration --------------------------------------------------------


def test_start_job_records_research_usage_and_run_link(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "_execute_run", lambda run_id: None)
    workspace, user = _workspace_user(db)
    company = make_company(db)
    company_id, user_id, workspace_id = company.id, user.id, workspace.id
    db.close()

    run_id = jobs.start_research_job(company_id, "https://8.8.8.8/", user_id, workspace_id)

    session = TestSessionLocal()
    try:
        record = session.execute(
            select(UsageRecord).where(UsageRecord.research_run_id == run_id)
        ).scalar_one()
        assert record.operation == limits.OPERATION_RESEARCH_RUN
        assert record.workspace_id == workspace_id
        assert record.user_id == user_id
    finally:
        session.close()


def test_research_start_returns_429_with_retry_after(client, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "_execute_run", lambda run_id: None)
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 10)

    first = client.post("/api/v1/companies", json={"name": "First"}).json()
    second = client.post("/api/v1/companies", json={"name": "Second"}).json()
    assert client.post(
        f"/api/v1/companies/{first['id']}/research", json={"source_url": "https://8.8.8.8/"}
    ).status_code == 201

    response = client.post(
        f"/api/v1/companies/{second['id']}/research", json={"source_url": "https://8.8.8.8/"}
    )

    assert response.status_code == 429
    body = response.json()
    assert "Daily limit reached" in body["detail"]
    assert body["retryAfterSeconds"] >= 1
    assert int(response.headers["Retry-After"]) >= 1


def test_ai_limit_error_returns_429(client, monkeypatch):
    company = client.post("/api/v1/companies", json={"name": "AI Limit Co"}).json()

    def reject(*args, **kwargs):
        raise AIError("Daily limit reached: 100 AI requests per workspace.", 429)

    monkeypatch.setattr("app.api.v1.opportunities.generate_opportunities", reject)

    response = client.post(f"/api/v1/companies/{company['id']}/opportunities/generate")

    assert response.status_code == 429
    assert "Daily limit reached" in response.json()["detail"]


def test_resume_endpoint_returns_202_and_is_scoped(client, db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "_execute_run", lambda run_id, resumed=False: None)
    company = client.post("/api/v1/companies", json={"name": "Resume Co"}).json()
    workspace_id = client.get("/api/v1/auth/me").json()["workspaceId"]
    run = ResearchRun(
        company_id=company["id"],
        workspace_id=workspace_id,
        source_url="https://8.8.8.8/",
        status="paused",
        config_json={"agents": [{"key": "website", "status": "completed"}]},
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    response = client.post(f"/api/v1/companies/{company['id']}/research/runs/{run.id}/resume")

    assert response.status_code == 202
    assert response.json()["status"] == "running"
    assert _usage(db, limits.OPERATION_RESEARCH_RESUME) == 1
    assert _usage(db, limits.OPERATION_RESEARCH_RUN) == 0
