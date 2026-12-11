"""PostgreSQL-only verification for locks, ownership, evidence and migrations.

Skipped unless ``TEST_POSTGRES_URL`` points at a disposable PostgreSQL database
(for example ``postgresql+psycopg://postgres@127.0.0.1:55432/growthos_audit``).
The SQLite suite remains the default; these tests exist to prove the
PostgreSQL-specific paths rather than assume them.
"""

import os
import subprocess
import sys
import threading
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models import Base, ResearchPage, ResearchRun, UsageRecord, User, Workspace, utc_now
from app.repositories import evidence_repository
from app.research import ownership
from app.services import limits
from tests.helpers import make_company

PG_URL = os.getenv("TEST_POSTGRES_URL")
BACKEND = Path(__file__).resolve().parents[1]


class _SyncThread:
    """Run a background target inline for deterministic assertions."""

    def __init__(self, target=None, args=(), kwargs=None, daemon=False, name=""):
        self._target = target

    def start(self):
        if self._target is not None:
            self._target()

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="TEST_POSTGRES_URL not set; PostgreSQL concurrency is not verified in this run",
)


@pytest.fixture(scope="module")
def pg_engine():
    engine = create_engine(PG_URL, pool_size=10, max_overflow=10)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def pg_session(pg_engine):
    factory = sessionmaker(autoflush=False, autocommit=False, bind=pg_engine)
    session = factory()
    for table in reversed(Base.metadata.sorted_tables):
        session.execute(table.delete())
    session.commit()
    try:
        yield session, factory
    finally:
        session.close()


def _workspace(session) -> Workspace:
    workspace = Workspace(name="PG Workspace", slug=f"pg-{os.urandom(4).hex()}")
    session.add(workspace)
    session.commit()
    session.refresh(workspace)
    return workspace


def test_advisory_lock_admits_exactly_one_research_start(pg_session, monkeypatch):
    """The real pg_advisory_xact_lock path, with independent connections."""
    _session, factory = pg_session
    # The workspace cap is disabled during development; enable it here so the
    # advisory-lock admission path is actually observable.
    monkeypatch.setattr(limits, "ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP", True)
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    monkeypatch.setattr(settings, "research_runs_per_user_per_day", 10)

    setup = factory()
    try:
        workspace = _workspace(setup)
        workspace_id = workspace.id
    finally:
        setup.close()

    results: list[str] = []
    barrier = threading.Barrier(4)

    def worker() -> None:
        session = factory()
        try:
            barrier.wait(timeout=10)
            limits.enforce_research_start(session, workspace_id=workspace_id, user_id=None)
            session.commit()
            results.append("admitted")
        except limits.LimitExceeded:
            session.rollback()
            results.append("limited")
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert results.count("admitted") == 1
    assert results.count("limited") == 3


def test_ownership_claim_is_exclusive_on_postgres(pg_session):
    _session, factory = pg_session
    setup = factory()
    try:
        company = make_company(setup)
        run = ResearchRun(company_id=company.id, source_url="https://pg.test/", status="running")
        setup.add(run)
        setup.commit()
        run_id = run.id
    finally:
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

    threads = [threading.Thread(target=worker, args=(f"pg-worker-{index}",)) for index in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert results.count(True) == 1
    assert results.count(False) == 1


def test_concurrent_agent_checkpoints_keep_both_updates_on_postgres(pg_session):
    """The row lock must prevent lost JSON checkpoints between parallel agents."""
    from app.research import jobs

    _session, factory = pg_session
    setup = factory()
    try:
        company = make_company(setup)
        run = ResearchRun(
            company_id=company.id,
            source_url="https://acme.test/",
            status="running",
            worker_id="checkpoint-worker",
            lease_expires_at=utc_now() + timedelta(minutes=5),
        )
        setup.add(run)
        setup.commit()
        setup.refresh(run)
        run_id = run.id
    finally:
        setup.close()

    barrier = threading.Barrier(2)
    results: list[bool] = []

    def worker(key: str) -> None:
        barrier.wait(timeout=10)
        results.append(
            jobs.merge_agent_checkpoint(
                run_id,
                {"key": key, "status": "completed", "outputPersistedAt": "2026-01-01T00:00:00Z"},
                worker_id="checkpoint-worker",
                session_factory=factory,
            )
        )

    threads = [threading.Thread(target=worker, args=(key,)) for key in ("website", "news")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert results == [True, True]
    check = factory()
    try:
        keys = [entry["key"] for entry in (check.get(ResearchRun, run_id).config_json or {})["agents"]]
    finally:
        check.close()
    assert keys == ["website", "news"]


def test_concurrent_evidence_inserts_keep_one_row_on_postgres(pg_session):
    _session, factory = pg_session
    setup = factory()
    try:
        company = make_company(setup)
        run = ResearchRun(company_id=company.id, source_url="https://pg.test/", status="completed")
        setup.add(run)
        setup.flush()
        page = ResearchPage(
            run_id=run.id,
            url="https://pg.test/page",
            status="scanned",
            title="Page",
            extracted_text="Acme builds launch software for small teams. " * 4,
            word_count=32,
        )
        setup.add(page)
        setup.commit()
        run_id, page_id = run.id, page.id
    finally:
        setup.close()

    errors: list[Exception] = []
    ids: list[str] = []
    barrier = threading.Barrier(2)

    def worker() -> None:
        session = factory()
        try:
            barrier.wait(timeout=10)
            page_row = session.get(ResearchPage, page_id)
            run_row = session.get(ResearchRun, run_id)
            evidence = evidence_repository.create_page_evidence(session, run=run_row, page=page_row)
            session.commit()
            ids.append(evidence.id)
        except Exception as exc:  # pragma: no cover - surfaced by the assertion
            errors.append(exc)
            session.rollback()
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert errors == []
    assert len(set(ids)) == 1
    verify = factory()
    try:
        assert verify.execute(text("SELECT count(*) FROM evidence")).scalar_one() == 1
    finally:
        verify.close()


def test_rolling_window_expiry_on_postgres(pg_session, monkeypatch):
    session, _factory = pg_session
    monkeypatch.setattr(settings, "research_runs_per_workspace_per_day", 1)
    workspace = _workspace(session)
    session.add(
        UsageRecord(
            workspace_id=workspace.id,
            operation=limits.OPERATION_RESEARCH_RUN,
            quantity=1,
            created_at=utc_now().replace(microsecond=0) - limits.WINDOW - limits.WINDOW,
        )
    )
    session.commit()

    limits.enforce_research_start(session, workspace_id=workspace.id, user_id=None)
    session.commit()


def _run_alembic(database_url: str, *args: str) -> None:
    env = {**os.environ, "DATABASE_URL": database_url, "ENVIRONMENT": "test"}
    executable = Path(sys.executable).with_name("alembic.exe" if os.name == "nt" else "alembic")
    command = [str(executable)] if executable.exists() else [sys.executable, "-c", "from alembic.config import main; main()"]
    result = subprocess.run(
        [*command, *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, f"alembic {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}"


def _temporary_database(pg_engine) -> tuple[str, str]:
    admin_url = pg_engine.url.render_as_string(hide_password=False)
    database = f"growthos_audit_{os.urandom(3).hex()}"
    with pg_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f'CREATE DATABASE "{database}"'))
    return database, admin_url.rsplit("/", 1)[0] + f"/{database}"


def _drop_database(pg_engine, database: str) -> None:
    with pg_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{database}"'))


def test_stale_worker_cannot_write_after_postgres_takeover(pg_session):
    """After lease expiry + takeover, the old worker's writes must be refused."""
    from app.research import jobs
    from app.research.crawler import CrawledPage

    _session, factory = pg_session
    setup = factory()
    try:
        company = make_company(setup)
        run = ResearchRun(
            company_id=company.id,
            source_url="https://acme.test/",
            status="running",
            worker_id="worker-a",
            lease_expires_at=utc_now() - timedelta(seconds=1),
        )
        setup.add(run)
        setup.commit()
        setup.refresh(run)
        run_id = run.id
    finally:
        setup.close()

    takeover = factory()
    try:
        assert ownership.acquire(takeover, run_id, "worker-b") is True
        takeover.commit()
    finally:
        takeover.close()

    assert (
        jobs.merge_agent_checkpoint(
            run_id,
            {"key": "website", "status": "completed"},
            worker_id="worker-a",
            session_factory=factory,
        )
        is False
    )
    page = CrawledPage(
        url="https://acme.test/page",
        status="scanned",
        status_detail=None,
        title="Page",
        text="Acme builds workflow software for small teams. " * 4,
        word_count=32,
        duration_ms=1,
        summary="Acme builds workflow software for small teams.",
    )
    result = jobs.persist_agent_output(
        run_id, "website", [page], worker_id="worker-a", session_factory=factory
    )
    assert result["persisted"] is False

    check = factory()
    try:
        assert check.execute(
            text("SELECT count(*) FROM research_pages WHERE run_id = :run_id"), {"run_id": run_id}
        ).scalar_one() == 0
        assert (check.get(ResearchRun, run_id).config_json or {}).get("agents") in (None, [])
    finally:
        check.close()

    assert jobs.merge_agent_checkpoint(
        run_id,
        {"key": "website", "status": "completed"},
        worker_id="worker-b",
        session_factory=factory,
    )


def test_report_guard_rejects_stale_worker_on_postgres(pg_session, monkeypatch):
    from app.ai.client import StructuredResult, Usage
    from app.models import Evidence, IntelligenceReport
    from app.research import jobs, report as report_module
    from app.research.report import (
        IntelligenceReportDraft,
        ReportFinding,
        ReportGenerationError,
        ReportSections,
        generate_run_report,
    )

    _session, factory = pg_session
    setup = factory()
    try:
        company = make_company(setup)
        run = ResearchRun(
            company_id=company.id,
            source_url="https://pg.test/",
            status="running",
            worker_id="worker-a",
            lease_expires_at=utc_now() - timedelta(seconds=1),
        )
        setup.add(run)
        setup.flush()
        evidence = Evidence(
            run_id=run.id,
            company_id=company.id,
            source_url="https://pg.test/pricing",
            source_type="website",
            dimension="website",
            extracted_statement="The pricing page lists Pro at $49 per month.",
            classification="observed",
            verification_status="unverified",
        )
        setup.add(evidence)
        setup.commit()
        run_id, evidence_id = run.id, evidence.id
    finally:
        setup.close()

    takeover = factory()
    try:
        assert ownership.acquire(takeover, run_id, "worker-b") is True
        takeover.commit()
    finally:
        takeover.close()

    draft = IntelligenceReportDraft(
        executive_summary="Pro costs $49 per month.",
        sections=ReportSections(),
        findings=[
            ReportFinding(
                title="Recorded pricing",
                kind="fact",
                description="Pro costs $49 per month.",
                evidence_ids=[evidence_id],
                confidence=0.6,
            )
        ],
        confidence=0.5,
    )
    monkeypatch.setattr(
        report_module,
        "generate_structured",
        lambda *args, **kwargs: StructuredResult(draft, Usage(1, 1, "test-model"), "test-model"),
    )
    session = factory()
    try:
        run = session.get(ResearchRun, run_id)
        with pytest.raises(ReportGenerationError):
            generate_run_report(
                session,
                run,
                commit_guard=lambda db: jobs._lock_owned_run(db, run_id, "worker-a") is not None,
            )
        session.rollback()
        assert session.execute(
            text("SELECT count(*) FROM intelligence_reports WHERE run_id = :run_id"), {"run_id": run_id}
        ).scalar_one() == 0
    finally:
        session.close()


def test_retry_takeover_discards_write_on_postgres(pg_session, monkeypatch):
    from app.research import jobs
    from app.research.crawler import CrawledPage

    _session, factory = pg_session
    setup = factory()
    try:
        company = make_company(setup)
        run = ResearchRun(company_id=company.id, source_url="https://pg.test/", status="partially_completed")
        setup.add(run)
        setup.flush()
        page = ResearchPage(run_id=run.id, url="https://pg.test/retry-race", status="failed")
        setup.add(page)
        setup.commit()
        run_id, page_id, company_id = run.id, page.id, company.id
    finally:
        setup.close()

    monkeypatch.setattr(jobs, "SessionLocal", factory)
    monkeypatch.setattr(jobs, "threading", type("T", (), {"Thread": _SyncThread}))
    monkeypatch.setattr(
        jobs,
        "fetch_robots_policy",
        lambda url: type("P", (), {"allows": lambda self, target: True})(),
    )

    def fetch_with_takeover(url, **kwargs):
        session = factory()
        try:
            row = session.get(ResearchRun, run_id)
            row.worker_id = "worker-b"
            row.lease_expires_at = utc_now() + timedelta(minutes=5)
            session.commit()
        finally:
            session.close()
        return "<html><title>Retry</title><p>" + ("Acme builds workflow software. " * 8) + "</p></html>", url

    monkeypatch.setattr(jobs, "fetch_text", fetch_with_takeover)
    db = factory()
    try:
        jobs.retry_failed_page(db, run_id, page_id, company_id)
    finally:
        db.close()

    check = factory()
    try:
        stored = check.get(ResearchPage, page_id)
        assert stored.status == "pending"  # the stale retry wrote nothing
        assert stored.extracted_text is None
        assert check.get(ResearchRun, run_id).worker_id == "worker-b"
    finally:
        check.close()


def test_concurrent_platform_admin_bootstrap_on_postgres(pg_session):
    """The advisory lock + singleton marker admit exactly one bootstrap."""
    from app.core.exceptions import DomainValidationError
    from app.models import PlatformAdmin, PlatformAdminBootstrap
    from app.repositories import platform_admin_repository as admins

    _session, factory = pg_session
    setup = factory()
    try:
        workspace = Workspace(name="Admin Boot", slug=f"admin-boot-{os.urandom(3).hex()}")
        setup.add(workspace)
        setup.flush()
        users = [
            User(
                workspace_id=workspace.id,
                email=f"admin-{index}@example.test",
                display_name=f"Admin {index}",
                auth_provider="local",
                password_hash="not-used",
                is_active=True,
            )
            for index in range(2)
        ]
        setup.add_all(users)
        setup.commit()
        user_ids = [user.id for user in users]
    finally:
        setup.close()

    barrier = threading.Barrier(2)
    results: list[str] = []

    def worker(user_id: str) -> None:
        session = factory()
        try:
            barrier.wait(timeout=10)
            admins.bootstrap_platform_admin(session, user_id)
            results.append("granted")
        except DomainValidationError:
            session.rollback()
            results.append("refused")
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(user_id,)) for user_id in user_ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    verify = factory()
    try:
        grants = verify.query(PlatformAdmin).count()
        markers = verify.query(PlatformAdminBootstrap).count()
    finally:
        verify.close()

    assert results.count("granted") == 1
    assert results.count("refused") == 1
    assert grants == 1
    assert markers == 1


def test_migrations_upgrade_head_on_postgres(pg_engine):
    """Apply the real Alembic chain to a disposable PostgreSQL database."""
    database, target_url = _temporary_database(pg_engine)
    try:
        _run_alembic(target_url, "upgrade", "head")

        target = create_engine(target_url)
        try:
            inspector = inspect(target)
            assert "usage_records" in inspector.get_table_names()
            run_columns = {column["name"] for column in inspector.get_columns("research_runs")}
            assert {"worker_id", "lease_expires_at"} <= run_columns
            indexes = {index["name"]: index for index in inspector.get_indexes("intelligence_reports")}
            assert indexes["uq_intelligence_reports_run_id"]["unique"]
            evidence_indexes = {index["name"]: index for index in inspector.get_indexes("evidence")}
            assert evidence_indexes["uq_evidence_run_source"]["unique"]
        finally:
            target.dispose()
    finally:
        _drop_database(pg_engine, database)


def test_evidence_dedupe_migration_on_postgres(pg_engine):
    """The bounded dedupe migration on real PostgreSQL, with provenance."""
    import sqlalchemy as sa

    database, target_url = _temporary_database(pg_engine)
    try:
        _run_alembic(target_url, "upgrade", "20261207_research_run_ownership")
        engine = create_engine(target_url)
        try:
            metadata = sa.MetaData()
            workspaces = sa.Table("workspaces", metadata, autoload_with=engine)
            companies = sa.Table("companies", metadata, autoload_with=engine)
            research_runs = sa.Table("research_runs", metadata, autoload_with=engine)
            evidence = sa.Table("evidence", metadata, autoload_with=engine)
            now = utc_now()
            with engine.begin() as conn:
                conn.execute(workspaces.insert().values(id="ws-pg", name="PG", slug="ws-pg", created_at=now, updated_at=now))
                conn.execute(
                    companies.insert().values(
                        id="co-pg",
                        workspace_id="ws-pg",
                        name="PG Co",
                        website="",
                        is_active=True,
                        business_model="saas",
                        industry="",
                        business_stage="startup",
                        revenue_model="other",
                        company_description="",
                        target_audience="",
                        main_product_or_service="",
                        primary_market="",
                        created_at=now,
                        updated_at=now,
                    )
                )
                conn.execute(
                    research_runs.insert().values(
                        id="run-pg",
                        company_id="co-pg",
                        workspace_id="ws-pg",
                        source_url="https://pg.test/",
                        status="completed",
                        pages_scanned=0,
                        created_at=now,
                        updated_at=now,
                    )
                )
                conn.execute(
                    evidence.insert(),
                    [
                        {
                            "id": "pg-1",
                            "run_id": "run-pg",
                            "company_id": "co-pg",
                            "source_url": "https://pg.test/page",
                            "source_type": "website",
                            "supporting_excerpt": None,
                            "collected_at": now,
                            "dimension": "website",
                            "classification": "observed",
                            "verification_status": "unverified",
                            "reliability_json": {},
                            "created_at": now,
                            "updated_at": now,
                        },
                        {
                            "id": "pg-2",
                            "run_id": "run-pg",
                            "company_id": "co-pg",
                            "source_url": "https://pg.test/page",
                            "source_type": "website",
                            "supporting_excerpt": "rich excerpt",
                            "collected_at": now,
                            "dimension": "website",
                            "classification": "observed",
                            "verification_status": "unverified",
                            "reliability_json": {},
                            "created_at": now,
                            "updated_at": now,
                        },
                        {
                            "id": "pg-3",
                            "run_id": "run-pg",
                            "company_id": "co-pg",
                            "source_url": "https://pg.test/page",
                            "source_type": "website",
                            "supporting_excerpt": None,
                            "collected_at": now,
                            "dimension": "website",
                            "classification": "observed",
                            "verification_status": "unverified",
                            "reliability_json": {},
                            "created_at": now,
                            "updated_at": now,
                        },
                    ],
                )
        finally:
            engine.dispose()

        _run_alembic(target_url, "upgrade", "head")

        engine = create_engine(target_url)
        try:
            with engine.connect() as conn:
                rows = conn.execute(
                    sa.text("SELECT id, source_url, reliability_json FROM evidence ORDER BY id")
                ).all()
                assert len(rows) == 3  # nothing deleted
                urls = {row[0]: row[1] for row in rows}
                assert urls["pg-2"] == "https://pg.test/page"
                assert urls["pg-1"].startswith("https://pg.test/page#legacy-pg-1")
                assert urls["pg-3"].startswith("https://pg.test/page#legacy-pg-3")
                provenance = next(row[2] for row in rows if row[0] == "pg-1")
                assert provenance["deduplicatedFrom"] == "https://pg.test/page"
                assert provenance["duplicateOf"] == "pg-2"
                unique = conn.execute(
                    sa.text(
                        "SELECT indexdef FROM pg_indexes WHERE tablename='evidence' AND indexname='uq_evidence_run_source'"
                    )
                ).scalar_one()
                assert "UNIQUE" in unique
        finally:
            engine.dispose()
    finally:
        _drop_database(pg_engine, database)
