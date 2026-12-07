"""Alembic environment: migrations are configured from the app settings."""

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import settings
from app.models import (  # noqa: F401  — importing registers all models on Base.metadata
    ActivityLogEntry,
    Base,
    Company,
    CompanyIntelligenceProfile,
    CompanyProfile,
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    Experiment,
    ExperimentResult,
    ExecutionAction,
    GrowthObjective,
    Integration,
    IntelligenceFinding,
    IntelligenceReport,
    Opportunity,
    OpportunityEvidence,
    ResearchPage,
    ResearchRun,
    UsageRecord,
    User,
    Workspace,
)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        {"sqlalchemy.url": settings.database_url},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
