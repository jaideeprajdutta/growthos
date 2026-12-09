"""Company repository — tenant-scoped company CRUD.

Every query filters by ``workspace_id`` so companies cannot be read or mutated
outside the workspace they belong to.
"""

from collections.abc import Sequence

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import DuplicateError, NotFoundError
from app.models import (
    ActivityLogEntry,
    Company,
    CompanyIntelligenceProfile,
    CompanyProfile,
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    Experiment,
    ExperimentLearning,
    ExperimentOutcome,
    ExperimentResult,
    ExperimentTask,
    ExecutionAction,
    ExecutionTask,
    ExecutionTaskActivity,
    ExecutionTaskDependency,
    GrowthObjective,
    GrowthStrategy,
    Integration,
    IntelligenceFinding,
    IntelligenceReport,
    Metric,
    MetricObservation,
    Opportunity,
    OpportunityEvidence,
    ResearchPage,
    ResearchRun,
    StrategyVersion,
    UsageRecord,
    Workflow,
    WorkflowAudit,
    WorkflowFinding,
    WorkflowImprovement,
    WorkflowStep,
)
from app.schemas.companies import CompanyCreate, CompanyUpdate


def get_company(db: Session, company_id: str, workspace_id: str) -> Company | None:
    return db.execute(
        select(Company).where(Company.id == company_id, Company.workspace_id == workspace_id)
    ).scalar_one_or_none()


def require_company(db: Session, company_id: str, workspace_id: str) -> Company:
    company = get_company(db, company_id, workspace_id)
    if company is None:
        raise NotFoundError(f"Company {company_id} not found.")
    return company


def list_companies(db: Session, workspace_id: str) -> Sequence[Company]:
    return db.execute(
        select(Company).where(Company.workspace_id == workspace_id).order_by(Company.name)
    ).scalars().all()


def create_company(db: Session, workspace_id: str, data: CompanyCreate) -> Company:
    duplicate = db.execute(
        select(Company).where(Company.workspace_id == workspace_id, Company.name == data.name)
    ).scalar_one_or_none()
    if duplicate is not None:
        raise DuplicateError(f"A company named {data.name!r} already exists in this workspace.")
    company = Company(
        name=data.name,
        workspace_id=workspace_id,
        website=data.website or "",
        is_active=bool(data.isActive),
        business_model=data.businessModel or "other",
        industry=data.industry or "",
        business_stage=data.businessStage or "startup",
        revenue_model=data.revenueModel or "other",
        company_description=data.companyDescription or "",
        target_audience=data.targetAudience or "",
        main_product_or_service=data.mainProductOrService or "",
        primary_market=data.primaryMarket or "",
    )
    db.add(company)
    try:
        # Flush first so a concurrent duplicate name fails inside this transaction.
        db.flush()
        if data.isActive:
            # A workspace has a single active company; activating a new one retires the previous.
            db.execute(
                update(Company)
                .where(
                    Company.workspace_id == company.workspace_id,
                    Company.is_active.is_(True),
                    Company.id != company.id,
                )
                .values(is_active=False)
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateError(f"A company named {data.name!r} already exists in this workspace.") from exc
    db.refresh(company)
    return company


def update_company(db: Session, company_id: str, workspace_id: str, data: CompanyUpdate) -> Company:
    company = require_company(db, company_id, workspace_id)
    if data.name is not None:
        duplicate = db.execute(
            select(Company).where(Company.workspace_id == workspace_id, Company.name == data.name, Company.id != company_id)
        ).scalar_one_or_none()
        if duplicate is not None:
            raise DuplicateError(f"A company named {data.name!r} already exists in this workspace.")
        company.name = data.name
    if data.website is not None:
        company.website = data.website
    if data.isActive is not None:
        company.is_active = data.isActive
        if data.isActive:
            # Activating one company retires any other active company in the same workspace.
            db.execute(
                update(Company)
                .where(
                    Company.workspace_id == company.workspace_id,
                    Company.is_active.is_(True),
                    Company.id != company.id,
                )
                .values(is_active=False)
            )
    if data.businessModel is not None:
        company.business_model = data.businessModel
    if data.industry is not None:
        company.industry = data.industry
    if data.businessStage is not None:
        company.business_stage = data.businessStage
    if data.revenueModel is not None:
        company.revenue_model = data.revenueModel
    if data.companyDescription is not None:
        company.company_description = data.companyDescription
    if data.targetAudience is not None:
        company.target_audience = data.targetAudience
    if data.mainProductOrService is not None:
        company.main_product_or_service = data.mainProductOrService
    if data.primaryMarket is not None:
        company.primary_market = data.primaryMarket
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateError(
            f"A company named {data.name or company.name!r} already exists in this workspace."
        ) from exc
    db.refresh(company)
    return company


def delete_company(db: Session, company_id: str, workspace_id: str) -> None:
    """Delete a company and every dependent record, in a single transaction.

    Deletion order follows the foreign-key graph: join rows first, then rows
    that reference diagnostic findings or research runs, then the parent rows.
    """
    company = require_company(db, company_id, workspace_id)
    # Analytics children first: metrics reference experiments, objectives and
    # workflow improvements, so they must go before those parents.
    db.execute(delete(MetricObservation).where(MetricObservation.company_id == company_id))
    db.execute(delete(ExperimentOutcome).where(ExperimentOutcome.company_id == company_id))
    db.execute(delete(Metric).where(Metric.company_id == company_id))
    opportunity_ids = select(Opportunity.id).where(Opportunity.company_id == company_id)
    db.execute(delete(OpportunityEvidence).where(OpportunityEvidence.opportunity_id.in_(opportunity_ids)))
    db.execute(delete(ExperimentLearning).where(ExperimentLearning.company_id == company_id))
    db.execute(delete(ExperimentResult).where(ExperimentResult.company_id == company_id))
    db.execute(delete(ExperimentTask).where(ExperimentTask.company_id == company_id))
    db.execute(delete(Experiment).where(Experiment.company_id == company_id))
    db.execute(delete(StrategyVersion).where(StrategyVersion.company_id == company_id))
    db.execute(delete(GrowthStrategy).where(GrowthStrategy.company_id == company_id))
    db.execute(delete(WorkflowImprovement).where(WorkflowImprovement.company_id == company_id))
    db.execute(delete(WorkflowFinding).where(WorkflowFinding.company_id == company_id))
    db.execute(delete(WorkflowStep).where(WorkflowStep.company_id == company_id))
    db.execute(delete(Workflow).where(Workflow.company_id == company_id))
    db.execute(delete(WorkflowAudit).where(WorkflowAudit.company_id == company_id))
    db.execute(delete(Opportunity).where(Opportunity.company_id == company_id))
    db.execute(delete(DiagnosticFinding).where(DiagnosticFinding.company_id == company_id))
    db.execute(delete(DiagnosticRun).where(DiagnosticRun.company_id == company_id))
    db.execute(delete(IntelligenceFinding).where(IntelligenceFinding.company_id == company_id))
    db.execute(delete(IntelligenceReport).where(IntelligenceReport.company_id == company_id))
    db.execute(delete(CompanyIntelligenceProfile).where(CompanyIntelligenceProfile.company_id == company_id))
    db.execute(delete(Evidence).where(Evidence.company_id == company_id))
    run_ids = select(ResearchRun.id).where(ResearchRun.company_id == company_id)
    # Usage records are workspace accounting, not company data: keep them for
    # the rolling limits but release the run foreign key before the runs go.
    db.execute(
        update(UsageRecord)
        .where(UsageRecord.research_run_id.in_(run_ids))
        .values(research_run_id=None)
    )
    db.execute(delete(ResearchPage).where(ResearchPage.run_id.in_(run_ids)))
    db.execute(delete(ResearchRun).where(ResearchRun.company_id == company_id))
    db.execute(delete(CompanyProfile).where(CompanyProfile.company_id == company_id))
    db.execute(delete(GrowthObjective).where(GrowthObjective.company_id == company_id))
    db.execute(delete(ExecutionAction).where(ExecutionAction.company_id == company_id))
    db.execute(delete(ExecutionTaskActivity).where(ExecutionTaskActivity.company_id == company_id))
    db.execute(delete(ExecutionTaskDependency).where(ExecutionTaskDependency.company_id == company_id))
    db.execute(delete(ExecutionTask).where(ExecutionTask.company_id == company_id))
    db.execute(delete(Integration).where(Integration.company_id == company_id))
    db.execute(delete(ActivityLogEntry).where(ActivityLogEntry.company_id == company_id))
    db.delete(company)
    db.commit()
