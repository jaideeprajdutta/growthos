"""Stage 1 integration audit: report uniqueness, concurrency and idempotency."""

import threading

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.ai.client import Usage
from app.core.exceptions import DomainValidationError
from app.models import (
    Base,
    Company,
    Evidence,
    IntelligenceReport,
    ResearchPage,
    ResearchRun,
    UsageRecord,
    Workspace,
)
from app.repositories import company_repository
from app.research import jobs
from app.research.agents import AgentOutcome, ResearchOutcome
from app.research.discovery import DiscoveryResult
from app.research.report import SECTION_NAMES, generate_run_report
from tests.conftest import TestSessionLocal
from tests.helpers import make_company


class BarrierClient:
    """AI stub that makes two generators finish their AI phase together."""

    provider = "fake"

    def __init__(self, barrier: threading.Barrier, evidence_id: str):
        self.barrier = barrier
        self.evidence_id = evidence_id
        self.calls = 0
        self._lock = threading.Lock()

    def generate_json(self, schema, prompt, system_prompt=None, timeout=60.0):
        with self._lock:
            self.calls += 1
        self.barrier.wait(timeout=20)
        return (
            {
                "executive_summary": "Acme sells launch software.",
                "sections": {name: "Covered by evidence." for name in SECTION_NAMES},
                "findings": [
                    {
                        "title": "Launch focus",
                        "kind": "fact",
                        "description": "Acme sells launch software.",
                        "evidence_ids": [self.evidence_id],
                        "confidence": 0.7,
                    }
                ],
                "confidence": 0.6,
                "evidence_limitations": [],
            },
            Usage(input_tokens=10, output_tokens=20, model="fake-model"),
        )


def _file_session_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'audit.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    return sessionmaker(autoflush=False, autocommit=False, bind=engine), engine


def _setup_run(factory) -> tuple[str, str]:
    session = factory()
    try:
        company = make_company(session)
        run = ResearchRun(company_id=company.id, source_url="https://acme.test/", status="completed")
        session.add(run)
        session.flush()
        evidence = Evidence(
            run_id=run.id,
            company_id=company.id,
            source_url="https://acme.test/page",
            source_type="website",
            dimension="website",
            extracted_statement="Acme sells launch software.",
            supporting_excerpt="Acme excerpt " * 20,
        )
        session.add(evidence)
        session.commit()
        return run.id, evidence.id
    finally:
        session.close()


def test_agent_checkpoints_survive_the_final_run_commit(db, monkeypatch):
    """Regression: the worker used to write a stale config back over checkpoints."""
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    db.close()
    session = TestSessionLocal()
    run = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/")
    session.add(run)
    session.commit()
    run_id = run.id
    session.close()

    def fake_run_research(url, **kwargs):
        # A checkpoint committed by a different session while the run executes.
        checkpoint = TestSessionLocal()
        try:
            current = checkpoint.get(ResearchRun, run_id)
            current.config_json = {
                "agents": [
                    {"key": "website", "status": "completed", "pages": 2},
                    {"key": "competitors", "status": "running"},
                ]
            }
            checkpoint.commit()
        finally:
            checkpoint.close()
        return ResearchOutcome(
            pages=[],
            discovery=DiscoveryResult(providers=[{"provider": "company-sitemap", "status": "completed", "hits": 1}]),
        )

    monkeypatch.setattr(jobs, "run_research", fake_run_research)
    monkeypatch.setattr(jobs, "get_ai_client", lambda: None)

    jobs._execute_run(run_id)

    session = TestSessionLocal()
    try:
        stored = session.get(ResearchRun, run_id)
        entries = {entry["key"]: entry for entry in stored.config_json["agents"]}
        assert entries["website"]["status"] == "completed"
        # A terminal run may never leave an agent running.
        assert entries["competitors"]["status"] == "failed"
        assert "worker ended" in entries["competitors"]["detail"]
        assert stored.config_json["discovery"]["providers"][0]["provider"] == "company-sitemap"
    finally:
        session.close()


def test_execute_run_reconciles_missing_agent_checkpoints(db, monkeypatch):
    """A lost mid-run checkpoint is repaired from the actual agent outcome."""
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    db.close()
    session = TestSessionLocal()
    run = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/")
    session.add(run)
    session.commit()
    run_id = run.id
    session.close()

    outcome = ResearchOutcome(
        pages=[],
        agents=[
            AgentOutcome(
                key="competitors",
                label="Competitors",
                status="skipped",
                detail="No competitor sources were discoverable.",
            )
        ],
    )
    monkeypatch.setattr(jobs, "run_research", lambda url, **kwargs: outcome)
    monkeypatch.setattr(jobs, "get_ai_client", lambda: None)

    jobs._execute_run(run_id)

    session = TestSessionLocal()
    try:
        stored = session.get(ResearchRun, run_id)
        entry = next(item for item in stored.config_json["agents"] if item["key"] == "competitors")
        assert entry["status"] == "skipped"
        assert "No competitor sources" in entry["detail"]
    finally:
        session.close()


def test_delete_company_releases_usage_run_links(tmp_path):
    """Regression: the usage FK made company deletion fail on PostgreSQL."""
    engine = create_engine(f"sqlite:///{tmp_path / 'fk.db'}")

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory = sessionmaker(autoflush=False, autocommit=False, bind=engine)
    session = factory()
    try:
        workspace = Workspace(name="FK Workspace", slug="fk-workspace")
        session.add(workspace)
        session.flush()
        company = Company(
            workspace_id=workspace.id,
            name="FK Co",
            website="https://fk.test",
            is_active=True,
            business_model="saas",
        )
        session.add(company)
        session.flush()
        run = ResearchRun(
            company_id=company.id,
            workspace_id=workspace.id,
            source_url="https://fk.test/",
            status="completed",
        )
        session.add(run)
        session.flush()
        session.add(UsageRecord(workspace_id=workspace.id, operation="research_run", research_run_id=run.id))
        session.commit()
        company_id, workspace_id = company.id, workspace.id

        company_repository.delete_company(session, company_id, workspace_id)

        assert session.get(Company, company_id) is None
        record = session.execute(select(UsageRecord)).scalar_one()
        # Accounting survives; only the run link is released.
        assert record.research_run_id is None
        assert record.workspace_id == workspace_id
    finally:
        session.close()
        engine.dispose()


def test_retry_refuses_a_scanned_page_and_keeps_its_data(db):
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://acme.test/", status="completed")
    db.add(run)
    db.flush()
    page = ResearchPage(
        run_id=run.id,
        url="https://acme.test/ok",
        status="scanned",
        extracted_text="Keep this extracted text.",
        word_count=5,
    )
    db.add(page)
    db.commit()
    db.refresh(page)

    with pytest.raises(DomainValidationError):
        jobs.retry_failed_page(db, run.id, page.id, company.id)

    db.refresh(page)
    assert page.status == "scanned"
    assert page.extracted_text == "Keep this extracted text."


def test_one_report_per_research_run_is_enforced_by_the_database(db):
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://acme.test/", status="completed")
    db.add(run)
    db.commit()
    db.refresh(run)
    db.add(IntelligenceReport(company_id=company.id, run_id=run.id, version=1, sections={}))
    db.commit()

    db.add(IntelligenceReport(company_id=company.id, run_id=run.id, version=2, sections={}))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_legacy_reports_without_a_run_stay_allowed(db):
    company = make_company(db)
    db.add(IntelligenceReport(company_id=company.id, run_id=None, version=1, sections={}))
    db.add(IntelligenceReport(company_id=company.id, run_id=None, version=2, sections={}))
    db.commit()

    assert len(db.execute(select(IntelligenceReport)).scalars().all()) == 2


def test_concurrent_report_generation_creates_one_report(tmp_path):
    """Two workers generate at once; the unique run link makes the loser return the winner's report."""
    factory, engine = _file_session_factory(tmp_path)
    run_id, evidence_id = _setup_run(factory)
    barrier = threading.Barrier(2)
    client = BarrierClient(barrier, evidence_id)
    results: list[str] = []
    errors: list[Exception] = []

    def worker() -> None:
        session = factory()
        try:
            run = session.get(ResearchRun, run_id)
            report = generate_run_report(session, run, client=client, retries=1)
            results.append(report.id)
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
    assert len(results) == 2
    assert len(set(results)) == 1  # both callers got the same persisted report
    verify = factory()
    try:
        stored = verify.execute(select(IntelligenceReport).where(IntelligenceReport.run_id == run_id)).scalars().all()
        assert len(stored) == 1
    finally:
        verify.close()
        engine.dispose()


def test_company_report_never_reuses_or_detaches_a_research_report(db, monkeypatch):
    """Company-level and run-scoped reports are separate namespaces."""
    from app.ai.client import StructuredResult, Usage
    from app.intelligence.report import generate_intelligence_report
    from app.intelligence.schemas import IntelligenceReportPayload

    monkeypatch.setattr(
        "app.intelligence.report.generate_structured",
        lambda *args, **kwargs: StructuredResult(
            result=IntelligenceReportPayload(), usage=Usage(model="fake-model"), model="fake-model"
        ),
    )
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://acme.test/", status="completed")
    db.add(run)
    db.commit()
    db.refresh(run)
    research_report = IntelligenceReport(
        company_id=company.id,
        run_id=run.id,
        version=1,
        sections={"company_overview": "Run-scoped research text."},
    )
    db.add(research_report)
    db.commit()

    first = generate_intelligence_report(db, company.id)
    second = generate_intelligence_report(db, company.id, force_refresh=True)

    assert first.id != second.id
    assert first.run_id is None and second.run_id is None
    db.refresh(research_report)
    assert research_report.run_id == run.id  # never detached by the company path
    assert len(db.execute(select(IntelligenceReport)).scalars().all()) == 3
