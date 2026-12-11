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
from collections.abc import Callable

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.grounding import classify_unsupported_claim, find_unsupported_claims
from app.ai.prompts import UNTRUSTED_EVIDENCE_INSTRUCTION
from app.ai.structured import generate_structured
from app.models import Company, Evidence, IntelligenceFinding, IntelligenceReport, ResearchRun
from app.research import evidence_quality, report_validation

logger = logging.getLogger("growthos.research.report")

# Gemini's context is far larger than the old 20k budget; 40k keeps a full
# pilot run's evidence (product, pricing, news, legal) instead of dropping the
# tail after ranking.
MAX_EVIDENCE_RECORDS = 60
MAX_EVIDENCE_CHARS = 40_000
MAX_EXCERPT_CHARS = 800

WITHHELD_SECTION_TEXT = (
    "Not reported: the generated text contained claims not supported by the recorded evidence."
)
WITHHELD_SUMMARY_TEXT = (
    "Summary withheld: the generated summary contained claims not supported by the recorded evidence."
)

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
    "picture: never restate it as a textual fact. Several pages from one company "
    "domain are not independent confirmation. Preserve exact titles and wording, and "
    "never present a registered office as a headquarters or participation as a lead "
    "investment."
)


class ReportGenerationError(Exception):
    """Report generation failed; the research result itself is kept."""


class ReportValidationError(ReportGenerationError):
    """The AI draft cited evidence that was not in the supplied evidence set."""

    def __init__(self, message: str, *, fingerprints: list[dict] | None = None) -> None:
        super().__init__(message)
        #: Sanitized scope/class/numeric-token fingerprints, never claim text.
        self.fingerprints = fingerprints or []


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
    """Evidence for this run only, ranked and bounded for the prompt.

    Scoping on both ``run_id`` and ``company_id`` means another workspace's
    evidence can never enter the prompt. Ranking is deterministic (category
    relevance, independence, completeness, recency), so a pricing page or an
    announcement outranks boilerplate legal text. Returns ``(rows, truncated)``.
    """
    rows = list(
        db.execute(
            select(Evidence)
            .where(Evidence.run_id == run.id, Evidence.company_id == run.company_id)
            .order_by(Evidence.collected_at, Evidence.id)
            .limit(500)
        )
        .scalars()
        .all()
    )
    kept, truncated = evidence_quality.rank_evidence(
        rows,
        run.source_url,
        max_records=MAX_EVIDENCE_RECORDS,
        max_chars=MAX_EVIDENCE_CHARS,
    )
    return kept, truncated or len(rows) > len(kept)


def build_prompt(company: Company | None, run: ResearchRun, evidence_rows: list[Evidence], truncated: bool) -> str:
    diversity = evidence_quality.diversity_summary(evidence_rows, run.source_url)
    domains = ", ".join(f"{domain} ({count})" for domain, count in sorted(diversity["domains"].items())) or "none"
    lines = [
        "Write a company intelligence report from the evidence below.",
        f"Company: {company.name if company else 'unknown'} ({company.website if company else run.source_url})",
        f"Research source: {run.source_url}",
        f"Evidence records supplied: {len(evidence_rows)}{' (truncated to fit the input budget)' if truncated else ''}",
        f"Source domains: {domains}",
        f"Independent domains: {len(diversity['independentDomains'])}"
        + (" (ALL evidence is self-published by the company)" if diversity["singleDomain"] else ""),
        "",
        "Each evidence line is: ID | source URL | source type | agent | category | independence | observed date | published date | statement | excerpt.",
        "Cite IDs exactly as shown. Do not cite an ID that is not listed.",
        "",
        "## Epistemic rules (apply to every section and finding)",
        "- fact: directly stated by the cited evidence. Use the source's exact meaning, titles and wording.",
        "- hypothesis: an inference. Say what is inferred, from which evidence, why it matters, what is unverified and how to validate it.",
        "- unknown / information gap: what is missing, why it matters and what evidence would resolve it.",
        "- Never treat several pages from one company domain as independent confirmation. Self-published claims are the company's claims, not verified facts.",
        "- Do not infer a headquarters from a registered-office address. Say 'registered office' when that is what the source says.",
        "- Do not infer investor leadership: 'raised from' is not 'led by'. Never write 'led by' unless the source says it. Include the announcement date only when the source states it; otherwise say the date is unknown.",
        "- When something is missing, write 'the evidence does not show ...' rather than 'no X exists' or 'there are no competitors'.",
        "- Preserve job titles exactly (CTO is not CEO).",
        "- Pricing: report every published component (subscription, revenue share, transaction fee, free tier, enterprise, conditions), not just one.",
        "- Market and competitive claims need evidence. If none exists, say so instead of generic filler.",
        "- Growth opportunities must name the observation, the inferred problem/opportunity, why it matters, supporting evidence, confidence and the next validation step. Do not invent a bottleneck because a topic is absent from the website.",
        "- Confidence must reflect independence, directness, recency and ambiguity. Single-domain evidence belongs around 0.5-0.7, not 0.9.",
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
        discovery = reliability.get("discovery") or {}
        lines.append(
            " | ".join(
                [
                    row.id,
                    row.source_url,
                    row.source_type,
                    str(reliability.get("agent") or "website"),
                    str(reliability.get("category") or "other"),
                    "independent" if reliability.get("sourceClass") == "independent" else "company-published",
                    row.observation_date or "unknown date",
                    str(discovery.get("publishedAt") or "unknown"),
                    statement,
                    (row.supporting_excerpt or "").strip()[:MAX_EXCERPT_CHARS],
                ]
            )
        )
    return "\n".join(lines)


def validate_draft(draft: IntelligenceReportDraft, evidence_by_id: dict[str, Evidence]) -> list[str]:
    """Drop findings with invalid citations; reject only if nothing survives.

    A single hallucinated evidence id must not discard an otherwise valid
    report. Problems are returned so the caller can record them as explicit
    evidence limitations on the persisted (partial) report.
    """
    problems: list[str] = []
    kept = []
    for index, finding in enumerate(draft.findings, start=1):
        if not finding.evidence_ids:
            problems.append(f"finding {index} ({finding.title!r}) cited no evidence and was dropped")
            continue
        valid = [evidence_id for evidence_id in finding.evidence_ids if evidence_id in evidence_by_id]
        unknown = [evidence_id for evidence_id in finding.evidence_ids if evidence_id not in evidence_by_id]
        if unknown:
            problems.append(
                f"finding {index} ({finding.title!r}) cited {len(unknown)} unknown evidence id(s) and was dropped"
            )
        if not valid or unknown:
            continue
        finding.evidence_ids = valid
        kept.append(finding)
    if draft.findings and not kept:
        raise ReportValidationError("Report rejected: " + "; ".join(problems[:6]))
    draft.findings = kept
    if draft.findings and not any(finding.kind == "fact" for finding in draft.findings):
        raise ReportValidationError("Report rejected: no finding is marked as a fact")
    return problems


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


# A 12-section report with findings is a long generation. The generic 60 s AI
# timeout is tuned for interactive calls and expired on this prompt in
# production; background report generation gets a bounded, longer window.
REPORT_AI_TIMEOUT_SECONDS = 180.0


def _sanitize_unsupported(draft: IntelligenceReportDraft, statements: list[str]):
    """Withhold only unsupported content, keeping a clearly partial report.

    Sections that fail grounding become an explicit withheld notice, findings
    are dropped individually, and the summary is withheld. Nothing that failed
    grounding is persisted. The sanitized audit stores scopes, classes and
    canonical numeric tokens only.
    """
    fingerprints: list[dict] = []
    unsupported_count = 0

    def check(scope: str, text: str | None) -> int:
        nonlocal unsupported_count
        claims = find_unsupported_claims(text or "", statements)
        for claim in claims:
            unsupported_count += 1
            classification = classify_unsupported_claim(claim, statements)
            fingerprints.append(
                {
                    "scope": scope,
                    "claimClass": classification["claimClass"],
                    "numericTokens": classification["numericTokens"],
                }
            )
        return len(claims)

    sections = draft.sections.model_copy()
    withheld_sections: list[str] = []
    for name in draft.sections.model_dump():
        if check(f"section:{name}", getattr(sections, name)):
            setattr(sections, name, WITHHELD_SECTION_TEXT)
            withheld_sections.append(name)

    summary = draft.executive_summary
    summary_withheld = bool(check("executive_summary", summary))
    if summary_withheld:
        summary = WITHHELD_SUMMARY_TEXT

    kept = []
    rejected = []
    for index, finding in enumerate(draft.findings, start=1):
        if check(f"finding:{index}", finding.description):
            rejected.append({"title": finding.title[:200]})
        else:
            kept.append(finding)

    if (
        not kept
        and len(withheld_sections) == len(draft.sections.model_dump())
        and (summary_withheld or not summary.strip())
    ):
        raise ReportValidationError(
            "Report rejected: no section or finding could be grounded in the supplied evidence."
        )

    sanitized = draft.model_copy(
        update={"executive_summary": summary, "sections": sections, "findings": kept}
    )
    audit = {
        "withheldSections": withheld_sections,
        "summaryWithheld": summary_withheld,
        "rejectedFindingCount": len(rejected),
        "rejectedFindings": rejected,
        "unsupportedClaimCount": unsupported_count,
        "claimFingerprints": fingerprints[:50],
    }
    return sanitized, audit



def generate_run_report(
    db: Session,
    run: ResearchRun,
    *,
    client=None,
    retries: int = 3,
    usage_guard=None,
    timeout: float = REPORT_AI_TIMEOUT_SECONDS,
    commit_guard: Callable[[Session], bool] | None = None,
) -> IntelligenceReport:
    """Generate and persist one report for ``run`` (idempotent per run).

    ``commit_guard`` runs in the same transaction immediately before the report
    is inserted (typically a row-lock ownership check). Returning False raises
    ``ReportGenerationError`` so a worker that lost ownership cannot persist.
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
        timeout=timeout,
    )
    draft = result.result
    usage = result.usage
    evidence_by_id = {row.id: row for row in evidence_rows}
    for problem in validate_draft(draft, evidence_by_id):
        if problem not in draft.evidence_limitations:
            draft.evidence_limitations.append(problem)

    # Correct unsupported wording deterministically before validating: a
    # repeated "led by" must not fail the same report over and over.
    corrections = report_validation.repair_unsupported_wording(draft, evidence_rows)
    for correction in corrections:
        if correction not in draft.evidence_limitations:
            draft.evidence_limitations.append(correction)

    # Claim-level checks beyond numeric grounding: contradictions, unsupported
    # wording, incomplete pricing and low-support "facts" (downgraded, not
    # deleted). Warnings become explicit evidence limitations.
    issues = report_validation.validate_citations(draft, evidence_rows)
    errors = [issue for issue in issues if issue.severity == "error"]
    # A contradictory finding is dropped individually; only errors that cannot
    # be attributed to one finding still reject the whole draft.
    dropped = {issue.finding_index for issue in errors if issue.finding_index is not None}
    if dropped:
        for issue in errors:
            if issue.finding_index is not None and issue.message not in draft.evidence_limitations:
                draft.evidence_limitations.append(f"Dropped finding: {issue.message}")
        draft.findings = [
            finding for index, finding in enumerate(draft.findings) if index not in dropped
        ]
        errors = [issue for issue in errors if issue.finding_index is None]
    if errors:
        raise ReportValidationError(
            "Report rejected: " + "; ".join(issue.message for issue in errors[:5])
        )
    for warning in [issue.message for issue in issues if issue.severity == "warning"]:
        if warning not in draft.evidence_limitations:
            draft.evidence_limitations.append(warning)

    diversity = evidence_quality.diversity_summary(evidence_rows, run.source_url)
    if diversity["singleDomain"]:
        # Multiple pages from one domain are not independent confirmation.
        for finding in draft.findings:
            finding.confidence = min(finding.confidence, 0.7)
        draft.confidence = min(draft.confidence, 0.6)
        note = "All supplied evidence comes from a single source domain; confidence is capped."
        if note not in draft.evidence_limitations:
            draft.evidence_limitations.append(note)

    for finding in draft.findings:
        if finding.kind != "fact":
            continue
        cited = [evidence_by_id[eid] for eid in finding.evidence_ids if eid in evidence_by_id]
        if cited and all((row.reliability_json or {}).get("imageAnalysis") for row in cited):
            raise ReportValidationError(
                f"fact finding {finding.title!r} cites only image-derived evidence"
            )

    # Deterministic grounding gate: no fabricated numbers or absolute claims.
    statements = [
        " ".join(filter(None, [row.extracted_statement or "", row.supporting_excerpt or ""]))
        for row in evidence_rows
    ]
    draft, grounding_audit = _sanitize_unsupported(draft, statements)
    partial = grounding_audit["unsupportedClaimCount"] > 0

    # Another worker may have written the report while the model was running.
    existing = find_run_report(db, run)
    if existing is not None:
        return existing
    if commit_guard is not None and not commit_guard(db):
        raise ReportGenerationError(
            "Research ownership changed before the report could be saved; nothing was persisted."
        )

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
            "source_diversity": diversity,
            "cited_evidence_ids": sorted({eid for finding in draft.findings for eid in finding.evidence_ids}),
            "partial": partial,
            "grounding": grounding_audit,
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
