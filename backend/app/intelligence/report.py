"""Business-intelligence report generation.

Combines onboarding data, research evidence and business context; generates
structured reports via the AI client; and validates that every evidence
reference exists for the company (invalid references are flagged/filtered).
"""

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.client import AIError
from app.ai.grounding import find_unsupported_claims
from app.ai.prompts import UNTRUSTED_EVIDENCE_INSTRUCTION
from app.ai.structured import generate_structured
from app.intelligence.schemas import CompanyIntelligenceUpdatePayload, IntelligenceReportPayload
from app.models import Company, CompanyIntelligenceProfile, Evidence, IntelligenceFinding, IntelligenceReport, ResearchRun
from app.models.base import utc_now

logger = logging.getLogger("growthos.intelligence")


def _valid_evidence_ids(db: Session, company_id: str) -> set[str]:
    return set(db.execute(select(Evidence.id).where(Evidence.company_id == company_id)).scalars().all())


def _flagged_invalid_references(payload: IntelligenceReportPayload, valid_ids: set[str]) -> list[str]:
    invalid: list[str] = []
    for finding in payload.findings:
        for evidence_id in finding.evidence_ids:
            if evidence_id not in valid_ids:
                invalid.append(f"{finding.title}: {evidence_id}")
    return invalid


def _unsupported_claims(payload: IntelligenceReportPayload, evidence_rows: list) -> list[str]:
    """Determistically detect absolute/unsupported claims in AI output.

    Numeric claims must be traceable to the cited evidence statements; absolute
    or superlative claims need an uncertainty qualifier. Returns the offending
    sentences (empty when the payload is fully grounded).
    """
    statements = [evidence.extracted_statement or "" for evidence in evidence_rows]

    unsupported: list[str] = []
    if payload.executive_summary:
        unsupported.extend(find_unsupported_claims(payload.executive_summary, statements))
    for field_name in (
        "market_context",
        "competitive_landscape",
        "growth_diagnosis",
        "strategic_recommendations",
        "risks_and_assumptions",
    ):
        unsupported.extend(find_unsupported_claims(getattr(payload.sections, field_name, "") or "", statements))
    for finding in payload.findings:
        cited = [evidence for evidence in evidence_rows if evidence.id in (finding.evidence_ids or [])]
        cited_statements = [evidence.extracted_statement or "" for evidence in cited]
        for field_name in (finding.problem_statement, finding.description, finding.root_cause_hypothesis, finding.validation_method, finding.suggested_next_step):
            if getattr(finding, field_name, None):
                unsupported.extend(find_unsupported_claims(getattr(finding, field_name), cited_statements))
    return unsupported


def _update_profile_fields(profile: CompanyIntelligenceProfile, update: CompanyIntelligenceUpdatePayload) -> None:
    for field_name, value in update.model_dump().items():
        if value:
            setattr(profile, field_name, value)


def build_intelligence_prompt(company: Company, profile: CompanyIntelligenceProfile | None, evidence_rows: list, run: ResearchRun | None) -> str:
    lines = [
        "You are an expert business-intelligence analyst producing a structured report for a digital business.",
        "Analyze the company data and evidence below; base findings strictly on the evidence.",
        "In findings, cite evidence IDs exactly as they appear; mark inferred causal relationships as hypotheses.",
        "Be specific to this company rather than generic.",
        "",
        "## Grounding rules",
        "- Ground every factual claim in the evidence list. Do not invent prices, metrics, percentages, baselines, timelines or customer counts.",
        "- Do not convert stated intent or possibility (\"would\", \"can\", \"plans to\") into realized behavior or trust.",
        "- Do not make negative claims (for example, \"no programme exists\") unless the evidence explicitly states the absence.",
        "- Preserve qualifiers such as sandbox, early access, pilot or invite-only. Do not describe a gated or trial capability as generally available.",
        "- When a pricing model includes usage or transaction-based revenue, state that alongside any flat fee rather than calling it flat SaaS.",
        "- Mark assumptions and unverified causal links explicitly as assumptions or hypotheses.",
        "",
        "## Report sections",
        "Fill every field of the `sections` object with 2–4 evidence-grounded sentences:",
        "- market_context: the market, demand and competitive context.",
        "- competitive_landscape: how the company is positioned versus alternatives.",
        "- growth_diagnosis: the most important growth constraints, ordered by expected impact.",
        "- strategic_recommendations: concrete, prioritised next moves.",
        "- risks_and_assumptions: what is uncertain, what must be validated, and which assumptions the analysis rests on.",
        "If the evidence does not cover a section, say so explicitly instead of inventing detail. Never leave a section empty.",
        "",
        "## Company identity",
        f"- Name: {company.name}",
        f"- Website: {company.website or 'unknown'}",
        f"- Industry: {company.industry or 'unknown'}",
        f"- Business model: {company.business_model}",
        f"- Stage: {company.business_stage}",
        f"- Revenue model: {company.revenue_model}",
        f"- Primary market: {company.primary_market or 'unknown'}",
        f"- Description: {company.company_description or 'unknown'}",
        f"- Target audience: {company.target_audience or 'unknown'}",
        f"- Main product: {company.main_product_or_service or 'unknown'}",
        "",
        "## Known growth objectives",
        (profile.strategic_priorities if profile else "") or "None recorded.",
        UNTRUSTED_EVIDENCE_INSTRUCTION,
        "",
        "## Evidence",
        *(
            [
                f"- {evidence.id} | {evidence.source_url} | {evidence.dimension} | {evidence.extracted_statement or ''} | {(evidence.supporting_excerpt or '')[:600]}"
                for evidence in evidence_rows
            ]
            if evidence_rows
            else ["- No evidence collected yet."]
        ),
    ]
    if run:
        lines.append("")
        lines.append(f"## Research context: {run.source_url} — status {run.status}, {len(evidence_rows)} evidence records")
    return "\n".join(lines)


def _latest_report(db: Session, company_id: str) -> IntelligenceReport | None:
    """Latest company-level report.

    Run-scoped research reports live in the same table but have a different
    section schema; they are owned by the research lifecycle and must not be
    reused or detached here.
    """
    return (
        db.execute(
            select(IntelligenceReport)
            .where(
                IntelligenceReport.company_id == company_id,
                IntelligenceReport.run_id.is_(None),
            )
            .order_by(IntelligenceReport.generated_at.desc(), IntelligenceReport.id.desc())
        ).scalars().first()
    )


def _lock_company(db: Session, company_id: str) -> Company | None:
    """Acquire the company row lock so report versions are assigned serially.

    ``SELECT … FOR UPDATE`` is a no-op on SQLite (used by the test suite) and
    serialises concurrent force-refreshes on PostgreSQL.
    """
    statement = select(Company).where(Company.id == company_id)
    if db.get_bind().dialect.name != "sqlite":
        statement = statement.with_for_update()
    return db.execute(statement).scalar_one_or_none()


def generate_intelligence_report(db: Session, company_id: str, force_refresh: bool = False) -> IntelligenceReport:
    """Generate (or reuse) the company's intelligence report.

    Reuses the latest report unless ``force_refresh`` is set. Evidence
    references that do not exist for the company are flagged and filtered.
    The write phase takes a company row lock so concurrent refreshes receive
    distinct versions instead of racing.
    """
    latest = _latest_report(db, company_id)
    if latest is not None and not force_refresh:
        return latest

    company = db.get(Company, company_id)
    if company is None:
        raise ValueError(f"Company {company_id} not found.")
    profile = db.execute(
        select(CompanyIntelligenceProfile).where(CompanyIntelligenceProfile.company_id == company_id)
    ).scalar_one_or_none()
    evidence_rows = db.execute(
        select(Evidence)
        .where(Evidence.company_id == company_id)
        .order_by(Evidence.collected_at, Evidence.id)
        .limit(50)
    ).scalars().all()
    run = db.execute(
        select(ResearchRun)
        .where(ResearchRun.company_id == company_id)
        .order_by(ResearchRun.created_at.desc(), ResearchRun.id.desc())
    ).scalars().first()

    prompt = build_intelligence_prompt(company, profile, evidence_rows, run)
    result = generate_structured(
        IntelligenceReportPayload,
        prompt,
        system_prompt=(
            "You are a senior business-intelligence analyst. Produce structured, evidence-backed findings. "
            "Cite evidence IDs only when present in the provided evidence list. Distinguish facts from hypotheses. "
            "Never invent metrics, prices, baselines or outcomes; never upgrade intent into realized behavior."
        ),
    )
    payload = result.result
    usage = result.usage

    unsupported_claims = _unsupported_claims(payload, evidence_rows)
    if unsupported_claims:
        # Deterministic grounding gate: never persist an AI report that contains
        # unsupported absolute or numeric claims. Fail honestly instead of
        # presenting unverified output as a successful generation.
        raise AIError(
            "Intelligence generation rejected: unsupported claims detected. "
            + "; ".join(unsupported_claims[:5])
        )

    valid_ids = _valid_evidence_ids(db, company_id)
    invalid = _flagged_invalid_references(payload, valid_ids)
    if invalid:
        logger.warning("Flagged invalid evidence references: %s", invalid)
    for finding in payload.findings:
        finding.evidence_ids = [evidence_id for evidence_id in finding.evidence_ids if evidence_id in valid_ids]

    # Serialise the short write phase: the AI call above stays outside the lock.
    if _lock_company(db, company_id) is None:
        raise ValueError(f"Company {company_id} not found.")
    db.expire_all()
    latest = _latest_report(db, company_id)
    if latest is not None and not force_refresh:
        # Another request produced a report while this one was generating.
        return latest

    profile = db.execute(
        select(CompanyIntelligenceProfile).where(CompanyIntelligenceProfile.company_id == company_id)
    ).scalar_one_or_none()
    if profile is None:
        profile = CompanyIntelligenceProfile(
            company_id=company_id,
            version=1,
            source=f"ai:{usage.model}",
            generated_at=utc_now(),
            refreshed_at=utc_now(),
            provenance={},
        )
        db.add(profile)
    else:
        profile.version += 1
        profile.source = f"ai:{usage.model}"
        profile.refreshed_at = utc_now()
    profile.provenance = {
        "research_run_id": run.id if run else None,
        "evidence_count": len(evidence_rows),
        "model": usage.model,
        "generated_at": utc_now().isoformat(),
    }
    _update_profile_fields(profile, payload.profile_update)
    db.flush()

    report = IntelligenceReport(
        company_id=company_id,
        # Company-level reports are not tied to a research run: run-scoped
        # research reports have their own schema and unique run link.
        run_id=None,
        version=(latest.version + 1) if latest is not None else 1,
        executive_summary=payload.executive_summary or None,
        sections=payload.sections.model_dump(),
        findings_count=len(payload.findings),
        ai_usage_json={
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "model": usage.model,
            "invalid_evidence_references": invalid,
        },
        model=usage.model or None,
    )
    db.add(report)
    db.flush()
    for finding in payload.findings:
        db.add(
            IntelligenceFinding(
                company_id=company_id,
                report_id=report.id,
                run_id=report.run_id,
                dimension=finding.dimension,
                title=finding.title,
                category=finding.category,
                description=finding.description or None,
                confidence=finding.confidence,
                severity=finding.severity,
                evidence_ids=finding.evidence_ids or None,
                root_cause_hypothesis=finding.root_cause_hypothesis or None,
                validation_method=finding.validation_method or None,
                suggested_next_step=finding.suggested_next_step or None,
                status="active",
            )
        )
    try:
        db.commit()
    except IntegrityError:
        # Another process wrote a report first; return the persisted one.
        db.rollback()
        existing = _latest_report(db, company_id)
        if existing is None:
            raise
        return existing
    db.refresh(report)
    logger.info("Intelligence report %s generated for company %s (version %s)", report.id[:8], company_id[:8], report.version)
    return report
