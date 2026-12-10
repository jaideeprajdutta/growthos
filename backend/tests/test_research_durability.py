"""Stage 1 durability regressions: persist-before-checkpoint, leases and resume state."""

import pytest
from datetime import timedelta
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select

from app.models import Evidence, ResearchPage, ResearchRun, utc_now
from app.research import jobs
from app.research.agents import _Pool
from app.research.crawler import CrawledPage
from tests.conftest import TestSessionLocal
from tests.helpers import make_company

WORKER = "test-worker"


class _SyncThread:
    def __init__(self, target=None, args=(), kwargs=None, daemon=False, name=""):
        self._target = target

    def start(self):
        if self._target is not None:
            self._target()

LONG_TEXT = (
    "Acme is a workflow platform for product teams. It helps teams plan work, "
    "track delivery and keep customers informed throughout the product lifecycle. "
    "The platform is used by engineering, design and product organisations."
)


def _crawled(url="https://8.8.8.8/pricing", **overrides):
    values = dict(
        url=url,
        status="scanned",
        status_detail=None,
        title="Pricing",
        text=LONG_TEXT,
        word_count=len(LONG_TEXT.split()),
        duration_ms=5,
        summary="Acme publishes a pricing page for product teams.",
        links=["https://8.8.8.8/about"],
    )
    values.update(overrides)
    return CrawledPage(**values)


def _run(db, company):
    run = ResearchRun(
        company_id=company.id,
        source_url="https://8.8.8.8/",
        status="running",
        worker_id=WORKER,
        lease_expires_at=utc_now() + timedelta(minutes=5),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def test_agent_output_is_durable_and_idempotent_before_checkpoint(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    run = _run(db, company)
    page = _crawled()

    first = jobs.persist_agent_output(run.id, "website", [page], worker_id=WORKER)
    second = jobs.persist_agent_output(run.id, "website", [page], worker_id=WORKER)

    assert first["persisted"] is True
    assert first["pages"] == 1
    assert first["evidence"] == 1
    assert second["persisted"] is True
    session = TestSessionLocal()
    try:
        pages = session.execute(select(ResearchPage).where(ResearchPage.run_id == run.id)).scalars().all()
        evidence = session.execute(select(Evidence).where(Evidence.run_id == run.id)).scalars().all()
        assert len(pages) == 1
        assert len(evidence) == 1
        assert pages[0].links_json == ["https://8.8.8.8/about"]
        assert pages[0].agent_key == "website"
    finally:
        session.close()


def test_lost_lease_blocks_output_and_checkpoint_writes(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    run = _run(db, company)

    result = jobs.persist_agent_output(
        run.id, "website", [_crawled()], worker_id=WORKER, lease_guard=lambda: False
    )
    assert result["persisted"] is False
    merged = jobs.merge_agent_checkpoint(
        run.id,
        {"key": "website", "status": "completed"},
        worker_id=WORKER,
        lease_guard=lambda: False,
    )
    assert merged is False

    session = TestSessionLocal()
    try:
        assert session.execute(select(ResearchPage).where(ResearchPage.run_id == run.id)).scalars().all() == []
        assert (session.get(ResearchRun, run.id).config_json or {}).get("agents") in (None, [])
    finally:
        session.close()


def test_concurrent_checkpoint_merges_are_serialised(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    run = _run(db, company)

    assert jobs.merge_agent_checkpoint(
        run.id, {"key": "website", "status": "completed", "outputPersistedAt": "x"}, worker_id=WORKER
    )
    assert jobs.merge_agent_checkpoint(
        run.id, {"key": "news", "status": "completed", "outputPersistedAt": "y"}, worker_id=WORKER
    )

    db.expire_all()
    keys = [entry["key"] for entry in (db.get(ResearchRun, run.id).config_json or {})["agents"]]
    assert keys == ["website", "news"]


def test_stale_worker_cannot_write_after_a_takeover(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    run = _run(db, company)
    # Simulate another worker acquiring the run after the lease expired.
    run.worker_id = "new-worker"
    run.lease_expires_at = utc_now() + timedelta(minutes=5)
    db.commit()

    assert (
        jobs.merge_agent_checkpoint(
            run.id, {"key": "website", "status": "completed"}, worker_id=WORKER
        )
        is False
    )
    assert jobs.persist_agent_output(run.id, "website", [_crawled()], worker_id=WORKER)["persisted"] is False

    session = TestSessionLocal()
    try:
        assert session.execute(select(ResearchPage).where(ResearchPage.run_id == run.id)).scalars().all() == []
        assert (session.get(ResearchRun, run.id).config_json or {}).get("agents") in (None, [])
    finally:
        session.close()

    assert (
        jobs.merge_agent_checkpoint(
            run.id, {"key": "website", "status": "completed"}, worker_id="new-worker"
        )
        is True
    )


def test_research_pages_are_unique_per_run_and_url(db):
    company = make_company(db)
    run = _run(db, company)
    db.add(ResearchPage(run_id=run.id, url="https://8.8.8.8/dup", status="scanned"))
    db.commit()
    db.add(ResearchPage(run_id=run.id, url="https://8.8.8.8/dup", status="failed"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_resumed_pool_rehydrates_text_and_links_without_duplicates():
    prior = _crawled()
    pool = _Pool(
        "https://8.8.8.8/",
        max_pages=10,
        time_budget_seconds=5,
        fetcher=lambda url: ("", url),
        robots=lambda url: None,
        extractor=lambda raw, url: None,
        discover=lambda name, url: None,
        prior_pages=[(prior, "website")],
    )
    assert pool.pages_for("website")[0].text == LONG_TEXT
    assert pool.pages_for("website")[0].links == ["https://8.8.8.8/about"]

    pool.register(prior, "news")
    assert len(pool.pages_for("website")) == 1
    assert pool.pages_for("news") == []


def test_output_is_persisted_even_when_the_checkpoint_write_fails(db, monkeypatch):
    from app.research.agents import AgentOutcome, ResearchOutcome

    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    run = _run(db, company)
    run.worker_id = None
    run.lease_expires_at = None
    db.commit()
    page = _crawled("https://8.8.8.8/crash-window")
    outcome = ResearchOutcome(
        pages=[(page, "website")],
        agents=[AgentOutcome(key="website", label="Company website", status="completed", pages=1)],
    )
    monkeypatch.setattr(jobs, "run_research", lambda url, **kwargs: outcome)
    # Simulate the crash window: output persistence succeeds, checkpoint does not.
    monkeypatch.setattr(jobs, "merge_agent_checkpoint", lambda *args, **kwargs: False)

    jobs._execute_run(run.id)

    session = TestSessionLocal()
    try:
        pages = session.execute(select(ResearchPage).where(ResearchPage.run_id == run.id)).scalars().all()
        evidence = session.execute(select(Evidence).where(Evidence.run_id == run.id)).scalars().all()
        assert [row.url for row in pages] == ["https://8.8.8.8/crash-window"]
        assert len(evidence) == 1
        agents = (session.get(ResearchRun, run.id).config_json or {}).get("agents") or []
        assert not any(entry.get("status") == "completed" for entry in agents)
    finally:
        session.close()


def test_user_safe_error_detail_never_leaks_internal_text():
    from types import SimpleNamespace

    from app.ai.client import AIError
    from app.research.errors import user_safe_detail

    assert user_safe_detail(ValueError("Disallowed by robots.txt.")) == "Disallowed by robots.txt."
    leaked = user_safe_detail(RuntimeError("internal C:\\secret path sk-abc123 token"))
    assert "secret" not in leaked
    assert "sk-abc" not in leaked
    assert "C:\\" not in leaked
    assert user_safe_detail(AIError("provider body sk-secret", 500)).startswith("The AI step")
    assert user_safe_detail(SimpleNamespace(status_code=503)) == "The source returned HTTP 503."


def test_mid_run_takeover_prevents_finalisation_and_page_writes(db, monkeypatch):
    from app.research.agents import AgentOutcome, ResearchOutcome

    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/", status="pending")
    db.add(run)
    db.commit()
    db.refresh(run)
    run_id = run.id
    page = _crawled("https://8.8.8.8/takeover")

    def fake_run_research(url, **kwargs):
        # Another worker takes ownership while the agents are still running.
        session = TestSessionLocal()
        try:
            row = session.get(ResearchRun, run_id)
            row.worker_id = "new-worker"
            row.lease_expires_at = utc_now() + timedelta(minutes=5)
            row.status = "running"
            session.commit()
        finally:
            session.close()
        return ResearchOutcome(
            pages=[(page, "website")],
            agents=[AgentOutcome(key="website", label="Company website", status="completed", pages=1)],
        )

    monkeypatch.setattr(jobs, "run_research", fake_run_research)

    jobs._execute_run(run_id)

    session = TestSessionLocal()
    try:
        row = session.get(ResearchRun, run_id)
        assert row.worker_id == "new-worker"
        assert row.status == "running"
        assert row.finished_at is None
        assert session.execute(select(ResearchPage).where(ResearchPage.run_id == run_id)).scalars().all() == []
        agents = (row.config_json or {}).get("agents") or []
        assert not any(entry.get("status") == "completed" for entry in agents)
    finally:
        session.close()


def test_report_commit_guard_blocks_persistence_after_a_takeover(db, monkeypatch):
    from app.ai.client import StructuredResult, Usage
    from app.models import IntelligenceReport
    from app.research import report as report_module
    from app.research.report import (
        IntelligenceReportDraft,
        ReportFinding,
        ReportGenerationError,
        ReportSections,
        generate_run_report,
    )

    company = make_company(db)
    run = _run(db, company)
    evidence = Evidence(
        run_id=run.id,
        company_id=company.id,
        source_url="https://8.8.8.8/pricing",
        source_type="website",
        dimension="website",
        extracted_statement="The pricing page lists Pro at $49 per month.",
        classification="observed",
        verification_status="unverified",
    )
    db.add(evidence)
    db.commit()
    db.refresh(evidence)

    draft = IntelligenceReportDraft(
        executive_summary="Pro costs $49 per month.",
        sections=ReportSections(),
        findings=[
            ReportFinding(
                title="Recorded pricing",
                kind="fact",
                description="Pro costs $49 per month.",
                evidence_ids=[evidence.id],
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
    # Ownership moves to another worker before the report transaction.
    run.worker_id = "new-worker"
    run.lease_expires_at = utc_now() + timedelta(minutes=5)
    db.commit()

    with pytest.raises(ReportGenerationError, match="ownership changed"):
        generate_run_report(
            db,
            run,
            commit_guard=lambda session: jobs._lock_owned_run(session, run.id, WORKER) is not None,
        )

    assert db.execute(select(IntelligenceReport).where(IntelligenceReport.run_id == run.id)).scalars().all() == []


def test_retry_discards_its_result_after_a_takeover_during_fetch(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "threading", type("T", (), {"Thread": _SyncThread}))
    monkeypatch.setattr(jobs, "fetch_robots_policy", lambda url: type("P", (), {"allows": lambda self, target: True})())
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/", status="partially_completed")
    db.add(run)
    db.flush()
    page = ResearchPage(run_id=run.id, url="https://8.8.8.8/retry-takeover", status="failed")
    db.add(page)
    db.commit()

    def fetch_with_takeover(url, **kwargs):
        session = TestSessionLocal()
        try:
            row = session.get(ResearchRun, run.id)
            row.worker_id = "new-worker"
            row.lease_expires_at = utc_now() + timedelta(minutes=5)
            session.commit()
        finally:
            session.close()
        return "<html><title>Retry</title><p>" + LONG_TEXT + "</p></html>", url

    monkeypatch.setattr(jobs, "fetch_text", fetch_with_takeover)

    jobs.retry_failed_page(db, run.id, page.id, company.id)

    db.expire_all()
    stored = db.get(ResearchPage, page.id)
    assert stored.status == "pending"  # the stale retry wrote nothing
    assert stored.extracted_text is None


def test_should_stop_halts_further_work():
    pool = _Pool(
        "https://8.8.8.8/",
        max_pages=10,
        time_budget_seconds=5,
        fetcher=lambda url: ("", url),
        robots=lambda url: None,
        extractor=lambda raw, url: None,
        discover=lambda name, url: None,
        should_stop=lambda: True,
    )
    assert pool.has_budget() is False
    assert pool.claim("https://8.8.8.8/next") is False
    assert pool.fetch("https://8.8.8.8/next", "news") is None
