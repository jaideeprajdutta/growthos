"""Models package: imports every model so Base.metadata knows the schema."""

from app.models.activity_log import ActivityLogEntry
from app.models.base import Base, TimestampMixin, new_id, utc_now
from app.models.companies import Company
from app.models.company_intelligence_profiles import CompanyIntelligenceProfile
from app.models.company_profiles import CompanyProfile
from app.models.diagnostics import DiagnosticFinding, DiagnosticRun
from app.models.evidence import Evidence
from app.models.experiment_learnings import ExperimentLearning
from app.models.feedback import Feedback
from app.models.experiment_results import ExperimentResult
from app.models.experiment_tasks import ExperimentTask
from app.models.experiments import Experiment
from app.models.execution_actions import ExecutionAction
from app.models.execution_tasks import ExecutionTask, ExecutionTaskActivity, ExecutionTaskDependency
from app.models.growth_objectives import GrowthObjective
from app.models.integrations import Integration
from app.models.intelligence_findings import IntelligenceFinding
from app.models.intelligence_reports import IntelligenceReport
from app.models.metrics import ExperimentOutcome, Metric, MetricObservation
from app.models.opportunities import Opportunity
from app.models.opportunity_evidence import OpportunityEvidence
from app.models.platform_admins import PlatformAdmin, PlatformAdminBootstrap
from app.models.product_events import ProductEvent
from app.models.research_pages import ResearchPage
from app.models.research_runs import ResearchRun
from app.models.strategies import GrowthStrategy, StrategyVersion
from app.models.usage_records import UsageRecord
from app.models.workflows import Workflow, WorkflowAudit, WorkflowFinding, WorkflowImprovement, WorkflowStep
from app.models.workspaces import AuthSession, User, Workspace

__all__ = [
    "ActivityLogEntry",
    "AuthSession",
    "Base",
    "Company",
    "CompanyIntelligenceProfile",
    "CompanyProfile",
    "DiagnosticFinding",
    "DiagnosticRun",
    "Evidence",
    "ExperimentLearning",
    "ExperimentOutcome",
    "ExperimentResult",
    "ExperimentTask",
    "Experiment",
    "ExecutionAction",
    "ExecutionTask",
    "ExecutionTaskActivity",
    "ExecutionTaskDependency",
    "Feedback",
    "GrowthObjective",
    "GrowthStrategy",
    "Integration",
    "IntelligenceFinding",
    "IntelligenceReport",
    "Metric",
    "MetricObservation",
    "Opportunity",
    "OpportunityEvidence",
    "PlatformAdmin",
    "PlatformAdminBootstrap",
    "ProductEvent",
    "ResearchPage",
    "ResearchRun",
    "StrategyVersion",
    "TimestampMixin",
    "UsageRecord",
    "User",
    "Workflow",
    "WorkflowAudit",
    "WorkflowFinding",
    "WorkflowImprovement",
    "WorkflowStep",
    "Workspace",
    "new_id",
    "utc_now",
]
