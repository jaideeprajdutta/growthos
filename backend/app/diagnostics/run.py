"""Diagnostic run generation — turns intelligence findings and evidence into diagnostics."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.client import AIError
from app.ai.grounding import find_unsupported_claims
from app.ai.prompts import UNTRUSTED_EVIDENCE_INSTRUCTION
from app.ai.structured import generate_structured
from app.diagnostics.schemas import DiagnosticsPayload
from app.models import (
    Company,
    CompanyIntelligenceProfile,
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    IntelligenceFinding,
    IntelligenceReport,
)

logger = logging.getLogger("growthos.diagnostics")

# Deterministic, business-model-specific lenses. These shape the prompt; they
# do not assert any metric or finding on their own.
BUSINESS_MODEL_FRAMEWORKS = {
    "saas": (
        "SaaS lens: trial/signup activation, time-to-first-value, trial-to-paid conversion, "
        "MRR/ARR growth, seat and usage expansion, logo and revenue churn, expansion revenue, "
        "onboarding friction, pricing/packaging clarity."
    ),
    "ecommerce": (
        "E-commerce lens: product-page and collection conversion, cart and checkout abandonment, "
        "average order value, repeat-purchase rate, merchandising, shipping/returns friction, "
        "paid and organic acquisition efficiency, email/SMS retention."
    ),
    "agency": (
        "Digital-agency lens: qualified lead generation, proposal and pitch conversion, "
        "sales-cycle length, client utilization and delivery capacity, retainer renewals, "
        "case-study and referral engine, scope creep and margin."
    ),
    "services": (
        "Online-services lens: inquiry-to-booking conversion, package and pricing clarity, "
        "booking/show-up rates, delivery capacity and waitlists, client retention and repeat bookings, "
        "referral and review generation, local/SEO discoverability."
    ),
    "other": (
        "General digital-business lens: discoverability, lead capture, conversion path clarity, "
        "retention and repeat usage, referral loops, and measurement coverage."
    ),
}


def framework_for_business_model(business_model: str | None) -> str:
    """Return the deterministic diagnostic lens for a business model."""
    return BUSINESS_MODEL_FRAMEWORKS.get((business_model or "other").lower(), BUSINESS_MODEL_FRAMEWORKS["other"])


def build_diagnostics_prompt(company: Company, profile, findings: list, evidence_rows: list) -> str:
    lines = [
        "You are a growth diagnostician analyzing a digital business.",
        "Analyze the company across its growth lifecycle — discovery, acquisition, activation, conversion, retention, expansion and referral.",
        "For each phase identify: confirmed issues, potential bottlenecks, recommendations that require more evidence, and unknown areas that require research.",
        "Assign severity (1-5), confidence (0-1), root-cause hypotheses and validation methods. Be specific and evidence-based; cite evidence IDs from the evidence list.",
        "",
        "## Grounding rules",
        "- Base each finding strictly on the cited evidence; do not generalise beyond what it states.",
        "- Do not convert stated intent or possibility (\"would\", \"can\", \"plans to\") into realized behavior or trust.",
        "- Do not make negative claims (for example, \"no programme exists\") unless the evidence explicitly states the absence.",
        "- Preserve qualifiers such as sandbox, early access, pilot or invite-only. Distinguish sandbox testing from production onboarding.",
        "- Do not invent prices, metrics, baselines or timelines; mark assumptions explicitly.",
        "",
        "## Diagnostic framework",
        framework_for_business_model(company.business_model),
        "",
        "## Company",
        f"- Name: {company.name}",
        f"- Industry: {company.industry or 'unknown'}",
        f"- Business model: {company.business_model}",
        f"- Stage: {company.business_stage}",
        f"- Target audience: {company.target_audience or 'unknown'}",
        f"- Strategic priorities: {profile.strategic_priorities if profile else 'none recorded'}",
        "",
        "## Intelligence findings",
        *(f"- [{finding.severity or 'medium'}] {finding.title} — {finding.description or ''}" for finding in findings),
        UNTRUSTED_EVIDENCE_INSTRUCTION,
        "",
        "## Evidence",
        *(
            f"- {evidence.id} | {evidence.source_url} | {evidence.dimension} | {evidence.extracted_statement or ''}"
            for evidence in evidence_rows[:50]
        ),
    ]
    return "\n".join(lines)


def generate_diagnostics(db: Session, company_id: str) -> DiagnosticRun:
    """Run the diagnostic engine and persist a ``DiagnosticRun`` with its findings.

    Raises ``AIError`` when no AI provider is configured.
    """
    company = db.get(Company, company_id)
    profile = db.execute(
        select(CompanyIntelligenceProfile).where(CompanyIntelligenceProfile.company_id == company_id)
    ).scalar_one_or_none()
    latest_report = db.execute(
        select(IntelligenceReport)
        .where(IntelligenceReport.company_id == company_id)
        .order_by(IntelligenceReport.generated_at.desc(), IntelligenceReport.id.desc())
    ).scalars().first()
    findings_query = select(IntelligenceFinding).where(IntelligenceFinding.company_id == company_id)
    if latest_report is not None:
        # Diagnose the current report, not a pile of findings from older runs.
        findings_query = findings_query.where(IntelligenceFinding.report_id == latest_report.id)
    findings = db.execute(findings_query.order_by(IntelligenceFinding.created_at)).scalars().all()
    evidence_rows = db.execute(
        select(Evidence)
        .where(Evidence.company_id == company_id)
        .order_by(Evidence.collected_at, Evidence.id)
        .limit(50)
    ).scalars().all()

    prompt = build_diagnostics_prompt(company, profile, findings, evidence_rows)
    result = generate_structured(
        DiagnosticsPayload,
        prompt,
        system_prompt=(
            "You are a senior growth diagnostician. Produce structured, evidence-backed findings. "
            "Cite evidence IDs only when present in the provided evidence list. Distinguish confirmed issues from hypotheses. "
            "Never upgrade intent into realized behavior, never assert an absence the evidence does not state, "
            "and preserve sandbox/early-access qualifiers."
        ),
    )
    payload = result.result
    usage = result.usage

    unsupported_claims: list[str] = []
    for finding in payload.findings:
        cited_statements = [evidence.extracted_statement or "" for evidence in evidence_rows if evidence.id in (finding.evidence_ids or [])]
        for text in (
            finding.problem_statement,
            finding.description,
            finding.root_cause_hypothesis,
            finding.validation_method,
            finding.suggested_next_step,
        ):
            if not text:
                continue
            if find_unsupported_claims(text, cited_statements):
                unsupported_claims.append(text)
    if unsupported_claims:
        # Deterministic grounding gate: never persist diagnostics containing
        # unsupported absolute or numeric claims.
        raise AIError(
            "Diagnostics generation rejected: unsupported claims detected. "
            + "; ".join(unsupported_claims[:5])
        )

    run = DiagnosticRun(
        company_id=company_id,
        model=usage.model or None,
        ai_usage_json={"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens, "model": usage.model},
        input_summary=prompt[:4000] or None,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    valid_ids = {evidence.id for evidence in evidence_rows}
    invalid_references = [
        evidence_id
        for finding in payload.findings
        for evidence_id in finding.evidence_ids
        if evidence_id not in valid_ids
    ]
    if invalid_references:
        logger.warning("Flagged invalid diagnostic evidence references: %s", invalid_references)
        run.ai_usage_json = {**(run.ai_usage_json or {}), "invalid_evidence_references": invalid_references}
        db.commit()

    for finding in payload.findings:
        db.add(
            DiagnosticFinding(
                run_id=run.id,
                company_id=company_id,
                dimension=finding.dimension,
                problem_statement=finding.problem_statement or None,
                description=finding.description or None,
                category=finding.category,
                severity=finding.severity,
                confidence=finding.confidence,
                evidence_ids=[evidence_id for evidence_id in finding.evidence_ids if evidence_id in valid_ids] or None,
                root_cause_hypothesis=finding.root_cause_hypothesis or None,
                validation_method=finding.validation_method or None,
                suggested_next_step=finding.suggested_next_step or None,
            )
        )
    db.commit()
    return run
