"""Research job lifecycle and retry tests (app/research/jobs.py)."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.core.exceptions import DomainValidationError, DuplicateError, NotFoundError
from app.research.agents import ResearchOutcome
from app.models import Evidence, ResearchPage, ResearchRun, utc_now
from app.research.discovery import DiscoveryResult
from app.research import jobs
from app.research.crawler import CrawledPage
from app.research.robots import RobotsPolicy
from tests.conftest import TestSessionLocal
from tests.helpers import make_company

TERMINAL_STATUSES = ("completed", "partially_completed", "failed")
LONG_TEXT = (
    "Acme is a workflow platform for product teams. It helps teams plan work, "
    "track delivery and keep customers informed throughout the product lifecycle. "
    "The platform is used by engineering, design and product organisations."
)


def _crawled(url, status="scanned", text=LONG_TEXT, summary="Acme is a workflow platform for product teams."):
    return CrawledPage(
        url=url,
        status=status,
        status_detail=None if status == "scanned" else "boom",
        title="Acme" if status == "scanned" else None,
        text=text if status == "scanned" else None,
        summary=summary if status == "scanned" else None,
        word_count=len((text or "").split()),
        duration_ms=12,
    )


def _make_run(db):
    company = make_company(db)
    db.close()
    session = TestSessionLocal()
    run = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/")
    session.add(run)
    session.commit()
    session.refresh(run)
    run_id = run.id
    session.close()
    return company, run_id


def test_start_research_job_creates_pending_run(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "_execute_run", lambda run_id: None)
    company = make_company(db)
    db.close()
    run_id = jobs.start_research_job(company.id, "https://8.8.8.8/")
    session = TestSessionLocal()
    try:
        run = session.get(ResearchRun, run_id)
        assert run is not None
        assert run.company_id == company.id
        assert run.source_url == "https://8.8.8.8/"
        assert run.status == "pending"
    finally:
        session.close()


def test_start_research_job_rejects_duplicate_active_run(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    session = TestSessionLocal()
    session.add(
        ResearchRun(
            company_id=company.id,
            source_url="https://8.8.8.8/",
            status="running",
            worker_id="live-worker",
            lease_expires_at=utc_now() + timedelta(minutes=5),
        )
    )
    session.commit()
    session.close()
    db.close()
    with pytest.raises(DuplicateError):
        jobs.start_research_job(company.id, "https://8.8.8.8/")


def test_two_companies_can_run_concurrently_and_the_workspace_cap_applies(db, monkeypatch):
    from app.core.config import settings
    from app.services.limits import LimitExceeded

    class _NoopThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "threading", type("T", (), {"Thread": _NoopThread}))
    monkeypatch.setattr(settings, "max_concurrent_research", 2)
    companies = [make_company(db, name=f"Concurrent {index}") for index in range(3)]

    jobs.start_research_job(companies[0].id, "https://8.8.8.8/", workspace_id=companies[0].workspace_id)
    jobs.start_research_job(companies[1].id, "https://8.8.8.8/", workspace_id=companies[1].workspace_id)
    with pytest.raises(LimitExceeded):
        jobs.start_research_job(companies[2].id, "https://8.8.8.8/", workspace_id=companies[2].workspace_id)



def test_execute_run_completed(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company, run_id = _make_run(db)

    pages = [_crawled("https://8.8.8.8/")]
    monkeypatch.setattr(jobs, "crawl_site", lambda url, **kwargs: pages)
    jobs._execute_run(run_id)

    session = TestSessionLocal()
    try:
        run = session.get(ResearchRun, run_id)
        assert run.status == "completed"
        assert run.pages_scanned == 1
        assert run.started_at is not None and run.finished_at is not None
        rows = session.execute(select(ResearchPage).where(ResearchPage.run_id == run_id)).scalars().all()
        assert [r.url for r in rows] == ["https://8.8.8.8/"]
        assert rows[0].status == "scanned"
        assert rows[0].word_count > 20
        evidence = session.execute(select(Evidence).where(Evidence.company_id == company.id)).scalars().all()
        assert len(evidence) == 1
        assert evidence[0].dimension == "website"
        assert evidence[0].classification == "observed"
        assert evidence[0].extracted_statement == "Acme is a workflow platform for product teams."
    finally:
        session.close()


def test_execute_run_skips_evidence_for_thin_pages(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company, run_id = _make_run(db)

    monkeypatch.setattr(jobs, "crawl_site", lambda url, **kwargs: [_crawled("https://8.8.8.8/login", text="Log in", summary="")])
    jobs._execute_run(run_id)

    session = TestSessionLocal()
    try:
        assert session.get(ResearchRun, run_id).status == "completed"
        evidence = session.execute(select(Evidence).where(Evidence.company_id == company.id)).scalars().all()
        assert evidence == []
    finally:
        session.close()


def test_execute_run_failed_when_no_pages(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    _, run_id = _make_run(db)

    monkeypatch.setattr(jobs, "crawl_site", lambda url, **kwargs: [])
    jobs._execute_run(run_id)

    session = TestSessionLocal()
    try:
        run = session.get(ResearchRun, run_id)
        assert run.status == "failed"
        assert "No pages" in run.error_message
    finally:
        session.close()


def test_execute_run_failed_when_every_page_fails(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    _, run_id = _make_run(db)

    monkeypatch.setattr(jobs, "crawl_site", lambda url, **kwargs: [_crawled("https://8.8.8.8/", status="failed")])
    jobs._execute_run(run_id)

    session = TestSessionLocal()
    try:
        run = session.get(ResearchRun, run_id)
        assert run.status == "failed"
        assert "No pages" in run.error_message
    finally:
        session.close()


def test_execute_run_marks_partially_completed(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    _, run_id = _make_run(db)

    pages = [
        _crawled("https://8.8.8.8/"),
        _crawled("https://8.8.8.8/bad", status="failed"),
    ]
    monkeypatch.setattr(jobs, "crawl_site", lambda url, **kwargs: pages)
    jobs._execute_run(run_id)

    session = TestSessionLocal()
    try:
        run = session.get(ResearchRun, run_id)
        assert run.status == "partially_completed"
        assert "1 of 2" in run.error_message
    finally:
        session.close()


def test_retry_is_rejected_while_another_worker_owns_the_run(db):
    company = make_company(db)
    run = ResearchRun(
        company_id=company.id,
        source_url="https://8.8.8.8/",
        status="running",
        worker_id="live-worker",
        lease_expires_at=utc_now() + timedelta(minutes=5),
    )
    db.add(run)
    db.flush()
    page = ResearchPage(run_id=run.id, url="https://8.8.8.8/race", status="failed")
    db.add(page)
    db.commit()

    with pytest.raises(DomainValidationError, match="still active"):
        jobs.retry_failed_page(db, run.id, page.id, company.id)

    db.refresh(page)
    assert page.status == "failed"


def test_retry_releases_its_lease_when_finished(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "threading", type("T", (), {"Thread": _SyncThread}))
    monkeypatch.setattr(jobs, "fetch_robots_policy", lambda url: RobotsPolicy(parser=None, allow_all=True))
    monkeypatch.setattr(jobs, "fetch_text", lambda url, **kwargs: ("<html><title>Retry</title></html>", url))
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/", status="partially_completed")
    db.add(run)
    db.flush()
    page = ResearchPage(run_id=run.id, url="https://8.8.8.8/retry-lease", status="failed")
    db.add(page)
    db.commit()

    jobs.retry_failed_page(db, run.id, page.id, company.id)

    db.expire_all()
    refreshed = db.get(ResearchRun, run.id)
    assert refreshed.worker_id is None
    assert refreshed.lease_expires_at is None


def test_start_recovers_a_stale_run_for_the_same_company(db, monkeypatch):
    class _NoopThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "threading", type("T", (), {"Thread": _NoopThread}))
    company = make_company(db)
    stale = ResearchRun(
        company_id=company.id,
        source_url="https://8.8.8.8/",
        status="running",
        worker_id="dead-worker",
        lease_expires_at=utc_now() - timedelta(seconds=1),
        config_json={"agents": [{"key": "website", "status": "running"}]},
    )
    db.add(stale)
    db.commit()
    stale_id = stale.id

    new_id = jobs.start_research_job(company.id, "https://8.8.8.8/", workspace_id=company.workspace_id)

    db.expire_all()
    assert db.get(ResearchRun, stale_id).status == "paused"
    assert db.get(ResearchRun, new_id) is not None


def test_recover_interrupted_runs_marks_active_jobs_failed(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    company = make_company(db)
    session = TestSessionLocal()
    pending = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/", status="pending")
    running = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/", status="running")
    completed = ResearchRun(company_id=company.id, source_url="https://8.8.8.8/", status="completed")
    session.add_all([pending, running, completed])
    session.commit()
    ids = (pending.id, running.id, completed.id)
    session.close()
    db.close()

    assert jobs.recover_interrupted_runs() == 2
    session = TestSessionLocal()
    try:
        assert session.get(ResearchRun, ids[0]).status == "failed"
        assert session.get(ResearchRun, ids[1]).status == "failed"
        assert session.get(ResearchRun, ids[2]).status == "completed"
        assert "interrupted" in session.get(ResearchRun, ids[0]).error_message.lower()
    finally:
        session.close()


class _SyncThread:
    """Deterministic stand-in for threading.Thread: runs the target immediately."""

    def __init__(self, target=None, args=(), kwargs=None, daemon=False, name=""):
        self._target = target

    def start(self):
        if self._target is not None:
            self._target()


def test_retry_failed_page_rescans(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    # Run the retry thread synchronously so final state is deterministic (no DB polling races).
    monkeypatch.setattr(jobs, "threading", type("FakeThreading", (), {"Thread": _SyncThread}))
    company, run_id = _make_run(db)
    session = TestSessionLocal()
    page = ResearchPage(run_id=run_id, url="https://8.8.8.8/retry", status="failed", status_detail="earlier failure")
    session.add(page)
    session.commit()
    session.refresh(page)
    page_id = page.id
    session.close()

    def fetch_text(url, **kwargs):
        html = (
            "<html><head><title>Retry Page</title>"
            "<meta name='description' content='Acme helps product teams plan and ship software with less overhead.'>"
            "</head><body><main><p>" + LONG_TEXT + "</p></main></body></html>"
        )
        return html, url

    monkeypatch.setattr(jobs, "fetch_text", fetch_text)
    monkeypatch.setattr(jobs, "fetch_robots_policy", lambda url: RobotsPolicy(parser=None, allow_all=True))
    with patch.object(jobs, "crawl_site", return_value=[]):
        jobs.retry_failed_page(db, run_id, page_id, company.id)

    db.expire_all()
    page = db.get(ResearchPage, page_id)
    assert page.status == "scanned"
    assert page.title == "Retry Page"
    assert page.extracted_text

    run = db.get(ResearchRun, run_id)
    assert run.status == "completed"

    session = TestSessionLocal()
    try:
        evidence = session.execute(
            select(Evidence).where(Evidence.source_url == "https://8.8.8.8/retry", Evidence.company_id == company.id)
        ).scalars().all()
        assert len(evidence) == 1
        assert "product teams" in evidence[0].extracted_statement
    finally:
        session.close()

@pytest.fixture(autouse=True)
def _offline_discovery(monkeypatch):
    """Keep job tests hermetic: no external search or RSS requests."""
    monkeypatch.setattr(jobs, "discover_sources", lambda company, url: DiscoveryResult())
    # No AI in tests: report generation is exercised separately in test_research_report.py.
    monkeypatch.setattr(jobs, "get_ai_client", lambda: None)



# --- Batch 3: persistent recovery and safe resumption -----------------------


class _SyncThread:
    def __init__(self, target=None, args=(), daemon=None, name=None):
        self._target = target
        self._args = args

    def start(self):
        self._target(*self._args)


def _make_run_with_status(db, *, status, agents, workspace_id=None):
    company = make_company(db)
    db.close()
    session = TestSessionLocal()
    run = ResearchRun(
        company_id=company.id,
        source_url="https://8.8.8.8/",
        status=status,
        config_json={"agents": agents},
        workspace_id=workspace_id,
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    run_id = run.id
    session.close()
    return company, run_id


def _resume(monkeypatch, run_id, company_id, *, outcome=None):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "threading", type("T", (), {"Thread": _SyncThread}))
    captured = {}

    def fake_run_research(url, **kwargs):
        captured.update(kwargs)
        return outcome or ResearchOutcome()

    monkeypatch.setattr(jobs, "run_research", fake_run_research)
    monkeypatch.setattr(jobs, "discover_sources", lambda company, url: DiscoveryResult())
    session = TestSessionLocal()
    try:
        jobs.resume_run(session, run_id, company_id)
    finally:
        session.close()
    return captured


def test_recover_pauses_run_with_saved_agent_state(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    _company, run_id = _make_run_with_status(db, status="running", agents=[{"key": "website", "status": "completed"}])

    jobs.recover_interrupted_runs()

    session = TestSessionLocal()
    try:
        run = session.get(ResearchRun, run_id)
        assert run.status == "paused"
        assert "paused" in (run.error_message or "").lower()
    finally:
        session.close()


def test_recover_leaves_completed_runs_alone(db, monkeypatch):
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    _company, run_id = _make_run_with_status(db, status="completed", agents=[{"key": "website", "status": "completed"}])

    jobs.recover_interrupted_runs()

    session = TestSessionLocal()
    try:
        assert session.get(ResearchRun, run_id).status == "completed"
    finally:
        session.close()


def test_resume_skips_completed_agents_and_reuses_pages(db, monkeypatch):
    company, run_id = _make_run_with_status(
        db,
        status="paused",
        agents=[
            {"key": "website", "status": "completed", "outputPersistedAt": "2026-01-01T00:00:00Z"},
            {"key": "news", "status": "failed"},
        ],
    )
    session = TestSessionLocal()
    try:
        session.add(ResearchPage(run_id=run_id, url="https://8.8.8.8/seen", status="scanned", word_count=5))
        session.commit()
    finally:
        session.close()

    captured = _resume(monkeypatch, run_id, company.id)

    assert captured["completed_agents"] == {"website"}
    assert "https://8.8.8.8/seen" in captured["known_urls"]
    assert captured["on_agent_done"] is not None


def test_resume_reruns_a_legacy_completed_agent_without_a_durability_marker(db, monkeypatch):
    company, run_id = _make_run_with_status(
        db,
        status="paused",
        agents=[{"key": "website", "status": "completed"}],
    )
    session = TestSessionLocal()
    try:
        session.add(
            ResearchPage(
                run_id=run_id,
                url="https://8.8.8.8/legacy",
                status="scanned",
                extracted_text="Legacy pricing page text.",
                word_count=10,
                links_json=["https://8.8.8.8/pricing"],
            )
        )
        session.commit()
    finally:
        session.close()

    captured = _resume(monkeypatch, run_id, company.id)

    assert captured["completed_agents"] == set()
    prior = captured["prior_pages"]
    assert len(prior) == 1
    assert prior[0][0].text == "Legacy pricing page text."
    assert prior[0][0].links == ["https://8.8.8.8/pricing"]


def test_resume_does_not_duplicate_pages_or_evidence(db, monkeypatch):
    company, run_id = _make_run_with_status(db, status="paused", agents=[{"key": "news", "status": "failed"}])
    session = TestSessionLocal()
    try:
        run = session.get(ResearchRun, run_id)
        page = ResearchPage(run_id=run_id, url="https://8.8.8.8/dup", status="scanned", word_count=40)
        session.add(page)
        session.flush()
        session.add(Evidence(run_id=run_id, company_id=company.id, source_url="https://8.8.8.8/dup", source_type="website", dimension="website"))
        session.commit()
    finally:
        session.close()

    dupe = _crawled("https://8.8.8.8/dup")
    _resume(monkeypatch, run_id, company.id, outcome=ResearchOutcome(pages=[(dupe, "news")]))

    session = TestSessionLocal()
    try:
        pages = session.execute(select(ResearchPage).where(ResearchPage.run_id == run_id)).scalars().all()
        evidence = session.execute(select(Evidence).where(Evidence.run_id == run_id)).scalars().all()
        assert len(pages) == 1
        assert len(evidence) == 1
    finally:
        session.close()


def test_resume_claims_the_run_once(db, monkeypatch):
    company, run_id = _make_run_with_status(db, status="paused", agents=[{"key": "news", "status": "failed"}])
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    calls = []
    monkeypatch.setattr(jobs, "_execute_run", lambda run_id, resumed=False: calls.append((run_id, resumed)))
    session = TestSessionLocal()
    try:
        jobs.resume_run(session, run_id, company.id)
        with pytest.raises(DomainValidationError):
            jobs.resume_run(session, run_id, company.id)
    finally:
        session.close()
    assert calls == [(run_id, True)]


def test_resume_rejects_another_workspace(db, monkeypatch):
    company, run_id = _make_run_with_status(db, status="paused", agents=[{"key": "news", "status": "failed"}])
    foreign = make_company(db, name="Foreign Co", website="https://other.test")
    session = TestSessionLocal()
    try:
        with pytest.raises(NotFoundError):
            jobs.resume_run(session, run_id, foreign.id)
    finally:
        session.close()


def test_report_generation_runs_after_resumed_research(db, monkeypatch):
    company, run_id = _make_run_with_status(db, status="paused", agents=[{"key": "news", "status": "failed"}])
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "threading", type("T", (), {"Thread": _SyncThread}))
    monkeypatch.setattr(jobs, "discover_sources", lambda company, url: DiscoveryResult())
    monkeypatch.setattr(jobs, "run_research", lambda url, **kwargs: ResearchOutcome(pages=[(_crawled("https://8.8.8.8/ok"), "news")]))
    monkeypatch.setattr(jobs, "get_ai_client", lambda: object())
    generated = []
    monkeypatch.setattr(jobs, "generate_run_report", lambda db, run, **kwargs: generated.append(run.id) or type("R", (), {"id": "rep-1"})())
    session = TestSessionLocal()
    try:
        jobs.resume_run(session, run_id, company.id)
    finally:
        session.close()
    assert generated == [run_id]


def test_report_failure_records_a_safe_reason(db, monkeypatch):
    from app.research.report import ReportValidationError

    company, run_id = _make_run_with_status(db, status="paused", agents=[{"key": "news", "status": "failed"}])
    monkeypatch.setattr(jobs, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(jobs, "threading", type("T", (), {"Thread": _SyncThread}))
    monkeypatch.setattr(jobs, "discover_sources", lambda company, url: DiscoveryResult())
    monkeypatch.setattr(
        jobs,
        "run_research",
        lambda url, **kwargs: ResearchOutcome(pages=[(_crawled("https://8.8.8.8/fail-report"), "news")]),
    )
    monkeypatch.setattr(jobs, "get_ai_client", lambda: object())

    def reject(*args, **kwargs):
        raise ReportValidationError(
            "internal detail that must not reach users",
            fingerprints=[
                {"scope": "summary:executive_summary", "claimClass": "numeric", "numericTokens": ["1e+03|mo"]}
            ],
        )

    monkeypatch.setattr(jobs, "generate_run_report", reject)
    session = TestSessionLocal()
    try:
        jobs.resume_run(session, run_id, company.id)
    finally:
        session.close()

    session = TestSessionLocal()
    try:
        report_state = (session.get(ResearchRun, run_id).config_json or {})["report"]
    finally:
        session.close()
    assert report_state["status"] == "failed"
    assert report_state["reason"] == "validation"
    assert report_state["detail"] == "Report generation failed. The research evidence is safe."
    assert report_state["claimFingerprints"] == [
        {"scope": "summary:executive_summary", "claimClass": "numeric", "numericTokens": ["1e+03|mo"]}
    ]
    assert "internal detail" not in str(report_state)
