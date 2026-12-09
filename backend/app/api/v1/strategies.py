"""Strategy routes: generate, list, detail, edit, version history and experiment handoff."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user, get_workspace
from app.db.session import get_db
from app.models.workspaces import User, Workspace
from app.repositories import (
    activity_log_repository,
    company_repository,
    execution_task_repository,
    strategy_repository,
)
from app.schemas.experiments import ExperimentOut, experiment_out
from app.schemas.strategies import (
    RejectedGenerationItem,
    StrategyCreate,
    StrategyDetailOut,
    StrategyExperimentCreate,
    StrategyGenerationOut,
    StrategyOut,
    StrategyUpdate,
    StrategyVersionOut,
    strategy_out,
    strategy_version_out,
)
from app.services import analytics_service
from app.services.limits import usage_scope
from app.strategies import generate_strategies

router = APIRouter(tags=["strategies"])


@router.post("/companies/{company_id}/strategies", response_model=StrategyOut, status_code=201)
def create_strategy(
    company_id: str,
    data: StrategyCreate,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> StrategyOut:
    """Record a strategy manually (no AI required)."""
    company_repository.require_company(db, company_id, workspace.id)
    strategy = strategy_repository.create_strategy(db, company_id, data)
    activity_log_repository.log_activity(
        db,
        company_id,
        "strategy_created",
        f"Strategy recorded: {strategy.title}",
        "Created manually with deterministic priority scoring.",
    )
    db.commit()
    return strategy_out(strategy)


@router.get("/companies/{company_id}/strategies", response_model=list[StrategyOut])
def list_strategies(
    company_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[StrategyOut]:
    company_repository.require_company(db, company_id, workspace.id)
    counts = strategy_repository.experiment_counts(db, company_id)
    execution_counts = execution_task_repository.source_counts(db, company_id, "strategy")
    return [
        strategy_out(strategy, counts.get(strategy.id, 0), execution_counts.get(strategy.id))
        for strategy in strategy_repository.list_strategies(db, company_id)
    ]


@router.post("/companies/{company_id}/strategies/generate", response_model=StrategyGenerationOut)
def generate_strategies_route(
    company_id: str,
    force: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> StrategyGenerationOut:
    """Generate strategies and experiments from the latest Stage 1/2 data.

    Repeated clicks reuse recent results; ``force=true`` regenerates and keeps
    a version snapshot instead of creating duplicates.
    """
    company_repository.require_company(db, company_id, workspace.id)
    with usage_scope(workspace.id, current_user.id):
        outcome = generate_strategies(db, company_id, force=force)
    counts = strategy_repository.experiment_counts(db, company_id)
    execution_counts = execution_task_repository.source_counts(db, company_id, "strategy")
    if outcome.status != "reused":
        activity_log_repository.log_activity(
            db,
            company_id,
            "strategies_generated",
            f"Strategies generated: {outcome.created} new, {outcome.updated} updated",
            (
                f"{outcome.experiments_created} experiments created, "
                f"{outcome.experiments_updated} updated, {outcome.skipped} skipped."
            ),
        )
        db.commit()
    return StrategyGenerationOut(
        generationId=outcome.generation_id,
        status=outcome.status,
        created=outcome.created,
        updated=outcome.updated,
        skipped=outcome.skipped,
        experimentsCreated=outcome.experiments_created,
        experimentsUpdated=outcome.experiments_updated,
        rejected=[RejectedGenerationItem(**item) for item in outcome.rejected],
        strategies=[
            strategy_out(strategy, counts.get(strategy.id, 0), execution_counts.get(strategy.id))
            for strategy in outcome.strategies
        ],
        model=outcome.model,
    )


@router.get("/companies/{company_id}/strategies/{strategy_id}", response_model=StrategyDetailOut)
def get_strategy_detail(
    company_id: str,
    strategy_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> StrategyDetailOut:
    company_repository.require_company(db, company_id, workspace.id)
    strategy = strategy_repository.require_strategy(db, strategy_id, company_id)
    experiments = strategy_repository.list_strategy_experiments(db, strategy_id, company_id)
    versions = strategy_repository.list_versions(db, strategy_id, company_id)
    execution_counts = execution_task_repository.source_counts(db, company_id, "strategy")
    return StrategyDetailOut(
        strategy=strategy_out(strategy, len(experiments), execution_counts.get(strategy.id)),
        experiments=[experiment_out(experiment) for experiment in experiments],
        versions=[strategy_version_out(version) for version in versions],
    )


@router.put("/companies/{company_id}/strategies/{strategy_id}", response_model=StrategyOut)
def update_strategy(
    company_id: str,
    strategy_id: str,
    data: StrategyUpdate,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> StrategyOut:
    company_repository.require_company(db, company_id, workspace.id)
    strategy = strategy_repository.update_strategy(db, strategy_id, company_id, data)
    counts = strategy_repository.experiment_counts(db, company_id)
    execution_counts = execution_task_repository.source_counts(db, company_id, "strategy")
    return strategy_out(strategy, counts.get(strategy.id, 0), execution_counts.get(strategy.id))


@router.delete("/companies/{company_id}/strategies/{strategy_id}", status_code=204)
def delete_strategy(
    company_id: str,
    strategy_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> None:
    company_repository.require_company(db, company_id, workspace.id)
    strategy_repository.delete_strategy(db, strategy_id, company_id)


@router.get(
    "/companies/{company_id}/strategies/{strategy_id}/versions",
    response_model=list[StrategyVersionOut],
)
def list_strategy_versions(
    company_id: str,
    strategy_id: str,
    db: Session = Depends(get_db),
    workspace: Workspace = Depends(get_workspace),
) -> list[StrategyVersionOut]:
    company_repository.require_company(db, company_id, workspace.id)
    strategy_repository.require_strategy(db, strategy_id, company_id)
    return [
        strategy_version_out(version)
        for version in strategy_repository.list_versions(db, strategy_id, company_id)
    ]


@router.post(
    "/companies/{company_id}/strategies/{strategy_id}/experiments",
    response_model=ExperimentOut,
    status_code=201,
)
def create_experiment_from_strategy(
    company_id: str,
    strategy_id: str,
    data: StrategyExperimentCreate | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace),
) -> ExperimentOut:
    """Create a proposed experiment linked to the strategy (no AI required)."""
    company_repository.require_company(db, company_id, workspace.id)
    strategy = strategy_repository.require_strategy(db, strategy_id, company_id)
    experiment = strategy_repository.create_experiment_from_strategy(
        db, strategy, data or StrategyExperimentCreate(), company_id
    )
    analytics_service.track_record(
        db,
        current_user,
        workspace.id,
        "experiment_created",
        experiment.id,
        {"companyId": company_id, "strategyId": strategy.id, "experimentId": experiment.id},
    )
    return experiment_out(experiment)
