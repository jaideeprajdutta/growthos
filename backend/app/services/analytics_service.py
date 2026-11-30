"""Product event recording and product-owner analytics aggregation."""

import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ProductEvent, User, utc_now
from app.schemas.admin import AdminAnalyticsOut, AnalyticsDailyPoint, AnalyticsFunnelStep, AnalyticsTotals
from app.schemas.product_events import EVENT_TYPES, normalize_metadata

logger = logging.getLogger("growthos.analytics")


def _as_utc(value: datetime) -> datetime:
    """SQLite may return naive datetimes; compare everything as UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def record_event(
    db: Session,
    user: User,
    workspace_id: str,
    event_type: str,
    metadata: dict[str, object] | None = None,
    *,
    dedupe_key: str | None = None,
    event_id: str | None = None,
) -> bool:
    """Persist one event. Duplicate keys are acknowledged without an error.

    Analytics is best-effort: a failed insert is logged and never breaks the
    product workflow that triggered it.
    """
    if event_type not in EVENT_TYPES:
        logger.warning("Ignoring unsupported product event: %s", event_type)
        return False
    try:
        safe_metadata = normalize_metadata(metadata or {})
    except ValueError as exc:
        logger.warning("Ignoring unsafe product event metadata: %s", exc)
        return False

    company_id = safe_metadata.get("companyId")
    if not isinstance(company_id, str):
        company_id = None

    key = dedupe_key or (f"client:{user.id}:{event_id}" if event_id else f"server:{uuid4().hex}")
    event = ProductEvent(
        workspace_id=workspace_id,
        user_id=user.id,
        company_id=company_id,
        event_type=event_type,
        metadata_json=safe_metadata,
        dedupe_key=key,
    )
    try:
        db.add(event)
        db.commit()
        db.refresh(event)
        return True
    except IntegrityError:
        db.rollback()
        return False
    except Exception:
        db.rollback()
        logger.exception("Could not persist product event %s", event_type)
        return False


def track_record(
    db: Session,
    user: User,
    workspace_id: str,
    event_type: str,
    record_id: str,
    metadata: dict[str, object] | None = None,
) -> bool:
    """Record a lifecycle event tied to one record, deduplicated by record id."""
    payload = dict(metadata or {})
    return record_event(
        db,
        user,
        workspace_id,
        event_type,
        payload,
        dedupe_key=f"{event_type}:{user.id}:{record_id}",
    )


def get_admin_analytics(db: Session, days: int) -> AdminAnalyticsOut:
    """Aggregate only recorded events inside the requested UTC date range."""
    to_date = utc_now()
    from_date = to_date - timedelta(days=days)
    rows = db.execute(select(ProductEvent)).scalars().all()
    events = [row for row in rows if from_date <= _as_utc(row.created_at) <= to_date]

    def users_for(*event_types: str) -> set[str]:
        return {event.user_id for event in events if event.event_type in event_types}

    def distinct_ids(*event_types: str, key: str) -> int:
        values = {
            str(event.metadata_json.get(key))
            for event in events
            if event.event_type in event_types and event.metadata_json.get(key) is not None
        }
        return len(values)

    registered = users_for("user_registered")
    company_creators = users_for("company_created")
    research_starters = users_for("research_started")
    research_finishers = users_for("research_completed")
    diagnosis_finishers = users_for("diagnosis_completed")
    opportunity_creators = users_for("opportunity_created")
    opportunity_selectors = users_for("opportunity_selected")
    experiment_creators = users_for("experiment_created")
    result_recorders = users_for("measurement_recorded")
    returning = users_for("user_returned")

    totals = AnalyticsTotals(
        registeredUsers=len(registered),
        companiesCreated=distinct_ids("company_created", key="companyId"),
        onboardingCompletedUsers=len(users_for("onboarding_completed")),
        researchStartedUsers=len(research_starters),
        researchCompletedUsers=len(research_finishers),
        evidenceViewedUsers=len(users_for("evidence_viewed")),
        diagnosisStartedUsers=len(users_for("diagnosis_started")),
        diagnosisCompletedUsers=len(diagnosis_finishers),
        opportunitiesCreated=distinct_ids("opportunity_created", key="opportunityId"),
        opportunitiesSelectedUsers=len(opportunity_selectors),
        experimentsCreated=distinct_ids("experiment_created", key="experimentId"),
        tasksCompleted=distinct_ids("task_completed", key="taskId"),
        measurementsRecorded=distinct_ids("measurement_recorded", key="resultId"),
        outcomesReviewedUsers=len(users_for("outcome_reviewed")),
        returningUsers=len(returning),
    )

    def funnel_step(
        key: str,
        label: str,
        from_event: str,
        to_event: str,
        from_users: set[str],
        to_users: set[str],
    ) -> AnalyticsFunnelStep:
        converted = len(from_users & to_users)
        percentage = round(100 * converted / len(from_users), 1) if from_users else None
        return AnalyticsFunnelStep(
            key=key,
            label=label,
            fromEvent=from_event,
            toEvent=to_event,
            fromCount=len(from_users),
            toCount=len(to_users),
            convertedUsers=converted,
            conversionPct=percentage,
            denominator="Users who performed the first event in the selected date range.",
        )

    funnel = [
        funnel_step(
            "registered_to_company",
            "Registered → created a company",
            "user_registered",
            "company_created",
            registered,
            company_creators,
        ),
        funnel_step(
            "company_to_research",
            "Created a company → started research",
            "company_created",
            "research_started",
            company_creators,
            research_starters,
        ),
        funnel_step(
            "research_started_to_completed",
            "Started research → research finished",
            "research_started",
            "research_completed",
            research_starters,
            research_finishers,
        ),
        funnel_step(
            "research_to_evidence",
            "Started research → reviewed evidence",
            "research_started",
            "evidence_viewed",
            research_starters,
            users_for("evidence_viewed"),
        ),
        funnel_step(
            "diagnosis_to_opportunity",
            "Completed diagnosis → created an opportunity",
            "diagnosis_completed",
            "opportunity_created",
            diagnosis_finishers,
            opportunity_creators,
        ),
        funnel_step(
            "opportunity_to_selected",
            "Created an opportunity → selected one",
            "opportunity_created",
            "opportunity_selected",
            opportunity_creators,
            opportunity_selectors,
        ),
        funnel_step(
            "selected_to_experiment",
            "Selected an opportunity → created an experiment",
            "opportunity_selected",
            "experiment_created",
            opportunity_selectors,
            experiment_creators,
        ),
        funnel_step(
            "experiment_to_measurement",
            "Created an experiment → recorded a result",
            "experiment_created",
            "measurement_recorded",
            experiment_creators,
            result_recorders,
        ),
        funnel_step(
            "measurement_to_outcome",
            "Recorded a result → reviewed an outcome",
            "measurement_recorded",
            "outcome_reviewed",
            result_recorders,
            users_for("outcome_reviewed"),
        ),
        funnel_step(
            "registered_to_returned",
            "Registered → returned for another session",
            "user_registered",
            "user_returned",
            registered,
            returning,
        ),
    ]

    counts = Counter(_as_utc(event.created_at).date().isoformat() for event in events)
    daily = [AnalyticsDailyPoint(date=day, events=count) for day, count in sorted(counts.items())]

    return AdminAnalyticsOut(
        rangeDays=days,
        fromDate=from_date,
        toDate=to_date,
        totals=totals,
        funnel=funnel,
        daily=daily,
        notes=[
            "Counts include only product events recorded after analytics was enabled; no historical activity is inferred.",
            "Counts are distinct users or distinct record IDs in the selected UTC date range, not total page views.",
            "Conversion uses users who performed the first event in the selected range as the denominator.",
            "No customer names, emails, websites, form contents or secrets are stored in product events.",
        ],
    )
