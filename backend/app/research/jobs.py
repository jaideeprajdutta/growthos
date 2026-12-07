"""Research job execution — persistent state machine with background threads.

States: pending → running → completed / partially_completed / failed.
Failed pages can be retried via ``retry_failed_page``. Interrupted runs are
marked failed on startup so the UI never polls a dead job forever.
"""

import logging
import threading
import time

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.exceptions import DuplicateError, NotFoundError
from app.db.session import SessionLocal
from app.models import ResearchPage, ResearchRun, User, utc_now
from app.repositories import evidence_repository
from app.research.agents import AGENT_BY_KEY, run_research
from app.research.crawler import crawl_site
from app.research.extractor import extract_page_content
from app.research.robots import fetch_robots_policy
from app.research.url_safety import fetch_text
from app.services import analytics_service

logger = logging.getLogger("growthos.research")

ACTIVE_STATUSES = ("pending", "running")
MIN_EVIDENCE_WORDS = 20
MIN_EVIDENCE_CHARS = 120
INTERRUPTED_MESSAGE = "Research was interrupted by a server restart. Start a new run."


def _crawl_for_agents(url: str, **_: object):
    """Adapter so ``jobs.crawl_site`` stays the single crawl entry point.

    The test suite patches ``jobs.crawl_site``; routing through it keeps that
    patch point working while the agents pass their own budget options.
    """
    return crawl_site(url)


def recover_interrupted_runs() -> int:
    """Mark jobs left pending/running by a previous process as failed."""
    db = SessionLocal()
    try:
        result = db.execute(
            update(ResearchRun)
            .where(ResearchRun.status.in_(ACTIVE_STATUSES))
            .values(status="failed", error_message=INTERRUPTED_MESSAGE, finished_at=utc_now())
        )
        db.commit()
        count = result.rowcount or 0
        if count:
            logger.warning("Marked %s interrupted research run(s) as failed", count)
        return count
    finally:
        db.close()


def start_research_job(
    company_id: str,
    source_url: str,
    requested_by_user_id: str | None = None,
    workspace_id: str | None = None,
) -> str:
    """Create a ``pending`` ResearchRun and start background execution; returns the run id."""
    db = SessionLocal()
    try:
        active = db.execute(
            select(ResearchRun).where(
                ResearchRun.company_id == company_id,
                ResearchRun.status.in_(ACTIVE_STATUSES),
            )
        ).scalars().first()
        if active is not None:
            raise DuplicateError("A research run is already in progress for this company.")

        run = ResearchRun(
            company_id=company_id,
            source_url=source_url,
            status="pending",
            pages_scanned=0,
            requested_by_user_id=requested_by_user_id,
            workspace_id=workspace_id,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        thread = threading.Thread(target=_execute_run, args=(run.id,), daemon=True, name=f"research-{run.id[:8]}")
        thread.start()
        logger.info("Research run %s started for company %s at %s", run.id[:8], company_id[:8], source_url)
        return run.id
    finally:
        db.close()


def _execute_run(run_id: str) -> None:
    db = SessionLocal()
    try:
        run = db.get(ResearchRun, run_id)
        if run is None or run.status in ("completed", "partially_completed", "failed"):
            return
        run.status = "running"
        run.started_at = utc_now()
        db.commit()
        try:
            outcome = run_research(run.source_url, crawler=_crawl_for_agents)
            pages = [page for page, _agent in outcome.pages]
            agent_by_url = {page.url: agent for page, agent in outcome.pages}
            run.config_json = {"agents": [agent.as_dict() for agent in outcome.agents]}
            run.pages_scanned = len(pages)
            scanned = 0
            failed = 0
            for crawled in pages:
                agent_key = agent_by_url.get(crawled.url)
                page_row = ResearchPage(
                    run_id=run.id,
                    url=crawled.url,
                    status=crawled.status,
                    status_detail=crawled.status_detail,
                    title=crawled.title,
                    extracted_text=crawled.text,
                    word_count=crawled.word_count,
                    extracted_at=utc_now() if crawled.status == "scanned" else None,
                    duration_ms=crawled.duration_ms,
                )
                db.add(page_row)
                db.flush()
                if crawled.status == "scanned":
                    scanned += 1
                    if crawled.word_count >= MIN_EVIDENCE_WORDS and len(crawled.text or "") >= MIN_EVIDENCE_CHARS:
                        evidence_repository.create_page_evidence(
                            db,
                            run=run,
                            page=page_row,
                            statement=crawled.summary,
                            source_type=AGENT_BY_KEY[agent_key].source_type if agent_key else "website",
                            agent=agent_key,
                        )
                else:
                    failed += 1
                db.commit()
            if not pages or scanned == 0:
                run.status = "failed"
                run.error_message = "No pages could be fetched."
            elif failed > 0:
                run.status = "partially_completed"
                run.error_message = f"{failed} of {len(pages)} pages could not be scanned."
            else:
                run.status = "completed"
                run.error_message = None
        except Exception as exc:
            logger.exception("Research run %s failed", run_id[:8])
            run.status = "failed"
            run.error_message = str(exc)[:2000]
        run.finished_at = utc_now()
        db.commit()
        if run.status in ("completed", "partially_completed") and run.requested_by_user_id and run.workspace_id:
            user = db.get(User, run.requested_by_user_id)
            if user is not None:
                analytics_service.track_record(
                    db,
                    user,
                    run.workspace_id,
                    "research_completed",
                    run.id,
                    {
                        "companyId": run.company_id,
                        "researchRunId": run.id,
                        "status": run.status,
                    },
                )
    finally:
        db.close()


def _refresh_run_status(db: Session, run: ResearchRun) -> None:
    pages = db.execute(select(ResearchPage).where(ResearchPage.run_id == run.id)).scalars().all()
    run.pages_scanned = len(pages)
    scanned = sum(1 for page in pages if page.status == "scanned")
    failed = sum(1 for page in pages if page.status == "failed")
    pending = sum(1 for page in pages if page.status in ("pending", "running"))
    if not pages or scanned == 0:
        run.status = "failed"
        run.error_message = "No pages could be fetched."
    elif pending:
        run.status = "running"
        run.error_message = None
    elif failed:
        run.status = "partially_completed"
        run.error_message = f"{failed} of {len(pages)} pages could not be scanned."
    else:
        run.status = "completed"
        run.error_message = None
    run.finished_at = utc_now() if run.status != "running" else None


def retry_failed_page(db: Session, run_id: str, page_id: str, company_id: str) -> ResearchPage:
    """Reset a page, re-fetch it in a background thread, then refresh the run state."""
    run = db.get(ResearchRun, run_id)
    if run is None or run.company_id != company_id:
        raise NotFoundError(f"Research run {run_id} not found.")
    page = db.get(ResearchPage, page_id)
    if page is None or page.run_id != run_id:
        raise NotFoundError(f"Research page {page_id} not found.")

    page.status = "pending"
    page.status_detail = None
    page.extracted_text = None
    page.word_count = 0
    page.extracted_at = None
    page.duration_ms = None
    evidence_repository.delete_page_evidence(db, run_id, page.url)
    run.status = "running"
    run.finished_at = None
    run.error_message = None
    db.commit()

    def _retry() -> None:
        db2 = SessionLocal()
        try:
            page2 = db2.get(ResearchPage, page_id)
            run2 = db2.get(ResearchRun, run_id)
            if page2 is None or run2 is None:
                return
            started = time.perf_counter()
            try:
                if not fetch_robots_policy(page2.url).allows(page2.url):
                    raise ValueError("Disallowed by robots.txt.")
                raw_text, final_url = fetch_text(page2.url)
                extracted = extract_page_content(raw_text, final_url)
                page2.status = "scanned"
                page2.status_detail = None
                page2.title = extracted.title or None
                page2.extracted_text = extracted.text or None
                page2.word_count = len(extracted.text.split())
                page2.extracted_at = utc_now()
                page2.duration_ms = int((time.perf_counter() - started) * 1000)
                db2.commit()
                if page2.word_count >= MIN_EVIDENCE_WORDS and len(extracted.text or "") >= MIN_EVIDENCE_CHARS:
                    evidence_repository.create_page_evidence(
                        db2, run=run2, page=page2, statement=extracted.summary
                    )
            except Exception as exc:
                page2.status = "failed"
                page2.status_detail = str(exc)[:500] or "Fetch failed."
            _refresh_run_status(db2, run2)
            db2.commit()
        finally:
            db2.close()

    threading.Thread(target=_retry, daemon=True, name=f"retry-{page_id[:8]}").start()
    return page
