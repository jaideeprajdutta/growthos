"""Evidence-grounded intelligence reports for one research run.

Every statement is generated from persisted ``Evidence`` rows that belong to
the same research run and company. Citations are validated before anything is
written: a report that cites unknown, fabricated or cross-workspace evidence -
or a factual finding without evidence - is rejected as a whole. It is never
trimmed and accepted, and no replacement findings are invented.

The existing company-level generator (``app/intelligence/report.py``) stays as
is; this module is the run-scoped, strict-citation path used by the research
lifecycle.
"""

import logging

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.prompts import UNTRUSTED_EVIDENCE_INSTRUCTION
from app.ai.structured import generate_structured
from app.models import Company, Evidence, IntelligenceFinding, IntelligenceReport, ResearchRun

logger = logging.getLogger("growthos.research.report")

MAX_EVIDENCE_RECORDS = 40
MAX_EVIDENCE_CHARS = 20_000
MAX_EXCERPT_CHARS = 800

SECTION_NAMES = (
    "company_overview",
    "products_and_services",
    "business_model",
    "target_customers",
    "value_proposition",
    "market_context",
    "competitive_landscape",
    "recent_developments",
    "customer_voice",
    "strengths_and_weaknesses",
    "risks_and_unknowns",
    "information_gaps",
)

SYSTEM_PROMPT = (
    "You are a senior business-intelligence analyst writing for a founder. "
    "Use only the supplied evidence. Cite evidence IDs exactly as given, never invent IDs, "
    "metrics, market sizes, competitors or customer counts. If the evidence does not cover a "
    "section, say so instead of filling it with generic text. Distinguish facts from "
    "hypotheses, opportunities, risks and unknowns, and state confidence honestly. "
    "Evidence marked as image-derived is an unverified model interpretation of a "
    "picture: never restate it as a textual fact."
)


class ReportGenerationError(Exception):
    """Report generation failed; the research result itself is kept."""


class ReportValidationError(ReportGenerationError):
    """The AI draft cited evidence that was not in the supplied evidence set."""


class ReportSections(BaseModel):
    """The twelve intelligence sections, each grounded in supplied evidence."""

    company_overview: str = ""
    products_and_services: str = ""
    business_model: str = ""
    target_customers: str = ""
    value_proposition: str = ""
    market_context: str = ""
    competitive_landscape: str = ""
    recent_developments: str = ""
    customer_voice: str = ""
    strengths_and_weaknesses: str = ""
    risks_and_unknowns: str = ""
    information_gaps: str = ""


class ReportFinding(BaseModel):
    """One finding. ``kind`` keeps facts distinct from interpretation."""

    title: str
    kind: str = Field(description="One of: fact, hypothesis, opportunity, risk, unknown")
    description: str
    evidence_ids: list[str]
    confidence: float = Field(default=0.5, ge=0, le=1)
    limitation: str | None = None

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, value: str) -> str:
        allowed = {"fact", "hypothesis", "opportunity", "risk", "unknown"}
        return value if value in allowed else "hypothesis"


class IntelligenceReportDraft(BaseModel):
    """Validated AI output before persistence."""

    executive_summary: str
    sections: ReportSections
    findings: list[ReportFinding]
    confidence: float = Field(default=0.5, ge=0, le=1)
    evidence_limitations: list[str] = []


def collect_evidence(db: Session, run: ResearchRun) -> tuple[list[Evidence], bool]:
    """Evidence for this run only, bounded by record count and characters.

    Scoping on both ``run_id`` and ``company_id`` means another workspace's
    evidence can never enter the prompt. Returns ``(rows, truncated)``.
    """
    rows = (
        db.execute(
            select(Evidence)
            .where(Evidence.run_id == run.id, Evidence.company_id == run.company_id)
            .order_by(Evidence.collected_at, Evidence.id)
            .limit(MAX_EVIDENCE_RECORDS + 1)
        )
        .scalars()
        .all()
    )
    truncated = len(rows) > MAX_EVIDENCE_RECORDS
    rows = list(rows[:MAX_EVIDENCE_RECORDS])

    kept: list[Evidence] = []
    used = 0
    for row in rows:
        cost = (
            len(row.extracted_statement or "")
            + min(len(row.supporting_excerpt or ""), MAX_EXCERPT_CHARS)
            + len(row.source_url or "")
            + 120
        )
        if kept and used + cost > MAX_EVIDENCE_CHARS:
            truncated = True
            break
        kept.append(row)
        used += cost
    return kept, truncated


def build_prompt(company: Company | None, run: ResearchRun, evidence_rows: list[Evidence], truncated: bool) -> str:
    lines = [
        "Write a company intelligence report from the evidence below.",
        f"Company: {company.name if company else 'unknown'} ({company.website if company else run.source_url})",
        f"Research source: {run.source_url}",
        f"Evidence records supplied: {len(evidence_rows)}{' (truncated to fit the input budget)' if truncated else ''}",
        "",
        "Each evidence line is: ID | source URL | source type | agent | date | statement | excerpt.",
        "Cite IDs exactly as shown. Do not cite an ID that is not listed.",
        UNTRUSTED_EVIDENCE_INSTRUCTION,
        "",
        "## Evidence",
    ]
    for row in evidence_rows:
        reliability = row.reliability_json or {}
        statement = (row.extracted_statement or "").strip()
        if reliability.get("imageAnalysis"):
            # Keep the model from promoting a picture reading to a fact.
            statement += " [image-derived interpretation; unverified, not a textual fact]"
        lines.append(
            " | ".join(
                [
                    row.id,
                    row.source_url,
                    row.source_type,
                    str(reliability.get("agent") or "website"),
                    row.observation_date or "unknown date",
                    statement,
                    (row.supporting_excerpt or "").strip()[:MAX_EXCERPT_CHARS],
                ]
            )
        )
    return "\n".join(lines)


def validate_draft(draft: IntelligenceReportDraft, evidence_by_id: dict[str, Evidence]) -> None:
    """Reject the whole draft on any invalid or missing citation."""
    problems: list[str] = []
    for index, finding in enumerate(draft.findings, start=1):
        if not finding.evidence_ids:
            problems.append(f"finding {index} ({finding.title!r}) cites no evidence")
            continue
        for evidence_id in finding.evidence_ids:
            if evidence_id not in evidence_by_id:
                problems.append(f"finding {index} ({finding.title!r}) cites unknown evidence {evidence_id!r}")
    if draft.findings and not any(finding.kind == "fact" for finding in draft.findings):
        problems.append("no finding is marked as a fact")
    if problems:
        raise ReportValidationError("Report rejected: " + "; ".join(problems[:6]))


def find_run_report(db: Session, run: ResearchRun) -> IntelligenceReport | None:
    return (
        db.execute(
            select(IntelligenceReport)
            .where(IntelligenceReport.run_id == run.id, IntelligenceReport.company_id == run.company_id)
            .order_by(IntelligenceReport.version.desc())
        )
        .scalars()
        .first()
    )


def _next_version(db: Session, company_id: str) -> int:
    latest = (
        db.execute(
            select(IntelligenceReport)
            .where(IntelligenceReport.company_id == company_id)
            .order_by(IntelligenceReport.version.desc())
        )
        .scalars()
        .first()
    )
    return (latest.version + 1) if latest is not None else 1


def generate_run_report(
    db: Session,
    run: ResearchRun,
    *,
    client=None,
    retries: int = 3,
    usage_guard=None,
) -> IntelligenceReport:
    """Generate and persist one report for ``run`` (idempotent per run).

    Raises ``ReportGenerationError`` when there is no evidence, and the AI
    layer's ``AIError`` when no provider can answer - in both cases nothing is
    persisted and the research results stay intact.
    """
    existing = find_run_report(db, run)
    if existing is not None:
        return existing

    evidence_rows, truncated = collect_evidence(db, run)
    if not evidence_rows:
        raise ReportGenerationError("No evidence is available for this research run, so no report was generated.")

    company = db.get(Company, run.company_id)
    prompt = build_prompt(company, run, evidence_rows, truncated)
    result = generate_structured(
        IntelligenceReportDraft,
        prompt,
        system_prompt=SYSTEM_PROMPT,
        client=client,
        retries=retries,
        usage_guard=usage_guard,
    )
    draft = result.result
    usage = result.usage
    evidence_by_id = {row.id: row for row in evidence_rows}
    validate_draft(draft, evidence_by_id)

    # Another worker may have written the report while the model was running.
    existing = find_run_report(db, run)
    if existing is not None:
        return existing

    report = IntelligenceReport(
        company_id=run.company_id,
        run_id=run.id,
        version=_next_version(db, run.company_id),
        executive_summary=draft.executive_summary or None,
        sections=draft.sections.model_dump(),
        findings_count=len(draft.findings),
        ai_usage_json={
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "model": usage.model,
            "evidence_count": len(evidence_rows),
            "evidence_truncated": truncated,
            "confidence": draft.confidence,
            "evidence_limitations": draft.evidence_limitations,
            "cited_evidence_ids": sorted({eid for finding in draft.findings for eid in finding.evidence_ids}),
        },
        model=usage.model or None,
    )
    db.add(report)
    try:
        db.flush()
    except IntegrityError:
        # Another worker wrote this run's report between our check and insert.
        db.rollback()
        existing = find_run_report(db, run)
        if existing is not None:
            return existing
        raise
    for finding in draft.findings:
        db.add(
            IntelligenceFinding(
                company_id=run.company_id,
                report_id=report.id,
                run_id=run.id,
                dimension="research",
                title=finding.title,
                category=finding.kind,
                description=finding.description or None,
                confidence=finding.confidence,
                evidence_ids=finding.evidence_ids,
                suggested_next_step=None,
                status="active",
            )
        )
    db.commit()
    db.refresh(report)
    logger.info("Research report %s generated for run %s", report.id[:8], run.id[:8])
    return report
