"""Stage 6 analytics models - company metrics, time series and experiment outcomes.

Observations are append-only: a correction creates a new revision and links the
old row as superseded, so history is never silently overwritten. Experiment
outcomes are snapshots keyed by their exact inputs, so recomputation is
idempotent and auditable.
"""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id, utc_now


class Metric(Base, TimestampMixin):
    __tablename__ = "metrics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    growth_objective_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("growth_objectives.id"), nullable=True, index=True
    )
    experiment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("experiments.id"), nullable=True, index=True
    )
    workflow_improvement_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("workflow_improvements.id"), nullable=True, index=True
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(50), nullable=False, default="custom")
    unit: Mapped[str] = mapped_column(String(50), nullable=False, default="")
    direction: Mapped[str] = mapped_column(String(20), nullable=False, default="increase")
    definition: Mapped[str] = mapped_column(Text, nullable=False, default="")
    frequency: Mapped[str] = mapped_column(String(30), nullable=False, default="ad_hoc")
    target_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    owner_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )
    owner_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class MetricObservation(Base, TimestampMixin):
    __tablename__ = "metric_observations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    metric_id: Mapped[str] = mapped_column(String(36), ForeignKey("metrics.id"), nullable=False, index=True)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    value_type: Mapped[str] = mapped_column(String(20), nullable=False, default="actual")
    source: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    evidence_ref: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    supersedes_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("metric_observations.id"), nullable=True
    )
    superseded_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("metric_observations.id"), nullable=True, index=True
    )
    #: Unique per metric+period+revision: concurrent duplicate writes fail here.
    observation_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    recorded_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    recorded_by_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class ExperimentOutcome(Base, TimestampMixin):
    __tablename__ = "experiment_outcomes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    experiment_id: Mapped[str] = mapped_column(String(36), ForeignKey("experiments.id"), nullable=False, index=True)
    #: Hash of the exact inputs; recomputing unchanged data returns the same row.
    outcome_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    classification: Mapped[str] = mapped_column(String(20), nullable=False)
    primary_metric: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    baseline_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    observed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_ids: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.2)
    limitations: Mapped[str] = mapped_column(Text, nullable=False, default="")
    criteria_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    source_result_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("experiment_results.id"), nullable=True
    )
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
