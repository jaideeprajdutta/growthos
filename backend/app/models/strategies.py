"""Growth strategy models - Stage 3 strategy generation and version history.

A strategy is the bridge between a Stage 2 diagnosis and a measurable
experiment. Each row keeps the founder-facing strategy narrative plus the
deterministic prioritisation inputs. ``StrategyVersion`` snapshots every
regeneration so history is never lost and regeneration cannot silently
overwrite a founder's edits.
"""

from sqlalchemy import Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id


class GrowthStrategy(Base, TimestampMixin):
    __tablename__ = "growth_strategies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    diagnostic_finding_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("diagnostic_findings.id"), nullable=True, index=True
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False, default="")
    target_segment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    growth_mechanism: Mapped[str] = mapped_column(Text, nullable=False, default="")
    growth_lever: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    supporting_diagnosis: Mapped[str] = mapped_column(Text, nullable=False, default="")
    assumptions: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    dependencies: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    risks: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    expected_impact: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # Deterministic prioritisation inputs (the model proposes them, scoring is
    # always recomputed by app.strategies.scoring).
    impact: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    urgency: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    effort: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    cost: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    time_to_learn_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    priority_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    priority_breakdown: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    status: Mapped[str] = mapped_column(String(50), nullable=False, default="proposed")
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="ai")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # Stable fingerprint (company + diagnosis + normalised title) used to make
    # regeneration idempotent instead of creating duplicates.
    generation_key: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    superseded_by: Mapped[str | None] = mapped_column(String(36), nullable=True)

    evidence_ids: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ai_usage_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class StrategyVersion(Base, TimestampMixin):
    """Immutable snapshot of a strategy taken before it is regenerated/edited."""

    __tablename__ = "strategy_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("growth_strategies.id"), nullable=False, index=True
    )
    company_id: Mapped[str] = mapped_column(String(36), ForeignKey("companies.id"), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    change_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="Regenerated")
