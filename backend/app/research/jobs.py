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

from app.ai.client import AIError
from app.ai.service import get_ai_client
from app.ai.vision import build_vision_analyzer
from app.core.exceptions import DomainValidationError, DuplicateError, NotFoundError
from app.db.session import SessionLocal
from app.models import Company, Evidence, ResearchPage, ResearchRun, User, utc_now
from app.repositories import evidence_repository
from app.research.agents import AGENTS, AGENT_BY_KEY, run_research
from app.research.crawler import crawl_site
from app.research.crawler import CrawledPage
from app.research.discovery import discover_sources
from app.research import ownership
from app.research.errors import user_safe_detail
from app.research.extractor import extract_page_content
from app.research.report import ReportGenerationError, ReportValidationError, generate_run_report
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


def persist_agent_output(
    run_id: str,
    agent_key: str,
    crawled_pages: list,
    *,
    worker_id: str | None = None,
    session_factory=None,
    lease_guard=None,
) -> dict:
    """Persist one agent's pages and evidence and verify they are durable.

    The caller may mark the agent completed only when ``persisted`` is True.
    Ownership is verified in the same transaction (a shared row lock keeps a
    takeover from committing underneath us). Persistence is idempotent: an
    existing page row is reused and evidence is upserted on its unique
    (run_id, source_url) key.
    """
    if lease_guard is not None and not lease_guard():
        return {
            "persisted": False,
            "pages": 0,
            "evidence": 0,
            "detail": "Worker no longer owns this run; nothing was written.",
        }
    if not worker_id:
        return {
            "persisted": False,
            "pages": 0,
            "evidence": 0,
            "detail": "No worker identity; nothing was written.",
        }
    unique: dict[str, object] = {}
    for page in crawled_pages or []:
        unique.setdefault(page.url, page)
    if not unique:
        return {"persisted": True, "pages": 0, "evidence": 0, "detail": None}

    session = (session_factory or SessionLocal)()
    try:
        # FOR SHARE holds ownership stable until this transaction commits; a
        # takeover UPDATE must wait. SQLite ignores the lock (single writer).
        run = session.execute(
            select(ResearchRun)
            .where(
                ResearchRun.id == run_id,
                ResearchRun.worker_id == worker_id,
                ResearchRun.lease_expires_at > utc_now(),
            )
            .with_for_update(read=True)
        ).scalar_one_or_none()
        if run is None:
            session.rollback()
            return {
                "persisted": False,
                "pages": 0,
                "evidence": 0,
                "detail": "This worker no longer owns the run; nothing was written.",
            }
        expected_evidence = 0
        for page in unique.values():
            page_row = session.execute(
                select(ResearchPage).where(
                    ResearchPage.run_id == run_id, ResearchPage.url == page.url
                )
            ).scalar_one_or_none()
            values = {
                "status": page.status,
                "status_detail": page.status_detail,
                "title": page.title,
                "extracted_text": page.text,
                "word_count": page.word_count,
                "duration_ms": page.duration_ms,
                "agent_key": agent_key,
                "links_json": page.links or None,
            }
            if page.status == "scanned":
                values["extracted_at"] = utc_now()
            if page_row is None:
                page_row = ResearchPage(run_id=run_id, url=page.url, **values)
                try:
                    with session.begin_nested():
                        session.add(page_row)
                        session.flush()
                except IntegrityError:
                    # Another agent persisted the same URL first: reuse it.
                    page_row = session.execute(
                        select(ResearchPage).where(
                            ResearchPage.run_id == run_id, ResearchPage.url == page.url
                        )
                    ).scalar_one()
            else:
                # Never downgrade a scanned page; fill missing provenance.
                for field, value in values.items():
                    if field == "status" and page_row.status == "scanned":
                        continue
                    if getattr(page_row, field, None) in (None, "") and value not in (None, ""):
                        setattr(page_row, field, value)
                if page_row.agent_key is None:
                    page_row.agent_key = agent_key
                if not page_row.links_json and page.links:
                    page_row.links_json = page.links

            has_text_evidence = (
                page.word_count >= MIN_EVIDENCE_WORDS and len(page.text or "") >= MIN_EVIDENCE_CHARS
            )
            if page.status == "scanned" and (has_text_evidence or page.image_analyses):
                expected_evidence += 1
                source_type = AGENT_BY_KEY[agent_key].source_type if agent_key in AGENT_BY_KEY else "website"
                evidence_repository.create_page_evidence(
                    session,
                    run=run,
                    page=page_row,
                    statement=page.summary,
                    source_type=source_type,
                    agent=agent_key,
                    discovery=page.discovery,
                    image_analyses=page.image_analyses or None,
                    image_analysis_detail=page.vision_detail,
                    classification="observed" if has_text_evidence else "interpreted",
                )
        session.commit()

        urls = list(unique)
        page_count = int(
            session.execute(
                select(func.count(ResearchPage.id)).where(
                    ResearchPage.run_id == run_id, ResearchPage.url.in_(urls)
                )
            ).scalar_one()
            or 0
        )
        evidence_count = int(
            session.execute(
                select(func.count(Evidence.id)).where(
                    Evidence.run_id == run_id, Evidence.source_url.in_(urls)
                )
            ).scalar_one()
            or 0
        )
        persisted = page_count == len(urls) and evidence_count >= expected_evidence
        return {
            "persisted": persisted,
            "pages": page_count,
            "evidence": evidence_count,
            "detail": None
            if persisted
            else "Some collected pages or evidence were not durably saved; the agent will be retried.",
        }
    except Exception:
        session.rollback()
        logger.exception("Could not persist research output for agent %s", agent_key)
        return {
            "persisted": False,
            "pages": 0,
            "evidence": 0,
            "detail": "Collected research could not be saved. It will be retried on resume.",
        }
    finally:
        session.close()


def merge_agent_checkpoint(
    run_id: str,
    entry: dict,
    *,
    worker_id: str | None = None,
    session_factory=None,
    lease_guard=None,
) -> bool:
    """Merge one agent checkpoint under a row lock so concurrent agents cannot lose updates.

    Ownership is verified inside the transaction: the run row must still name
    this worker and have an unexpired lease. The in-memory heartbeat event is
    only a fast pre-check, never the guarantee.

    Returns False when the run is gone, the lease is no longer valid, or the
    write failed. A failed checkpoint is logged, never raised: it must not abort
    the agents or discard pages they already fetched.
    """
    if lease_guard is not None and not lease_guard():
        logger.warning("Skipped agent checkpoint %s: worker no longer owns the run", entry.get("key"))
        return False
    if not worker_id:
        logger.error("Refused agent checkpoint %s: no worker identity", entry.get("key"))
        return False
    session = (session_factory or SessionLocal)()
    try:
        # Row lock serialises parallel agent completions on PostgreSQL; SQLite
        # (tests) serialises writers at the database level. The ownership
        # predicate is evaluated in the same transaction as the write.
        run = session.execute(
            select(ResearchRun)
            .where(
                ResearchRun.id == run_id,
                ResearchRun.worker_id == worker_id,
                ResearchRun.lease_expires_at > utc_now(),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if run is None:
            session.rollback()
            logger.warning(
                "Refused agent checkpoint %s: run %s is no longer owned by this worker",
                entry.get("key"),
                run_id[:8],
            )
            return False
        state = dict(run.config_json or {})
        entries = {
            item.get("key"): item
            for item in state.get("agents", [])
            if isinstance(item, dict) and item.get("key")
        }
        entries[entry["key"]] = entry
        state["agents"] = [entries[agent.key] for agent in AGENTS if agent.key in entries]
        run.config_json = state
        session.commit()
        return True
    except Exception:
        session.rollback()
        logger.exception("Could not persist research agent checkpoint %s", entry.get("key"))
        return False
    finally:
        session.close()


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


def _lock_owned_run(db: Session, run_id: str, worker_id: str) -> ResearchRun | None:
    """Lock a run only while this worker owns an unexpired lease.

    The lock is held until the surrounding transaction commits, so a takeover
    cannot commit between this check and the guarded write.
    """
    return db.execute(
        select(ResearchRun)
        .where(
            ResearchRun.id == run_id,
            ResearchRun.worker_id == worker_id,
            ResearchRun.lease_expires_at > utc_now(),
        )
        .with_for_update()
    ).scalar_one_or_none()


def _recover_run(run: ResearchRun) -> str | None:
    """Pause or fail one run only when no live worker lease exists."""
    if run is None or run.status not in ACTIVE_STATUSES:
        return None
    if ownership.has_live_lease(run):
        return None
    if (run.config_json or {}).get("agents"):
        run.status = "paused"
        run.error_message = PAUSED_MESSAGE
        # An agent interrupted mid-flight is not running any more.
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
        result = "paused"
    else:
        run.status = "failed"
        run.error_message = INTERRUPTED_MESSAGE
        result = "failed"
    run.worker_id = None
    run.lease_expires_at = None
    run.finished_at = utc_now()
    return result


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
            result = _recover_run(run)
            if result == "paused":
                paused += 1
            elif result == "failed":
                failed += 1
        db.commit()
        if paused or failed:
            logger.warning("Recovered interrupted research runs: %s paused, %s failed", paused, failed)
        return paused + failed
    finally:
        db.close()


def recover_stale_runs_for_company(db: Session, company_id: str) -> int:
    """Recover dead runs on a legitimate request, without a background reaper.

    A thread that died while the process stayed alive leaves a ``running`` row
    whose lease has expired. Recovering it here (under row locks) prevents it
    from blocking new research forever. Runs with a live heartbeat are left
    untouched.
    """
    runs = db.execute(
        select(ResearchRun)
        .where(ResearchRun.company_id == company_id, ResearchRun.status.in_(ACTIVE_STATUSES))
        .with_for_update()
    ).scalars().all()
    recovered = sum(1 for run in runs if _recover_run(run))
    if recovered:
        db.commit()
        logger.warning("Recovered %s stale research run(s) for company %s", recovered, company_id[:8])
    return recovered


def start_research_job(
    company_id: str,
    source_url: str,
    requested_by_user_id: str | None = None,
    workspace_id: str | None = None,
) -> str:
    """Create a ``pending`` ResearchRun and start background execution; returns the run id."""
    db = SessionLocal()
    try:
        # A dead thread while the process stayed alive would otherwise block
        # this company forever. Live leases are never touched.
        recover_stale_runs_for_company(db, company_id)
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
        # A pending page belongs to an earlier worker that stopped before it
        # finished (retry or research). This worker owns the run now, so reset
        # those claims to failed and make them retryable instead of stuck.
        db.execute(
            update(ResearchPage)
            .where(ResearchPage.run_id == run_id, ResearchPage.status == "pending")
            .values(
                status="failed",
                status_detail="An earlier attempt was interrupted; retry this page.",
            )
        )
        db.commit()

        config = dict(run.config_json or {})
        persisted_agents = {
            entry.get("key"): entry
            for entry in config.get("agents", [])
            if isinstance(entry, dict) and entry.get("key")
        }
        # A resumed run skips an agent only when its checkpoint says its output
        # was durably persisted. Legacy "completed" entries without the marker
        # are rerun; idempotent page/evidence persistence prevents duplicates.
        completed_agents = {
            key
            for key, entry in persisted_agents.items()
            if entry.get("status") == "completed" and entry.get("outputPersistedAt")
        }
        known_urls = set(
            db.execute(select(ResearchPage.url).where(ResearchPage.run_id == run.id)).scalars().all()
        )
        prior_pages: list[tuple[CrawledPage, str]] = []
        if resumed:
            # Rebuild the dependency graph from PostgreSQL: text and links, not
            # just the seen-URL set.
            for row in db.execute(
                select(ResearchPage)
                .where(ResearchPage.run_id == run.id)
                .order_by(ResearchPage.created_at, ResearchPage.id)
            ).scalars().all():
                prior_pages.append(
                    (
                        CrawledPage(
                            url=row.url,
                            status=row.status,
                            status_detail=row.status_detail,
                            title=row.title,
                            text=row.extracted_text,
                            word_count=row.word_count,
                            duration_ms=row.duration_ms,
                            links=list(row.links_json or []),
                        ),
                        row.agent_key or "website",
                    )
                )

        def _lease_valid() -> bool:
            return heartbeat is None or not heartbeat.lost.is_set()

        def _merge_agent(entry: dict) -> bool:
            """Persist one agent entry under a row lock, never raising."""
            return merge_agent_checkpoint(
                run_id, entry, worker_id=worker_id, lease_guard=_lease_valid
            )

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

        def checkpoint(outcome, pages) -> None:
            """Persist the agent's output durably, then record its finished state."""
            if not _lease_valid():
                return
            persisted = persist_agent_output(
                run_id, outcome.key, pages, worker_id=worker_id, lease_guard=_lease_valid
            )
            finished_at = utc_now()
            entry = {
                **outcome.as_dict(),
                "startedAt": (finished_at - timedelta(milliseconds=outcome.duration_ms)).isoformat(),
                "completedAt": finished_at.isoformat(),
            }
            if persisted["persisted"]:
                # Durability marker: resume may skip this agent only now.
                entry["outputPersistedAt"] = utc_now().isoformat()
                entry["outputPageCount"] = persisted["pages"]
                entry["outputEvidenceCount"] = persisted["evidence"]
            else:
                if entry.get("status") != "failed":
                    entry["status"] = "failed"
                entry["detail"] = persisted["detail"] or (
                    "Collected output could not be saved; it will be retried on resume."
                )
            _merge_agent(entry)

        def finalize_agent_states() -> None:
            """No agent may stay ``running`` once the run has stopped executing."""
            if not _lease_valid():
                return
            session = SessionLocal()
            try:
                current = _lock_owned_run(session, run_id, worker_id)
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
                should_stop=lambda: not _lease_valid(),
                prior_pages=prior_pages,
            )
            if not _lease_valid():
                logger.warning("Research run %s lost its lease; not finalising", run_id[:8])
                return
            # Reconcile with the actual outcomes: a checkpoint write can fail
            # mid-run, and the run must still end with the true agent statuses.
            pages_by_agent: dict[str, list] = {}
            for crawled, agent_key in outcome.pages:
                pages_by_agent.setdefault(agent_key, []).append(crawled)
            for agent_outcome in outcome.agents:
                checkpoint(agent_outcome, pages_by_agent.get(agent_outcome.key, []))
            # Defensive sweep: a page must never be lost just because its agent
            # outcome was missing from a partial/failed orchestration result.
            reported_keys = {agent_outcome.key for agent_outcome in outcome.agents}
            for agent_key, agent_pages in pages_by_agent.items():
                if agent_key not in reported_keys:
                    persist_agent_output(
                        run_id, agent_key, agent_pages, worker_id=worker_id, lease_guard=_lease_valid
                    )
            finalize_agent_states()
            # Ownership is re-verified inside the database transaction before
            # any run-level state is written. A takeover must wait on this row
            # lock, so a stale worker cannot commit after another owns the run.
            owned = _lock_owned_run(db, run_id, worker_id)
            if owned is None:
                logger.warning("Research run %s is no longer owned; discarding final state", run_id[:8])
                db.rollback()
                return
            run = owned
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
            if not _lease_valid():
                logger.warning("Research run %s lost its lease while failing; not writing", run_id[:8])
                return
            owned = _lock_owned_run(db, run_id, worker_id)
            if owned is None:
                logger.warning("Research run %s is no longer owned; not recording failure", run_id[:8])
                return
            run = owned
            run.status = "failed"
            # Internal detail stays in the server log above.
            run.error_message = (
                "Research failed because of a server error. Collected evidence is safe; "
                "resume the run or start a new one."
            )
        if not _lease_valid():
            logger.warning("Research run %s lost its lease; not finalising", run_id[:8])
            return
        run.finished_at = utc_now()
        db.commit()
        if (
            _lease_valid()
            and run.status in ("completed", "partially_completed")
            and run.requested_by_user_id
            and run.workspace_id
        ):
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

        if _lease_valid() and run.status in ("completed", "partially_completed") and get_ai_client() is not None:
            # Best effort: the research result is already committed above, so a
            # failed report never discards collected evidence.
            try:
                commit_guard = lambda session: _lock_owned_run(session, run_id, worker_id) is not None
                if ai_guard is not None:
                    report = generate_run_report(db, run, usage_guard=ai_guard, commit_guard=commit_guard)
                else:
                    report = generate_run_report(db, run, commit_guard=commit_guard)
                report_entry = {"status": "generated", "reportId": report.id}
            except Exception as exc:
                db.rollback()
                logger.warning("Report generation failed for run %s: %s", run_id[:8], exc)
                if isinstance(exc, ReportValidationError):
                    reason = "validation"
                elif isinstance(exc, ReportGenerationError):
                    reason = "generation"
                elif isinstance(exc, AIError):
                    reason = "ai_provider"
                else:
                    reason = "internal"
                report_entry = {
                    "status": "failed",
                    "reason": reason,
                    "claimFingerprints": getattr(exc, "fingerprints", [])[:10],
                    "detail": "Report generation failed. The research evidence is safe.",
                }
            # The config write is ownership-checked in its own transaction too:
            # report generation is slow and a takeover may have happened.
            owned_report = _lock_owned_run(db, run_id, worker_id)
            if owned_report is None:
                logger.warning("Research run %s is no longer owned; not recording report state", run_id[:8])
                return
            config = dict(owned_report.config_json or {})
            config["report"] = report_entry
            owned_report.config_json = config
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
    """Re-fetch a failed page under the run's ownership lease.

    The failed -> pending transition is a single conditional UPDATE, and the
    retry worker holds the run lease for its duration, so it cannot race an
    active research worker. Extracted text and evidence are kept until the
    re-fetch actually succeeds.
    """
    run = db.get(ResearchRun, run_id)
    if run is None or run.company_id != company_id:
        raise NotFoundError(f"Research run {run_id} not found.")
    page = db.get(ResearchPage, page_id)
    if page is None or page.run_id != run_id:
        raise NotFoundError(f"Research page {page_id} not found.")
    if page.status != "failed":
        raise DomainValidationError("Only a failed research page can be retried.")
    if ownership.has_live_lease(run):
        raise DomainValidationError("The research run is still active; wait for it to finish before retrying a page.")

    worker_id = ownership.current_worker_id()
    if not ownership.acquire(db, run_id, worker_id):
        raise DomainValidationError("The research run is owned by another worker; retry later.")
    claimed = db.execute(
        update(ResearchPage)
        .where(ResearchPage.id == page_id, ResearchPage.status == "failed")
        .values(status="pending", status_detail=None)
    ).rowcount
    if not claimed:
        # Rolls back the lease claim as well: nothing was committed yet.
        db.rollback()
        raise DomainValidationError("Only a failed research page can be retried.")
    run = db.get(ResearchRun, run_id) or run
    run.status = "running"
    run.finished_at = None
    run.error_message = None
    db.commit()

    def _retry() -> None:
        db2 = SessionLocal()
        heartbeat = ownership.LeaseHeartbeat(run_id, worker_id, SessionLocal).start()
        try:
            page2 = db2.get(ResearchPage, page_id)
            if page2 is None:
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
            extracted = None
            fetch_error: Exception | None = None
            try:
                if not fetch_robots_policy(page2.url).allows(page2.url):
                    raise ValueError("Disallowed by robots.txt.")
                raw_text, final_url = fetch_text(page2.url)
                extracted = extract_page_content(raw_text, final_url)
            except Exception as exc:
                fetch_error = exc

            # The write happens only after the fetch, in a transaction that
            # locks the run under an ownership predicate. A takeover cannot
            # commit between the check and this write.
            db2.rollback()
            if heartbeat.lost.is_set():
                logger.warning("Retry worker lost the lease for run %s; discarding result", run_id[:8])
                return
            owned = _lock_owned_run(db2, run_id, worker_id)
            if owned is None:
                db2.rollback()
                logger.warning("Retry worker no longer owns run %s; nothing written", run_id[:8])
                return
            page2 = db2.get(ResearchPage, page_id)
            if page2 is None:
                db2.rollback()
                return
            if fetch_error is not None:
                page2.status = "failed"
                page2.status_detail = user_safe_detail(fetch_error, "The page could not be fetched.")
                logger.warning("Retry failed for page %s: %s", page_id[:8], fetch_error)
            elif extracted is not None:
                page2.status = "scanned"
                page2.status_detail = None
                page2.title = extracted.title or None
                page2.extracted_text = extracted.text or None
                page2.word_count = len(extracted.text.split())
                page2.extracted_at = utc_now()
                page2.duration_ms = int((time.perf_counter() - started) * 1000)
                if page2.word_count >= MIN_EVIDENCE_WORDS and len(extracted.text or "") >= MIN_EVIDENCE_CHARS:
                    evidence_repository.create_page_evidence(
                        db2,
                        run=owned,
                        page=page2,
                        statement=extracted.summary,
                        **provenance,
                    )
            _refresh_run_status(db2, owned)
            db2.commit()
        except Exception:
            # A background retry must never surface as an unhandled thread
            # exception (e.g. the page/company was deleted while it ran).
            db2.rollback()
            logger.exception("Retry worker failed for page %s", page_id[:8])
        finally:
            heartbeat.stop()
            try:
                ownership.release(db2, run_id, worker_id)
                db2.commit()
            except Exception:
                db2.rollback()
                logger.exception("Could not release the retry lease for run %s", run_id[:8])
            db2.close()

    try:
        threading.Thread(target=_retry, daemon=True, name=f"retry-{page_id[:8]}").start()
    except Exception:
        ownership.release(db, run_id, worker_id)
        db.commit()
        raise
    return page
