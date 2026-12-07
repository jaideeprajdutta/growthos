"""Worker ownership leases: exclusive claims, heartbeats, recovery and resume."""

import threading
import time
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.exceptions import DomainValidationError, DuplicateError
from app.models import Base, ResearchRun, utc_now
from app.research import jobs, ownership
from tests.conftest import TestSessionLocal
from tests.helpers import make_company


def _file_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'ownership.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    return sessionmaker(autoflush=False, autocommit=False, bind=engine), engine


def _make_run(session, **values) -> ResearchRun:
    company = make_company(session)
    run = ResearchRun(
        company_id=company.id,
        source_url="https://acme.test/",
        status=values.pop("status", "running"),
        **values,
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def test_two_workers_cannot_own_the_same_run(tmp_path):
    factory, engine = _file_factory(tmp_path)
    setup = factory()
    run = _make_run(setup)
    run_id = run.id
    setup.close()

    results: list[bool] = []
    barrier = threading.Barrier(2)

    def worker(name: str) -> None:
        session = factory()
        try:
            barrier.wait(timeout=10)
            results.append(ownership.acquire(session, run_id, name))
            session.commit()
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(f"worker-{index}",)) for index in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert results.count(True) == 1
    assert results.count(False) == 1
    engine.dispose()


def test_healthy_lease_survives_another_process_recovery(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    run = ResearchRun(
        company_id=company.id,
        source_url="https://acme.test/",
        status="running",
        worker_id="other-process:1234:abcd",
        lease_expires_at=utc_now() + timedelta(minutes=5),
        config_json={"agents": [{"key": "website", "status": "running"}]},
    )
    db.add(run)
    db.commit()

    jobs.recover_interrupted_runs()

    fresh = TestSessionLocal()
    try:
        stored = fresh.get(ResearchRun, run.id)
        assert stored.status == "running"
        assert stored.worker_id == "other-process:1234:abcd"
        assert stored.config_json["agents"][0]["status"] == "running"
    finally:
        fresh.close()


def test_expired_lease_is_recovered(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    resumable = ResearchRun(
        company_id=company.id,
        source_url="https://acme.test/",
        status="running",
        worker_id="dead-process:1:aaaa",
        lease_expires_at=utc_now() - timedelta(minutes=5),
        config_json={"agents": [{"key": "website", "status": "running"}]},
    )
    legacy = ResearchRun(
        company_id=company.id,
        source_url="https://acme.test/",
        status="running",
        worker_id="dead-process:2:bbbb",
        lease_expires_at=utc_now() - timedelta(minutes=5),
    )
    db.add_all([resumable, legacy])
    db.commit()

    jobs.recover_interrupted_runs()

    fresh = TestSessionLocal()
    try:
        first = fresh.get(ResearchRun, resumable.id)
        second = fresh.get(ResearchRun, legacy.id)
        assert first.status == "paused"
        assert first.worker_id is None and first.lease_expires_at is None
        assert first.config_json["agents"][0]["status"] == "pending"
        assert second.status == "failed"
    finally:
        fresh.close()


def test_concurrent_resume_attempts_claim_once(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "_execute_run", lambda run_id, resumed=False: None)
    monkeypatch.setattr(settings, "max_concurrent_research", 5)
    factory, engine = _file_factory(tmp_path)
    setup = factory()
    company = make_company(setup)
    run = ResearchRun(
        company_id=company.id,
        workspace_id=company.workspace_id,
        source_url="https://acme.test/",
        status="paused",
        config_json={"agents": [{"key": "website", "status": "completed"}]},
    )
    setup.add(run)
    setup.commit()
    run_id, company_id, workspace_id = run.id, company.id, company.workspace_id
    setup.close()

    outcomes: list[str] = []
    barrier = threading.Barrier(2)

    def worker() -> None:
        session = factory()
        try:
            barrier.wait(timeout=10)
            jobs.resume_run(session, run_id, company_id, workspace_id)
            outcomes.append("resumed")
        except (DuplicateError, DomainValidationError):
            # Either the conditional UPDATE lost (409) or the winner's commit
            # was already visible (422): both are safe rejections.
            outcomes.append("rejected")
            session.rollback()
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert outcomes.count("resumed") == 1
    assert outcomes.count("rejected") == 1
    engine.dispose()


def test_crash_recovery_then_resume_preserves_checkpoints(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "_execute_run", lambda run_id, resumed=False: None)
    monkeypatch.setattr(settings, "max_concurrent_research", 5)
    company = make_company(db)
    run = ResearchRun(
        company_id=company.id,
        workspace_id=company.workspace_id,
        source_url="https://acme.test/",
        status="running",
        worker_id="crashed:999:zzzz",
        lease_expires_at=utc_now() - timedelta(seconds=1),
        config_json={
            "agents": [
                {"key": "website", "status": "completed", "pages": 3},
                {"key": "news", "status": "running"},
            ]
        },
    )
    db.add(run)
    db.commit()

    jobs.recover_interrupted_runs()
    db.expire_all()
    paused = db.get(ResearchRun, run.id)
    assert paused.status == "paused"
    assert paused.config_json["agents"][0]["status"] == "completed"  # progress kept
    assert paused.config_json["agents"][1]["status"] == "pending"

    resumed = jobs.resume_run(db, run.id, company.id, company.workspace_id)
    assert resumed.status == "running"
    assert resumed.worker_id == ownership.current_worker_id()
    assert resumed.lease_expires_at is not None


def test_heartbeat_renews_the_lease(tmp_path):
    factory, engine = _file_factory(tmp_path)
    setup = factory()
    run = _make_run(
        setup,
        worker_id="heartbeat-worker",
        lease_expires_at=utc_now() + timedelta(seconds=1),
    )
    run_id = run.id
    initial = run.lease_expires_at
    setup.close()

    heartbeat = ownership.LeaseHeartbeat(
        run_id,
        "heartbeat-worker",
        factory,
        interval=0.05,
        lease_seconds=30,
    ).start()
    try:
        deadline = time.monotonic() + 5
        renewed = False
        while time.monotonic() < deadline and not renewed:
            time.sleep(0.1)
            check = factory()
            try:
                current = check.get(ResearchRun, run_id)
                renewed = current.lease_expires_at > initial + timedelta(seconds=5)
            finally:
                check.close()
        assert renewed
    finally:
        heartbeat.stop()
        engine.dispose()


def test_release_only_by_the_owner(tmp_path):
    factory, engine = _file_factory(tmp_path)
    session = factory()
    try:
        run = _make_run(session)
        assert ownership.acquire(session, run.id, "owner") is True
        session.commit()
        ownership.release(session, run.id, "someone-else")
        session.commit()
        session.refresh(run)
        assert run.worker_id == "owner"
        ownership.release(session, run.id, "owner")
        session.commit()
        session.refresh(run)
        assert run.worker_id is None and run.lease_expires_at is None
    finally:
        session.close()
        engine.dispose()
