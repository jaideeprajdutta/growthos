"""Stage 3 strategy and experiment generation.

Turns the latest Stage 1 intelligence report and Stage 2 growth diagnosis into
founder-facing strategies, each with concrete, measurable experiments.

AI writes the analysis; deterministic code owns everything that must be
reliable: evidence and diagnosis validation, grounding checks, bounded repair,
deduplication, version snapshots, priority arithmetic and persistence. A
partial AI payload never discards valid items, and a repeated request never
creates uncontrolled duplicates.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.client import AIError
from app.ai.grounding import find_unsupported_claims, numeric_tokens, supporting_tokens
from app.ai.prompts import UNTRUSTED_EVIDENCE_INSTRUCTION
from app.ai.structured import generate_structured
from app.core.exceptions import DomainValidationError
from app.diagnostics.run import GROWTH_DIMENSIONS, framework_for_business_model
from app.models import (
    Company,
    CompanyIntelligenceProfile,
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    Experiment,
    GrowthStrategy,
    IntelligenceFinding,
    IntelligenceReport,
    StrategyVersion,
    utc_now,
)
from app.research import evidence_quality
from app.schemas.strategies import StrategyRepairPayload
from app.strategies import calibration, scoring
from app.strategies.snapshots import strategy_snapshot

logger = logging.getLogger("growthos.strategies")

MAX_STRATEGIES = 6
MAX_EXPERIMENTS_PER_STRATEGY = 3
MAX_EVIDENCE_RECORDS = 40
MAX_EVIDENCE_CHARS = 30_000
# Bounded repair: extra AI calls are capped per generation.
MAX_REPAIR_ATTEMPTS = 3
# A repeated request inside this window reuses what was already persisted.
IDEMPOTENCY_SECONDS = 120

STRATEGY_STATUSES = ("proposed", "active", "validated", "archived", "superseded")


# -- AI payload ---------------------------------------------------------------


class ExperimentDesignPayload(BaseModel):
    name: str = Field(default="", max_length=300)
    hypothesis: str = Field(default="", max_length=4000)
    target_segment: str = Field(default="", max_length=2000)
    intervention: str = Field(default="", max_length=4000)
    execution_method: str = Field(default="", max_length=4000)
    primary_metric: str = Field(default="", max_length=1000)
    secondary_metrics: list[str] = Field(default_factory=list)
    guardrail_metrics: list[str] = Field(default_factory=list)
    # A baseline is a measured value tied to one evidence record. Context and
    # instructions are separate so they can never be mistaken for a company KPI.
    baseline_metric: str = Field(default="", max_length=1000)
    baseline_value: str = Field(default="", max_length=500)
    baseline_evidence_id: str = Field(default="", max_length=36)
    baseline_context: str = Field(default="", max_length=3000)
    baseline_instruction: str = Field(default="", max_length=3000)
    target_notes: str = Field(default="", max_length=2000)
    measurement_methodology: str = Field(default="", max_length=4000)
    duration_days: int = Field(default=30, ge=0, le=1000)
    effort: int = Field(default=3, ge=0, le=100)
    cost: int = Field(default=3, ge=0, le=100)
    time_to_learn_days: int = Field(default=30, ge=0, le=1000)
    dependencies: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    success_criteria: str = Field(default="", max_length=3000)
    failure_criteria: str = Field(default="", max_length=3000)
    inconclusive_criteria: str = Field(default="", max_length=3000)
    evidence_ids: list[str] = Field(default_factory=list)
    reasoning: str = Field(default="", max_length=4000)


class StrategyPayload(BaseModel):
    title: str = Field(default="", max_length=300)
    objective: str = Field(default="", max_length=6000)
    target_segment: str = Field(default="", max_length=4000)
    growth_mechanism: str = Field(default="", max_length=6000)
    # Kept as plain text in the AI payload so one bad value cannot invalidate
    # the whole generation; the engine validates and coerces it.
    growth_lever: str = Field(default="growth_operations", max_length=100)
    supporting_diagnosis: str = Field(default="", max_length=6000)
    diagnostic_finding_id: str = Field(default="", max_length=36)
    assumptions: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    expected_impact: str = Field(default="", max_length=6000)
    impact: int = Field(default=3, ge=0, le=100)
    confidence: float = Field(default=0.5, ge=-10, le=10)
    urgency: int = Field(default=3, ge=0, le=100)
    effort: int = Field(default=3, ge=0, le=100)
    cost: int = Field(default=3, ge=0, le=100)
    time_to_learn_days: int = Field(default=30, ge=0, le=2000)
    evidence_ids: list[str] = Field(default_factory=list)
    experiments: list[ExperimentDesignPayload] = Field(default_factory=list)


class StrategiesPayload(BaseModel):
    summary: str = Field(default="", max_length=5000)
    strategies: list[StrategyPayload] = Field(default_factory=list)


@dataclass
class GenerationResult:
    generation_id: str
    status: str
    created: int = 0
    updated: int = 0
    skipped: int = 0
    experiments_created: int = 0
    experiments_updated: int = 0
    rejected: list[dict] = field(default_factory=list)
    strategies: list[GrowthStrategy] = field(default_factory=list)
    model: str | None = None


# -- helpers ------------------------------------------------------------------


def _normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _generation_key(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _clamp_int(value, low: int, high: int, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _clean_list(values: list | None, limit: int = 12, max_length: int = 500) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        text = str(value).strip()[:max_length]
        key = _normalise(text)
        if not text or key in seen:
            continue
        seen.add(key)
        result.append(text)
        if len(result) >= limit:
            break
    return result


def _strategy_texts(item: StrategyPayload) -> list[str]:
    texts = [
        item.title,
        item.objective,
        item.target_segment,
        item.growth_mechanism,
        item.supporting_diagnosis,
        item.expected_impact,
        *item.assumptions,
        *item.dependencies,
        *item.risks,
    ]
    return [text for text in texts if text and text.strip()]


def _experiment_texts(item: ExperimentDesignPayload) -> list[str]:
    texts = [
        item.name,
        item.hypothesis,
        item.target_segment,
        item.intervention,
        item.execution_method,
        item.primary_metric,
        *item.secondary_metrics,
        *item.guardrail_metrics,
        item.baseline_metric,
        item.baseline_value,
        item.baseline_context,
        item.baseline_instruction,
        item.target_notes,
        item.measurement_methodology,
        *item.dependencies,
        *item.risks,
        item.success_criteria,
        item.failure_criteria,
        item.inconclusive_criteria,
        item.reasoning,
    ]
    return [text for text in texts if text and text.strip()]


def _unsupported(texts: list[str], statements: list[str]) -> list[str]:
    return [text for text in texts if text and find_unsupported_claims(text, statements)]


def _design_json(item: ExperimentDesignPayload, evidence_ids: list[str]) -> dict:
    return {
        "primaryMetric": item.primary_metric.strip(),
        "secondaryMetrics": _clean_list(item.secondary_metrics, limit=10),
        "measurementMethodology": item.measurement_methodology.strip(),
        "durationDays": _clamp_int(item.duration_days, 1, 180, 30),
        "effortLevel": _clamp_int(item.effort, 1, 5, 3),
        "costLevel": _clamp_int(item.cost, 1, 5, 3),
        "timeToLearnDays": _clamp_int(item.time_to_learn_days, 1, 180, 30),
        "dependencies": _clean_list(item.dependencies),
        "risks": _clean_list(item.risks),
        "assumptions": _clean_list(item.assumptions),
        "successCriteria": item.success_criteria.strip(),
        "failureCriteria": item.failure_criteria.strip(),
        "inconclusiveCriteria": item.inconclusive_criteria.strip(),
        "evidenceIds": evidence_ids,
        "reasoning": item.reasoning.strip(),
        "baselineGuidance": "",
    }


# -- prompt -------------------------------------------------------------------


def build_strategy_prompt(
    company: Company,
    profile,
    report: IntelligenceReport | None,
    intelligence_findings: list,
    diagnosis_run: DiagnosticRun,
    diagnostic_findings: list,
    evidence_rows: list,
    existing_strategies: list,
) -> str:
    diversity = evidence_quality.diversity_summary(evidence_rows, company.website)
    domains = ", ".join(f"{domain} ({count})" for domain, count in sorted(diversity["domains"].items())) or "none"
    report_sections = (report.sections or {}) if report is not None else {}
    lines = [
        "You are a senior growth strategist designing Stage 3 of a growth operating system for ONE specific company.",
        "A strategy is not a slogan: it must explain the objective, who it serves, the mechanism that creates growth,",
        "the growth lever, the diagnosis it answers, its assumptions, dependencies, risks and expected impact.",
        "Experiments must be concrete enough that a founder can run them next week and decide afterwards.",
        "",
        "## Non-negotiable rules",
        "- Use only the supplied Stage 1 intelligence, Stage 2 diagnosis and evidence. Never invent facts.",
        "- Never invent metrics, baselines, revenue, conversion rates, customer counts, prices or timelines.",
        "- Baseline values may be stated ONLY when the evidence states the measured number for that metric.",
        "  Use baseline_metric + baseline_value + baseline_evidence_id for a measured baseline. Put evidence",
        "  context in baseline_context and how to establish a baseline in baseline_instruction. Never put",
        "  market facts, qualitative evidence or a plan into baseline_value.",
        "- Targets are targets or assumptions, never guarantees. Label them clearly and never project revenue.",
        "- Never write numeric thresholds, time windows, sample sizes or percentages in prose (for example",
        "  '24 hours', '50% of users', 'p<0.05') unless the evidence states them. Name the metric instead and",
        "  explain in the measurement methodology how it will be computed.",
        "- Cite evidence IDs exactly as listed. Do not cite an ID that is not in the evidence list.",
        "- diagnostic_finding_id must be the exact id of one Stage 2 finding listed below; the strategy must answer it.",
        "- growth_lever must be one of the ten dimension keys below and should match the diagnosis dimension.",
        "- Do not recommend vague actions ('improve marketing', 'increase engagement'). Name the segment, the",
        "  intervention, the channel or surface, and the observable change.",
        "- Respect sandbox/pilot/early-access qualifiers; never describe gated capability as generally available.",
        "- Prefer 2-5 strong strategies over many weak ones, and 1-3 experiments per strategy.",
        "- Be concise: 1-3 sentences per field, at most 4 strategies and at most 2 experiments per strategy.",
        "",
        "## Ten growth dimensions (growth lever keys)",
        *(f"- {key}: {text}" for key, text in GROWTH_DIMENSIONS.items()),
        "",
        "## Company",
        f"- Name: {company.name}",
        f"- Website: {company.website or 'unknown'}",
        f"- Industry: {company.industry or 'unknown'}",
        f"- Business model: {company.business_model}",
        f"- Stage: {company.business_stage}",
        f"- Target audience: {company.target_audience or 'unknown'}",
        f"- Description: {company.company_description or 'unknown'}",
        f"- Main product/service: {company.main_product_or_service or 'unknown'}",
        f"- Strategic priorities: {profile.strategic_priorities if profile else 'none recorded'}",
        f"- Acquisition channels: {profile.customer_acquisition_channels if profile else 'unknown'}",
        "",
        "## Business-model lens",
        framework_for_business_model(company.business_model),
    ]
    if report_sections:
        lines += ["", "## Stage 1 intelligence report (latest)"]
        for name, text in report_sections.items():
            if text:
                lines.append(f"- {name}: {str(text)[:1200]}")
    if intelligence_findings:
        lines += [
            "",
            "## Stage 1 intelligence findings",
            *(f"- [{finding.category}] {finding.title} - {finding.description or ''}" for finding in intelligence_findings[:30]),
        ]
    lines += [
        "",
        "## Stage 2 diagnosis (latest run)",
        f"- Run id: {diagnosis_run.id}",
        f"- Overall assessment: {diagnosis_run.summary or 'not recorded'}",
        "- Findings (use the exact id as diagnostic_finding_id):",
    ]
    for finding in diagnostic_findings:
        metadata = finding.metadata_json or {}
        lines.append(
            f"- id={finding.id} | dimension={finding.dimension} | category={finding.category} | "
            f"problem={finding.problem_statement or ''} | description={finding.description or ''} | "
            f"root cause={finding.root_cause_hypothesis or ''} | impact={metadata.get('impact')} | "
            f"urgency={metadata.get('urgency')} | effort={metadata.get('effort')} | "
            f"confidence={finding.confidence} | evidence={', '.join(finding.evidence_ids or []) or 'none'}"
        )
    lines += [
        "",
        f"## Evidence ({len(evidence_rows)} ranked records; domains: {domains})",
        UNTRUSTED_EVIDENCE_INSTRUCTION,
        *(
            f"- {evidence.id} | {evidence.source_url} | {evidence.dimension} | {evidence.extracted_statement or ''}"
            for evidence in evidence_rows
        ),
        "",
        "## Existing strategies (do not duplicate or reword these)",
        *(
            [f"- {strategy.title} [{strategy.status}] - {(strategy.objective or '')[:240]}" for strategy in existing_strategies[:20]]
            if existing_strategies
            else ["- None recorded yet."]
        ),
        "",
        "Produce the strategies now. Every experiment must state a testable hypothesis, the exact intervention,",
        "primary/secondary/guardrail metrics, measurement methodology, duration, effort, cost, time to learn,",
        "dependencies, risks, and explicit success/failure/inconclusive criteria. Separate a measured baseline",
        "from evidence context and from instructions to establish one.",
    ]
    return "\n".join(lines)


# -- generation ---------------------------------------------------------------


def _model_inputs(payload: StrategyPayload) -> dict:
    return {
        "impact": payload.impact,
        "confidence": payload.confidence,
        "urgency": payload.urgency,
        "effort": payload.effort,
        "cost": payload.cost,
        "time_to_learn_days": payload.time_to_learn_days,
    }


def _priority_for(inputs: dict, dependencies: list[str]) -> tuple[int, dict]:
    """Score from plain inputs without constructing a throwaway ORM object."""
    holder = SimpleNamespace(**inputs, dependencies=dependencies)
    breakdown = scoring.explain_strategy(holder)
    return breakdown["score"], breakdown


def _diagnosis_statements(finding: DiagnosticFinding | None, evidence_by_id: dict) -> list[str]:
    statements: list[str] = []
    for evidence_id in (finding.evidence_ids or []) if finding is not None else []:
        evidence = evidence_by_id.get(evidence_id)
        if evidence is not None and evidence.extracted_statement:
            statements.append(evidence.extracted_statement)
    return statements


def _repair_strategy(
    payload: StrategyPayload,
    evidence_rows: list,
    statements: list[str],
    unsupported: list[str],
) -> StrategyPayload | None:
    cited = [evidence for evidence in evidence_rows if evidence.id in set(payload.evidence_ids)]
    lines = [
        "Your previous growth strategy was rejected by the evidence validator.",
        f"Validator feedback: {unsupported[0]}",
        "",
        "Rejected strategy:",
        json.dumps(payload.model_dump(), ensure_ascii=False)[:6000],
        "",
        "Evidence you may use (only these ids):",
        *(
            f"- {evidence.id} | {evidence.source_url} | {evidence.extracted_statement or ''} | {(evidence.supporting_excerpt or '')[:500]}"
            for evidence in cited
        ),
        "",
        "Rewrite the strategy text so every claim is supported by the evidence.",
        "Remove every number, baseline, absolute or guaranteed claim the evidence does not support.",
        "Keep the same diagnosis and intent; do not add new facts.",
    ]
    try:
        repaired = generate_structured(
            StrategyRepairPayload,
            "\n".join(lines),
            system_prompt=(
                "You repair a growth strategy so every claim is supported by the cited evidence. "
                "Never invent numbers, baselines or guarantees."
            ),
        ).result
    except Exception as exc:  # a failed repair must not abort the generation
        logger.warning("Strategy repair failed: %s", exc)
        return None

    candidate = payload.model_copy(
        update={
            "title": repaired.title,
            "objective": repaired.objective,
            "target_segment": repaired.target_segment,
            "growth_mechanism": repaired.growth_mechanism,
            "supporting_diagnosis": repaired.supporting_diagnosis,
            "expected_impact": repaired.expected_impact,
            "assumptions": repaired.assumptions,
            "dependencies": repaired.dependencies,
            "risks": repaired.risks,
        }
    )
    if _unsupported(_strategy_texts(candidate), statements):
        return None
    return candidate


_METRIC_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "average",
        "avg",
        "by",
        "count",
        "current",
        "for",
        "from",
        "in",
        "number",
        "of",
        "on",
        "per",
        "rate",
        "the",
        "to",
        "total",
        "user",
        "users",
        "with",
    }
)


def _metric_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {word for word in words if word not in _METRIC_STOPWORDS and len(word) > 1}


def _metric_related(baseline_metric: str, primary_metric: str) -> bool:
    """Conservative match: a baseline must describe the primary metric.

    Exact normalised equality always passes. Otherwise at least one meaningful
    token must be shared and neither side may be empty; this rejects market
    facts (for example a store count) being attached to a conversion test.
    """
    left = _metric_tokens(baseline_metric)
    right = _metric_tokens(primary_metric)
    if not left or not right:
        return False
    if _normalise(baseline_metric) == _normalise(primary_metric):
        return True
    return bool(left & right)


def _resolve_baseline(
    design: ExperimentDesignPayload,
    evidence_by_id: dict,
    design_cited: list[str],
) -> tuple[str, dict]:
    """Validate a measured baseline; return (experiment baseline text, design fields).

    A baseline is accepted only when it is numeric, names the experiment's
    primary metric, cites a real evidence record, and that evidence states the
    same number. Everything else stays visibly separated as context or as an
    instruction to establish the baseline.
    """
    metric = (design.baseline_metric or "").strip()[:1000]
    value = (design.baseline_value or "").strip()[:500]
    evidence_id = (design.baseline_evidence_id or "").strip()
    context = (design.baseline_context or "").strip()[:3000]
    instruction = (design.baseline_instruction or "").strip()[:3000]
    updates = {
        "baselineMetric": metric,
        "baselineValue": "",
        "baselineEvidenceId": "",
        "baselineContext": context,
        "baselineGuidance": instruction,
        "baselineRejected": "",
    }
    if not value:
        return "", updates

    reason = ""
    evidence = evidence_by_id.get(evidence_id)
    if evidence is None or evidence_id not in design_cited:
        reason = "The cited baseline evidence is not a valid evidence record for this experiment."
    elif not metric:
        reason = "A baseline value needs a metric name."
    elif not _metric_related(metric, design.primary_metric):
        reason = "The baseline metric does not match the experiment's primary metric."
    elif not numeric_tokens(value):
        reason = "A baseline must be a recorded number, not a qualitative description."
    else:
        statements = [evidence.extracted_statement or "", evidence.supporting_excerpt or ""]
        if numeric_tokens(value) - supporting_tokens(statements):
            reason = "The cited evidence does not state this baseline value."

    if reason:
        updates["baselineRejected"] = f"{metric or '(no metric)'} {value} - {reason}"
        # The unsupported number is never repeated in the context that the UI
        # renders: only the labelled rejection metadata keeps it for audit.
        updates["baselineContext"] = (
            (context + " " if context else "")
            + "A proposed baseline value was discarded because it could not be "
            "traced to the cited evidence for this metric."
        ).strip()
        return "", updates

    updates["baselineValue"] = value
    updates["baselineEvidenceId"] = evidence_id
    return f"{metric}: {value} (evidence {evidence_id})", updates


def _design_problems(design: ExperimentDesignPayload) -> list[str]:
    """Concrete reasons an experiment design is not actionable yet."""
    problems: list[str] = []
    if len((design.hypothesis or "").strip()) < 20:
        problems.append("Hypothesis is missing or too vague.")
    if not design.primary_metric.strip() or not design.measurement_methodology.strip():
        problems.append("Missing a primary metric or measurement methodology.")
    if not (
        design.success_criteria.strip()
        and design.failure_criteria.strip()
        and design.inconclusive_criteria.strip()
    ):
        problems.append("Missing success, failure or inconclusive criteria.")
    if not design.baseline_value.strip() and not design.baseline_instruction.strip():
        problems.append("A measured baseline or an instruction to establish one is required.")
    return problems


def _repair_experiment(
    design: ExperimentDesignPayload,
    evidence_rows: list,
    statements: list[str],
    feedback: str,
) -> ExperimentDesignPayload | None:
    cited = [evidence for evidence in evidence_rows if evidence.id in set(design.evidence_ids)]
    lines = [
        "Your previous experiment design was rejected by the validator.",
        f"Validator feedback: {feedback}",
        "",
        "Rejected design:",
        json.dumps(design.model_dump(), ensure_ascii=False)[:6000],
        "",
        "Evidence you may use (only these ids):",
        *(
            f"- {evidence.id} | {evidence.source_url} | {evidence.extracted_statement or ''} | {(evidence.supporting_excerpt or '')[:500]}"
            for evidence in cited
        ),
        "",
        "Rewrite the design so it is specific, testable and fully supported by the evidence.",
        "Remove every number, baseline, absolute or guaranteed claim the evidence does not support.",
        "Keep the primary metric, methodology and all three decision criteria.",
    ]
    try:
        repaired = generate_structured(
            ExperimentDesignPayload,
            "\n".join(lines),
            system_prompt=(
                "You repair an experiment design so every claim is supported by the cited evidence. "
                "Never invent numbers, baselines or guarantees."
            ),
        ).result
    except Exception as exc:  # a failed repair must not abort the generation
        logger.warning("Experiment repair failed: %s", exc)
        return None
    return repaired


def _recent_strategy(db: Session, company_id: str) -> GrowthStrategy | None:    return db.execute(
        select(GrowthStrategy)
        .where(GrowthStrategy.company_id == company_id, GrowthStrategy.source != "manual")
        .order_by(GrowthStrategy.updated_at.desc(), GrowthStrategy.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def generate_strategies(db: Session, company_id: str, force: bool = False) -> GenerationResult:
    """Generate, validate and persist strategies with linked experiments.

    Raises ``DomainValidationError`` when Stage 1/2 input is missing and
    ``AIError`` when AI is unavailable or nothing can be grounded.
    """
    company = db.get(Company, company_id)
    if company is None:
        raise DomainValidationError(f"Company {company_id} not found.")

    recent = _recent_strategy(db, company_id)
    if not force and recent is not None and recent.updated_at is not None:
        updated = recent.updated_at
        updated = updated if updated.tzinfo is not None else updated.replace(tzinfo=utc_now().tzinfo)
        if utc_now() - updated < timedelta(seconds=IDEMPOTENCY_SECONDS):
            existing = db.execute(
                select(GrowthStrategy)
                .where(GrowthStrategy.company_id == company_id)
                .order_by(GrowthStrategy.priority_score.desc(), GrowthStrategy.created_at.desc())
            ).scalars().all()
            return GenerationResult(
                generation_id=str(uuid4()),
                status="reused",
                skipped=len(existing),
                strategies=list(existing),
            )

    diagnosis_run = db.execute(
        select(DiagnosticRun)
        .where(DiagnosticRun.company_id == company_id)
        .order_by(DiagnosticRun.run_at.desc(), DiagnosticRun.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if diagnosis_run is None:
        raise DomainValidationError(
            "Run the growth diagnosis first - strategies need Stage 2 findings to answer."
        )
    diagnostic_findings = list(
        db.execute(
            select(DiagnosticFinding)
            .where(DiagnosticFinding.company_id == company_id, DiagnosticFinding.run_id == diagnosis_run.id)
            .order_by(DiagnosticFinding.created_at, DiagnosticFinding.id)
        ).scalars().all()
    )
    if not diagnostic_findings:
        raise DomainValidationError(
            "The latest diagnosis has no findings - re-run the growth diagnosis before generating strategies."
        )
    findings_by_id = {finding.id: finding for finding in diagnostic_findings}

    report = db.execute(
        select(IntelligenceReport)
        .where(IntelligenceReport.company_id == company_id)
        .order_by(IntelligenceReport.generated_at.desc(), IntelligenceReport.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    findings_query = select(IntelligenceFinding).where(IntelligenceFinding.company_id == company_id)
    if report is not None:
        findings_query = findings_query.where(IntelligenceFinding.report_id == report.id)
    intelligence_findings = list(
        db.execute(findings_query.order_by(IntelligenceFinding.created_at, IntelligenceFinding.id)).scalars().all()
    )
    profile = db.execute(
        select(CompanyIntelligenceProfile).where(CompanyIntelligenceProfile.company_id == company_id)
    ).scalar_one_or_none()

    all_evidence = list(
        db.execute(
            select(Evidence)
            .where(Evidence.company_id == company_id)
            .order_by(Evidence.collected_at, Evidence.id)
            .limit(500)
        ).scalars().all()
    )
    evidence_rows, _truncated = evidence_quality.rank_evidence(
        all_evidence, company.website, max_records=MAX_EVIDENCE_RECORDS, max_chars=MAX_EVIDENCE_CHARS
    )
    evidence_by_id = {evidence.id: evidence for evidence in all_evidence}
    valid_evidence_ids = set(evidence_by_id)

    existing_strategies = list(
        db.execute(
            select(GrowthStrategy)
            .where(GrowthStrategy.company_id == company_id)
            .order_by(GrowthStrategy.priority_score.desc(), GrowthStrategy.created_at.desc())
        ).scalars().all()
    )
    existing_by_key = {
        strategy.generation_key: strategy for strategy in existing_strategies if strategy.generation_key
    }
    existing_experiments = list(
        db.execute(select(Experiment).where(Experiment.company_id == company_id)).scalars().all()
    )
    experiments_by_key = {
        experiment.generation_key: experiment
        for experiment in existing_experiments
        if experiment.generation_key
    }

    prompt = build_strategy_prompt(
        company,
        profile,
        report,
        intelligence_findings,
        diagnosis_run,
        diagnostic_findings,
        evidence_rows,
        existing_strategies,
    )
    result = generate_structured(
        StrategiesPayload,
        prompt,
        system_prompt=(
            "You are a senior growth strategist. Produce specific, evidence-backed strategies and "
            "testable experiments for this company only. Cite evidence ids only when they appear in the "
            "provided evidence list. Never invent metrics, baselines, revenue projections or guarantees. "
            "Every strategy must answer one exact Stage 2 diagnostic finding id."
        ),
    )
    payload = result.result

    outcome = GenerationResult(
        generation_id=str(uuid4()),
        status="completed",
        model=result.usage.model or None,
    )
    repairs = 0
    seen_titles: set[str] = set()

    for item in payload.strategies[:MAX_STRATEGIES]:
        title = (item.title or "").strip()
        if not title:
            outcome.rejected.append({"kind": "strategy", "title": "(untitled)", "reason": "Missing title"})
            continue
        title_key = _normalise(title)
        if title_key in seen_titles:
            outcome.skipped += 1
            continue
        seen_titles.add(title_key)

        finding = findings_by_id.get(item.diagnostic_finding_id)
        if finding is None:
            outcome.rejected.append(
                {
                    "kind": "strategy",
                    "title": title[:200],
                    "reason": "Does not reference a valid Stage 2 diagnostic finding id.",
                }
            )
            continue

        # Evidence traceability: keep only this company's real ids and include
        # the diagnosis's own evidence so the strategy is grounded end-to-end.
        cited = [evidence_id for evidence_id in item.evidence_ids if evidence_id in valid_evidence_ids]
        for evidence_id in finding.evidence_ids or []:
            if evidence_id in valid_evidence_ids and evidence_id not in cited:
                cited.append(evidence_id)
        statements = [
            evidence_by_id[evidence_id].extracted_statement or ""
            for evidence_id in cited
            if evidence_by_id.get(evidence_id) is not None
        ]
        if not statements:
            statements = _diagnosis_statements(finding, evidence_by_id)

        unsupported = _unsupported(_strategy_texts(item), statements)
        if unsupported and repairs < MAX_REPAIR_ATTEMPTS:
            repairs += 1
            repaired = _repair_strategy(item, evidence_rows, statements, unsupported)
            if repaired is not None:
                item = repaired
                unsupported = []
        if unsupported:
            outcome.rejected.append(
                {
                    "kind": "strategy",
                    "title": title[:200],
                    "reason": f"Unsupported claim: {unsupported[0][:300]}",
                }
            )
            continue

        dependencies = _clean_list(item.dependencies)
        calibrated = calibration.calibrate_strategy_inputs(
            model_inputs=_model_inputs(item),
            finding=finding,
            cited_evidence=[
                evidence_by_id[evidence_id]
                for evidence_id in cited
                if evidence_by_id.get(evidence_id) is not None
            ],
            dependencies=dependencies,
            company_website=company.website,
        )
        priority, breakdown = _priority_for(calibrated, dependencies)
        breakdown["calibration"] = calibrated["calibration"]
        lever = item.growth_lever if item.growth_lever in GROWTH_DIMENSIONS else (
            finding.dimension if finding.dimension in GROWTH_DIMENSIONS else "growth_operations"
        )

        key = _generation_key(company_id, finding.id, title_key)
        existing = existing_by_key.get(key)
        strategy: GrowthStrategy
        if existing is not None and not force:
            outcome.skipped += 1
            outcome.strategies.append(existing)
            continue
        if existing is not None and existing.status in ("archived", "superseded"):
            # Preserve retired history: a regeneration creates a fresh row.
            existing = None
        if existing is not None:
            db.add(
                StrategyVersion(
                    strategy_id=existing.id,
                    company_id=company_id,
                    version=existing.version,
                    snapshot=strategy_snapshot(existing),
                    change_reason="Regenerated from Stage 1/2 evidence",
                )
            )
            strategy = existing
            strategy.version += 1
            strategy.source = "regenerated"
            outcome.updated += 1
        else:
            strategy = GrowthStrategy(
                company_id=company_id,
                generation_key=key,
                version=1,
                status="proposed",
                source="ai",
            )
            db.add(strategy)
            outcome.created += 1

        strategy.diagnostic_finding_id = finding.id
        strategy.title = title[:200]
        strategy.objective = item.objective.strip()
        strategy.target_segment = item.target_segment.strip()
        strategy.growth_mechanism = item.growth_mechanism.strip()
        strategy.growth_lever = lever
        strategy.supporting_diagnosis = item.supporting_diagnosis.strip() or (
            finding.problem_statement or finding.description or ""
        )
        strategy.assumptions = _clean_list(item.assumptions)
        strategy.dependencies = dependencies
        strategy.risks = _clean_list(item.risks)
        strategy.expected_impact = item.expected_impact.strip()
        strategy.impact = calibrated["impact"]
        strategy.confidence = calibrated["confidence"]
        strategy.urgency = calibrated["urgency"]
        strategy.effort = calibrated["effort"]
        strategy.cost = calibrated["cost"]
        strategy.time_to_learn_days = _clamp_int(item.time_to_learn_days, 1, 365, 30)
        strategy.priority_score = priority
        strategy.priority_breakdown = breakdown
        strategy.evidence_ids = cited
        strategy.model = result.usage.model or None
        strategy.ai_usage_json = {
            "input_tokens": result.usage.input_tokens,
            "output_tokens": result.usage.output_tokens,
            "model": result.usage.model,
            "generation_id": outcome.generation_id,
        }
        db.flush()
        outcome.strategies.append(strategy)

        seen_hypotheses: set[str] = set()
        for design in item.experiments[:MAX_EXPERIMENTS_PER_STRATEGY]:
            hypothesis = (design.hypothesis or "").strip()
            hypothesis_key = _normalise(hypothesis)
            if hypothesis_key in seen_hypotheses:
                outcome.skipped += 1
                continue
            seen_hypotheses.add(hypothesis_key)

            design_cited = [evidence_id for evidence_id in design.evidence_ids if evidence_id in valid_evidence_ids]
            for evidence_id in cited:
                if evidence_id not in design_cited:
                    design_cited.append(evidence_id)
            design_statements = [
                evidence_by_id[evidence_id].extracted_statement or ""
                for evidence_id in design_cited
                if evidence_by_id.get(evidence_id) is not None
            ]
            baseline_text, baseline_fields = _resolve_baseline(design, evidence_by_id, design_cited)
            # Ground the narrative without the raw baseline claim: it was
            # validated separately above, and a rejected claim must not leak
            # its number into the rendered context.
            grounding_design = design.model_copy(
                update={
                    "baseline_value": "",
                    "baseline_evidence_id": "",
                    "baseline_context": baseline_fields["baselineContext"],
                    "baseline_instruction": baseline_fields["baselineGuidance"],
                }
            )
            problems = _design_problems(design)
            design_unsupported = _unsupported(
                _experiment_texts(grounding_design), design_statements or statements
            )
            if (problems or design_unsupported) and repairs < MAX_REPAIR_ATTEMPTS:
                repairs += 1
                repaired = _repair_experiment(
                    design,
                    evidence_rows,
                    design_statements or statements,
                    (problems + design_unsupported)[0],
                )
                if repaired is not None:
                    design = repaired
                    hypothesis = (design.hypothesis or "").strip()
                    hypothesis_key = _normalise(hypothesis)
                    design_cited = [
                        evidence_id for evidence_id in design.evidence_ids if evidence_id in valid_evidence_ids
                    ]
                    for evidence_id in cited:
                        if evidence_id not in design_cited:
                            design_cited.append(evidence_id)
                    design_statements = [
                        evidence_by_id[evidence_id].extracted_statement or ""
                        for evidence_id in design_cited
                        if evidence_by_id.get(evidence_id) is not None
                    ]
                    baseline_text, baseline_fields = _resolve_baseline(design, evidence_by_id, design_cited)
                    grounding_design = design.model_copy(
                        update={
                            "baseline_value": "",
                            "baseline_evidence_id": "",
                            "baseline_context": baseline_fields["baselineContext"],
                            "baseline_instruction": baseline_fields["baselineGuidance"],
                        }
                    )
                    problems = _design_problems(design)
                    design_unsupported = _unsupported(
                        _experiment_texts(grounding_design), design_statements or statements
                    )
            if problems:
                outcome.rejected.append(
                    {"kind": "experiment", "title": design.name or hypothesis[:120], "reason": problems[0]}
                )
                continue
            if design_unsupported:
                outcome.rejected.append(
                    {
                        "kind": "experiment",
                        "title": design.name or hypothesis[:120],
                        "reason": f"Unsupported claim: {design_unsupported[0][:300]}",
                    }
                )
                continue

            experiment_key = _generation_key(key, hypothesis_key)
            existing_experiment = experiments_by_key.get(experiment_key)
            design_json = _design_json(design, design_cited)
            design_json.update(baseline_fields)
            experiment_priority = scoring.score_experiment(
                strategy_priority=priority,
                effort=design_json["effortLevel"],
                cost=design_json["costLevel"],
                time_to_learn_days=design_json["timeToLearnDays"],
            )
            design_json["priorityBreakdown"] = scoring.explain_experiment(
                strategy_priority=priority,
                effort=design_json["effortLevel"],
                cost=design_json["costLevel"],
                time_to_learn_days=design_json["timeToLearnDays"],
            )
            if existing_experiment is not None and not force:
                outcome.skipped += 1
                continue
            if existing_experiment is not None and existing_experiment.status not in ("proposed", "approved"):
                outcome.rejected.append(
                    {
                        "kind": "experiment",
                        "title": design.name or hypothesis[:120],
                        "reason": (
                            f"An experiment with this design is already {existing_experiment.status}; "
                            "its history is preserved."
                        ),
                    }
                )
                continue
            if existing_experiment is not None:
                experiment = existing_experiment
                experiment.strategy_id = strategy.id
                experiment.diagnostic_finding_id = finding.id
                experiment.design_json = design_json
                experiment.priority_score = experiment_priority
                experiment.source = "regenerated"
                outcome.experiments_updated += 1
            else:
                experiment = Experiment(
                    company_id=company_id,
                    strategy_id=strategy.id,
                    diagnostic_finding_id=finding.id,
                    generation_key=experiment_key,
                    source="ai",
                    status="proposed",
                )
                db.add(experiment)
                experiments_by_key[experiment_key] = experiment
                outcome.experiments_created += 1
            experiment.name = (design.name or hypothesis)[:200]
            experiment.description = (
                f"AI-designed experiment for strategy: {title}. "
                f"Target: {design.target_segment or 'see strategy'}."
            )[:4000]
            experiment.hypothesis = hypothesis[:1000]
            experiment.problem = (finding.problem_statement or finding.description or "")[:2000]
            experiment.action = (design.intervention or design.execution_method)[:2000]
            experiment.target_audience = design.target_segment[:2000]
            experiment.success_metric = design.primary_metric[:2000]
            experiment.baseline = baseline_text[:2000]
            experiment.target = design.target_notes[:2000]
            experiment.guardrail_metrics = _clean_list(design.guardrail_metrics, limit=20)
            experiment.owner = ""
            experiment.priority_score = experiment_priority
            experiment.design_json = design_json
            if existing_experiment is None:
                experiment.decision_history = [
                    {
                        "from": None,
                        "to": "proposed",
                        "status": "proposed",
                        "actor": "strategy-generation",
                        "note": f"Designed from strategy: {title}",
                        "at": utc_now().isoformat(),
                    }
                ]

    if outcome.created == 0 and outcome.updated == 0:
        db.rollback()
        if outcome.skipped > 0 and outcome.strategies:
            # Everything already exists: report reuse instead of paying for a
            # duplicate or pretending new work happened.
            outcome.status = "reused"
            outcome.strategies.sort(key=lambda item: (-(item.priority_score or 0), item.title))
            return outcome
        if outcome.rejected:
            raise AIError(
                "Strategy generation produced no grounded strategies: "
                + "; ".join(item["reason"] for item in outcome.rejected[:3])
            )
        raise AIError("Strategy generation returned no strategies.")

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    for strategy in outcome.strategies:
        db.refresh(strategy)
    outcome.strategies.sort(key=lambda item: (-(item.priority_score or 0), item.title))
    outcome.status = "partial" if outcome.rejected else "completed"
    return outcome
