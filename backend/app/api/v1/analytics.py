"""Stage 6 analytics routes: dashboard, experiment outcomes and workflow evidence."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics import experiments as experiment_analytics
from app.analytics.dashboard import build_dashboard, experiment_view, workflow_improvement_view
from app.api.v1.dependencies import get_workspace
from app.db.session import get_db
from app.models.workspaces import Workspace
from app.repositories import company_repository
from app.schemas.analytics import (
    AnalyticsDashboardOut,
    ExperimentAnalyticsOut,
    ExperimentOutcomeOut,
    ExperimentOutcomeSnapshotOut,
    InsightOut,
    WorkflowImprovementAnalyticsOut,
    experiment_outcome_out,
)

router = APIRouter(tags=["analytics"])


@router.get(
    "/companies/{company_id}/analytics/dashboard",
    response_model=AnalyticsDashboardOut,
)
def analytics_dashboard(
    company_id: str,
    from_date: datetime | None = Query(default=None, alias="from"),
    to_date: datetime | None = Query(default=None, alias="to"),
    metric_ids: list[str] | None = Query(default=None),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> AnalyticsDashboardOut:
    """One deterministic, evidence-backed view of the company's performance."""
    company_repository.require_company(db, company_id, workspace.id)
    return AnalyticsDashboardOut(
        **build_dashboard(
            db,
            company_id,
            from_date=from_date,
            to_date=to_date,
            metric_ids=metric_ids,
        )
    )


@router.get(
    "/companies/{company_id}/analytics/experiments",
    response_model=list[ExperimentAnalyticsOut],
)
def experiment_analytics_view(
    company_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[ExperimentAnalyticsOut]:
    """Live deterministic outcomes for every experiment (not persisted)."""
    company_repository.require_company(db, company_id, workspace.id)
    return [ExperimentAnalyticsOut(**item) for item in experiment_view(db, company_id)]


@router.post(
    "/companies/{company_id}/analytics/experiments/{experiment_id}/outcome",
    response_model=ExperimentOutcomeSnapshotOut,
)
def snapshot_experiment_outcome(
    company_id: str,
    experiment_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> ExperimentOutcomeSnapshotOut:
    """Persist the current deterministic outcome once; unchanged inputs are idempotent."""
    company_repository.require_company(db, company_id, workspace.id)
    outcome, created = experiment_analytics.persist_outcome(db, company_id, experiment_id)
    return ExperimentOutcomeSnapshotOut(outcome=experiment_outcome_out(outcome), created=created)


@router.get(
    "/companies/{company_id}/analytics/experiments/{experiment_id}/outcomes",
    response_model=list[ExperimentOutcomeOut],
)
def experiment_outcome_history(
    company_id: str,
    experiment_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[ExperimentOutcomeOut]:
    company_repository.require_company(db, company_id, workspace.id)
    return [
        experiment_outcome_out(outcome)
        for outcome in experiment_analytics.list_outcomes(db, company_id, experiment_id)
    ]


@router.get(
    "/companies/{company_id}/analytics/workflow-improvements",
    response_model=list[WorkflowImprovementAnalyticsOut],
)
def workflow_improvement_analytics(
    company_id: str,
    changeDate: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[WorkflowImprovementAnalyticsOut]:
    """Before/after metric comparisons, explicitly association-only."""
    company_repository.require_company(db, company_id, workspace.id)
    return [
        WorkflowImprovementAnalyticsOut(**item)
        for item in workflow_improvement_view(db, company_id, changeDate)
    ]


@router.get(
    "/companies/{company_id}/analytics/insights",
    response_model=list[InsightOut],
)
def analytics_insights(
    company_id: str,
    from_date: datetime | None = Query(default=None, alias="from"),
    to_date: datetime | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[InsightOut]:
    company_repository.require_company(db, company_id, workspace.id)
    dashboard = build_dashboard(db, company_id, from_date=from_date, to_date=to_date)
    return [InsightOut(**item) for item in dashboard["insights"]]
