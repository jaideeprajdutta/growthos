"""Research job execution — persistent state machine with background threads.

States: pending → running → completed / partially_completed / failed.
Failed pages can be retried via ``retry_failed_page``. Interrupted runs are
marked failed on startup so the UI never polls a dead job forever.
"""

import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.ai.service import get_ai_client
from app.ai.vision import build_vision_analyzer
from app.core.exceptions import DomainValidationError, DuplicateError, NotFoundError
from app.db.session import SessionLocal
from app.models import Company, Evidence, ResearchPage, ResearchRun, User, utc_now
from app.repositories import evidence_repository
from app.research.agents import AGENTS, AGENT_BY_KEY, run_research
from app.research.crawler import crawl_site
from app.research.discovery import discover_sources
from app.research import ownership
from app.research.extractor import extract_page_content
from app.research.report import generate_run_report
from app.research.robots import fetch_robots_policy
from app.research.url_safety import fetch_text
from app.services import analytics_service, limits

logger = logging.getLogger("growthos.research")

ACTIVE_STATUSES = ("pending", "running")
TERMINAL_STATUSES = ("completed", "partially_completed", "failed")
MIN_EVIDENCE_WORDS = 20
MIN_EVIDENCE_CHARS = 120
INTERRUPTED_MESSAGE = "Research was interrupted by a server restart. Start a new run."
PAUSED_MESSAGE = "Research was paused by a server restart. Resume it to continue where it stopped."


def _crawl_for_agents(url: str, **options: object):
    """Adapter so ``jobs.crawl_site`` stays the single crawl entry point.

    The test suite patches ``jobs.crawl_site``; routing through it keeps that
    patch point working while the agents' page/time budget is passed through
    instead of being silently discarded.
    """
    allowed = {
        key: value
        for key, value in options.items()
        if key in ("max_pages", "max_depth", "time_budget_seconds")
    }
    return crawl_site(url, **allowed)


def recover_interrupted_runs() -> int:
    """Recover only runs that have no live worker lease.

    A healthy worker in another process renews its lease, so its run is left
    alone. Runs with saved agent progress become ``paused`` (resumable); legacy
    runs without progress fail. Completed runs are never touched.
    """
    db = SessionLocal()
    try:
        run_ids = db.execute(select(ResearchRun.id).where(ResearchRun.status.in_(ACTIVE_STATUSES))).scalars().all()
        paused = 0
        failed = 0
        for run_id in run_ids:
            # Row lock serialises this with a concurrent ownership claim on
            # PostgreSQL; SQLite ignores FOR UPDATE (single-writer anyway).
            run = db.execute(
                select(ResearchRun).where(ResearchRun.id == run_id).with_for_update()
            ).scalar_one_or_none()
            if run is None or run.status not in ACTIVE_STATUSES:
                continue
            if ownership.has_live_lease(run):
                continue  # another process is actively working: never pause it
            if (run.config_json or {}).get("agents"):
                run.status = "paused"
                run.error_message = PAUSED_MESSAGE
                # An agent interrupted mid-flight is not running any more.
                # Mark it pending so the UI stays truthful and resume runs it.
                state = dict(run.config_json or {})
                state["agents"] = [
                    {
                        **entry,
                        "status": "pending",
                        "detail": "Interrupted by a server restart; will run on resume.",
                        "completedAt": entry.get("completedAt"),
                    }
                    if isinstance(entry, dict) and entry.get("status") == "running"
                    else entry
                    for entry in state.get("agents", [])
                ]
                run.config_json = state
                paused += 1
            else:
                run.status = "failed"
                run.error_message = INTERRUPTED_MESSAGE
                failed += 1
            run.worker_id = None
            run.lease_expires_at = None
            run.finished_at = utc_now()
        db.commit()
        if paused or failed:
            logger.warning("Recovered interrupted research runs: %s paused, %s failed", paused, failed)
        return paused + failed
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
            # Claimed before the worker thread starts, so startup recovery in
            # another process cannot mistake the fresh run for an abandoned one.
            worker_id=ownership.current_worker_id(),
            lease_expires_at=ownership.lease_deadline(),
        )
        db.add(run)
        db.flush()
        if workspace_id is not None:
            # The limit check, usage record and run row commit together, so
            # the advisory lock covers the whole decision.
            try:
                limits.enforce_research_start(
                    db,
                    workspace_id=workspace_id,
                    user_id=requested_by_user_id,
                    research_run_id=run.id,
                    company_id=company_id,
                )
            except (limits.LimitExceeded, DuplicateError):
                db.rollback()
                raise
        db.commit()
        db.refresh(run)
        thread = threading.Thread(target=_execute_run, args=(run.id,), daemon=True, name=f"research-{run.id[:8]}")
        thread.start()
        logger.info("Research run %s started for company %s at %s", run.id[:8], company_id[:8], source_url)
        return run.id
    finally:
        db.close()


def resume_run(
    db: Session,
    run_id: str,
    company_id: str,
    workspace_id: str | None = None,
    requested_by_user_id: str | None = None,
) -> ResearchRun:
    """Restart a paused run, skipping agents that already completed.

    The paused -> running transition is a single conditional UPDATE, so two
    concurrent resume requests (even in different server processes) cannot both
    start a worker: only one statement can match the row.
    """
    run = db.get(ResearchRun, run_id)
    if run is None or run.company_id != company_id:
        raise NotFoundError(f"Research run {run_id} not found.")
    if workspace_id is not None and run.workspace_id not in (None, workspace_id):
        raise NotFoundError(f"Research run {run_id} not found.")
    if run.status != "paused" or not (run.config_json or {}).get("agents"):
        raise DomainValidationError("Only a paused research run with saved progress can be resumed.")

    if workspace_id is not None:
        # A resume does not consume another daily research unit (the run was
        # counted at start) but it must still respect the concurrency ceiling.
        limits.enforce_research_resume(
            db,
            workspace_id=workspace_id,
            user_id=requested_by_user_id,
            research_run_id=run_id,
            company_id=company_id,
        )

    claimed = db.execute(
        update(ResearchRun)
        .where(ResearchRun.id == run_id, ResearchRun.status == "paused")
        .values(
            status="running",
            error_message=None,
            finished_at=None,
            # The resume itself is the atomic ownership claim.
            worker_id=ownership.current_worker_id(),
            lease_expires_at=ownership.lease_deadline(),
        )
    ).rowcount
    if not claimed:
        # A concurrent resume won; discard this request's usage audit row.
        db.rollback()
        raise DuplicateError("This research run is already running.")
    db.commit()

    threading.Thread(
        target=_execute_run,
        args=(run_id, True),
        daemon=True,
        name=f"research-resume-{run_id[:8]}",
    ).start()
    logger.info("Research run %s resumed", run_id[:8])
    db.refresh(run)
    return run


def _execute_run(run_id: str, resumed: bool = False) -> None:
    db = SessionLocal()
    worker_id = ownership.current_worker_id()
    heartbeat: ownership.LeaseHeartbeat | None = None
    owned = False
    try:
        # Atomic ownership claim: a second process (or duplicate thread) must
        # never execute this run. Existing unowned runs are claimed here too.
        if not ownership.acquire(db, run_id, worker_id):
            db.rollback()
            logger.info("Research run %s is owned by another worker; skipping", run_id[:8])
            return
        db.commit()
        owned = True
        heartbeat = ownership.LeaseHeartbeat(run_id, worker_id, SessionLocal).start()

        run = db.get(ResearchRun, run_id)
        if run is None or run.status in TERMINAL_STATUSES:
            return
        if not resumed:
            run.status = "running"
            run.started_at = utc_now()
        else:
            run.started_at = run.started_at or utc_now()
        db.commit()

        config = dict(run.config_json or {})
        persisted_agents = {
            entry.get("key"): entry
            for entry in config.get("agents", [])
            if isinstance(entry, dict) and entry.get("key")
        }
        # A resumed run skips finished agents and pages a previous execution
        # already collected.
        completed_agents = {key for key, entry in persisted_agents.items() if entry.get("status") == "completed"}
        known_urls = set(
            db.execute(select(ResearchPage.url).where(ResearchPage.run_id == run.id)).scalars().all()
        )

        def _merge_agent(entry: dict) -> None:
            """Persist one agent entry immediately, merging with earlier agents.

            A checkpoint failure is logged, never raised: it must not abort the
            agents or discard the pages they already fetched.
            """
            session = SessionLocal()
            try:
                current = session.get(ResearchRun, run_id)
                if current is None:
                    return
                state = dict(current.config_json or {})
                entries = {
                    item.get("key"): item
                    for item in state.get("agents", [])
                    if isinstance(item, dict) and item.get("key")
                }
                entries[entry["key"]] = entry
                state["agents"] = [entries[agent.key] for agent in AGENTS if agent.key in entries]
                current.config_json = state
                session.commit()
            except Exception:
                session.rollback()
                logger.exception("Could not persist research agent checkpoint %s", entry.get("key"))
            finally:
                session.close()

        def checkpoint_started(spec) -> None:
            """Record that an agent really started, so the UI never guesses."""
            _merge_agent(
                {
                    "key": spec.key,
                    "label": spec.label,
                    "status": "running",
                    "pages": 0,
                    "external": 0,
                    "images": 0,
                    "detail": None,
                    "durationMs": None,
                    "startedAt": utc_now().isoformat(),
                    "completedAt": None,
                }
            )

        def checkpoint(outcome) -> None:
            """Persist one agent's finished state immediately."""
            finished_at = utc_now()
            _merge_agent(
                {
                    **outcome.as_dict(),
                    "startedAt": (finished_at - timedelta(milliseconds=outcome.duration_ms)).isoformat(),
                    "completedAt": finished_at.isoformat(),
                }
            )

        def finalize_agent_states() -> None:
            """No agent may stay ``running`` once the run has stopped executing."""
            session = SessionLocal()
            try:
                current = session.get(ResearchRun, run_id)
                if current is None:
                    return
                state = dict(current.config_json or {})
                entries = state.get("agents") or []
                changed = False
                finalized = []
                for entry in entries:
                    if isinstance(entry, dict) and entry.get("status") == "running":
                        entry = {
                            **entry,
                            "status": "failed",
                            "detail": "The worker ended before this agent reported completion.",
                            "completedAt": utc_now().isoformat(),
                        }
                        changed = True
                    finalized.append(entry)
                if changed:
                    state["agents"] = finalized
                    current.config_json = state
                    session.commit()
            except Exception:
                session.rollback()
                logger.exception("Could not finalize agent states for run %s", run_id[:8])
            finally:
                session.close()

        ai_guard = (
            limits.ai_usage_guard(run.workspace_id, run.requested_by_user_id)
            if run.workspace_id
            else None
        )

        try:
            company = db.get(Company, run.company_id)
            outcome = run_research(
                run.source_url,
                crawler=_crawl_for_agents,
                company_name=company.name if company is not None else None,
                discover=discover_sources,
                completed_agents=completed_agents,
                known_urls=known_urls,
                on_agent_done=checkpoint,
                on_agent_started=checkpoint_started,
                # Optional: None when no provider is configured or none of the
                # configured models can see images. Text research continues.
                vision_analyzer=build_vision_analyzer(get_ai_client(), usage_guard=ai_guard),
            )
            # Reconcile with the actual outcomes: a checkpoint write can fail
            # mid-run, and the run must still end with the true agent statuses.
            for agent_outcome in outcome.agents:
                checkpoint(agent_outcome)
            finalize_agent_states()
            pages = [page for page, _agent in outcome.pages]
            agent_by_url = {page.url: agent for page, agent in outcome.pages}
            if outcome.discovery is not None:
                # Agent checkpoints were committed by other sessions while we
                # ran. Reload first, or this write would erase them.
                db.refresh(run, ["config_json"])
                config = dict(run.config_json or {})
                config["discovery"] = {
                    "providers": outcome.discovery.providers,
                    "urls": outcome.discovery.urls,
                    "diversity": outcome.discovery.diversity,
                }
                run.config_json = config
            for crawled in pages:
                if crawled.url in known_urls:
                    # Never re-record a page (or duplicate its evidence) when a
                    # resumed run sees a URL collected earlier.
                    continue
                known_urls.add(crawled.url)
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
                    has_text_evidence = (
                        crawled.word_count >= MIN_EVIDENCE_WORDS
                        and len(crawled.text or "") >= MIN_EVIDENCE_CHARS
                    )
                    if has_text_evidence or crawled.image_analyses:
                        evidence_repository.create_page_evidence(
                            db,
                            run=run,
                            page=page_row,
                            statement=crawled.summary,
                            source_type=AGENT_BY_KEY[agent_key].source_type if agent_key else "website",
                            agent=agent_key,
                            discovery=crawled.discovery,
                            image_analyses=crawled.image_analyses or None,
                            image_analysis_detail=crawled.vision_detail,
                            # Image-only pages are interpretations, never
                            # textual observations.
                            classification="observed" if has_text_evidence else "interpreted",
                        )
                db.commit()
            # Status reflects everything collected for the run, not just this
            # execution, so a resumed run that adds nothing new stays accurate.
            total_pages = db.execute(
                select(func.count(ResearchPage.id)).where(ResearchPage.run_id == run.id)
            ).scalar() or 0
            scanned_pages = db.execute(
                select(func.count(ResearchPage.id)).where(
                    ResearchPage.run_id == run.id, ResearchPage.status == "scanned"
                )
            ).scalar() or 0
            run.pages_scanned = total_pages
            failed_pages = total_pages - scanned_pages
            if total_pages == 0 or scanned_pages == 0:
                run.status = "failed"
                run.error_message = "No pages could be fetched."
            elif failed_pages > 0:
                run.status = "partially_completed"
                run.error_message = f"{failed_pages} of {total_pages} pages could not be scanned."
            else:
                run.status = "completed"
                run.error_message = None
        except Exception as exc:
            logger.exception("Research run %s failed", run_id[:8])
            # A database error leaves the session unusable: roll back, then
            # record the failure on a fresh load so completed work stays.
            db.rollback()
            run = db.get(ResearchRun, run_id) or run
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

        if run.status in ("completed", "partially_completed") and get_ai_client() is not None:
            # Best effort: the research result is already committed above, so a
            # failed report never discards collected evidence.
            config = dict(run.config_json or {})
            try:
                if ai_guard is not None:
                    report = generate_run_report(db, run, usage_guard=ai_guard)
                else:
                    report = generate_run_report(db, run)
                config["report"] = {"status": "generated", "reportId": report.id}
            except Exception as exc:
                db.rollback()
                logger.warning("Report generation failed for run %s: %s", run_id[:8], exc)
                config["report"] = {"status": "failed", "detail": str(exc)[:300]}
                run = db.get(ResearchRun, run_id) or run
            run.config_json = config
            db.commit()
    finally:
        if heartbeat is not None:
            heartbeat.stop()
        if owned:
            try:
                ownership.release(db, run_id, worker_id)
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Could not release the research lease for %s", run_id[:8])
        db.close()


def _refresh_run_status(db: Session, run: ResearchRun) -> None:
    pages = db.execute(select(ResearchPage).where(ResearchPage.run_id == run.id)).scalars().all()
    run.pages_scanned = len(pages)
    scanned = sum(1 for page in pages if page.status == "scanned")
    failed = sum(1 for page in pages if page.status == "failed")
    pending = sum(1 for page in pages if page.status in ("pending", "running"))
    if not pages:
        run.status = "failed"
        run.error_message = "No pages could be fetched."
    elif pending:
        # Pending pages may still succeed; do not call the run failed early.
        run.status = "running"
        run.error_message = None
    elif scanned == 0:
        run.status = "failed"
        run.error_message = "No pages could be fetched."
    elif failed:
        run.status = "partially_completed"
        run.error_message = f"{failed} of {len(pages)} pages could not be scanned."
    else:
        run.status = "completed"
        run.error_message = None
    run.finished_at = utc_now() if run.status != "running" else None


def retry_failed_page(db: Session, run_id: str, page_id: str, company_id: str) -> ResearchPage:
    """Re-fetch a failed page in the background without discarding old data.

    The failed -> pending transition is a single conditional UPDATE, so two
    retry submissions cannot both start a worker. Extracted text and evidence
    are kept until the re-fetch actually succeeds.
    """
    run = db.get(ResearchRun, run_id)
    if run is None or run.company_id != company_id:
        raise NotFoundError(f"Research run {run_id} not found.")
    page = db.get(ResearchPage, page_id)
    if page is None or page.run_id != run_id:
        raise NotFoundError(f"Research page {page_id} not found.")

    claimed = db.execute(
        update(ResearchPage)
        .where(ResearchPage.id == page_id, ResearchPage.status == "failed")
        .values(status="pending", status_detail=None)
    ).rowcount
    if not claimed:
        db.rollback()
        raise DomainValidationError("Only a failed research page can be retried.")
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
            existing = db2.execute(
                select(Evidence).where(Evidence.run_id == run_id, Evidence.source_url == page2.url)
            ).scalar_one_or_none()
            reliability = (existing.reliability_json or {}) if existing is not None else {}
            provenance = {
                "source_type": existing.source_type if existing is not None else "website",
                "agent": reliability.get("agent"),
                "discovery": reliability.get("discovery"),
                "image_analyses": reliability.get("imageAnalysis"),
                "image_analysis_detail": reliability.get("imageAnalysisDetail"),
            }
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
                        db2,
                        run=run2,
                        page=page2,
                        statement=extracted.summary,
                        **provenance,
                    )
            except Exception as exc:
                page2.status = "failed"
                page2.status_detail = str(exc)[:500] or "Fetch failed."
            _refresh_run_status(db2, run2)
            db2.commit()
        except Exception:
            # A background retry must never surface as an unhandled thread
            # exception (e.g. the page/company was deleted while it ran).
            db2.rollback()
            logger.exception("Retry worker failed for page %s", page_id[:8])
        finally:
            db2.close()

    threading.Thread(target=_retry, daemon=True, name=f"retry-{page_id[:8]}").start()
    return page
