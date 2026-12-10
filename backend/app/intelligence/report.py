"""Business-intelligence report generation.

Combines onboarding data, research evidence and business context; generates
structured reports via the AI client; and validates that every evidence
reference exists for the company (invalid references are flagged/filtered).
"""

import logging
import re

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.grounding import classify_unsupported_claim, find_unsupported_claims
from app.ai.prompts import UNTRUSTED_EVIDENCE_INSTRUCTION
from app.ai.structured import generate_structured
from app.intelligence.schemas import CompanyIntelligenceUpdatePayload, IntelligenceReportPayload
from app.models import Company, CompanyIntelligenceProfile, Evidence, IntelligenceFinding, IntelligenceReport, ResearchRun
from app.models.base import utc_now
from app.research import evidence_quality

logger = logging.getLogger("growthos.intelligence")

SECTION_FIELDS = (
    "market_context",
    "competitive_landscape",
    "growth_diagnosis",
    "strategic_recommendations",
    "risks_and_assumptions",
)
WITHHELD_SECTION = (
    "This section was withheld: the generated text contained claims not supported by the recorded "
    "evidence. More evidence is needed before it can be stated."
)
WITHHELD_SUMMARY = (
    "The generated summary contained claims not supported by the recorded evidence and was withheld."
)
SECTION_LABELS = {
    "market_context": "Market context",
    "competitive_landscape": "Competitive landscape",
    "growth_diagnosis": "Growth diagnosis",
    "strategic_recommendations": "Strategic recommendations",
    "risks_and_assumptions": "Risks and assumptions",
}
FALLBACK_SUMMARY_SECTIONS = (
    "market_context",
    "competitive_landscape",
    "growth_diagnosis",
    "strategic_recommendations",
)
CLAIM_TYPES = ("verified_fact", "evidence_backed_interpretation", "hypothesis", "recommendation")
#: Deterministic ceilings by epistemic type - a model cannot claim certainty.
CONFIDENCE_CAPS = {
    "verified_fact": 0.90,
    "evidence_backed_interpretation": 0.75,
    "hypothesis": 0.50,
    "recommendation": 0.60,
}


def _valid_evidence_ids(db: Session, company_id: str) -> set[str]:
    return set(db.execute(select(Evidence.id).where(Evidence.company_id == company_id)).scalars().all())


def _flagged_invalid_references(payload: IntelligenceReportPayload, valid_ids: set[str]) -> list[str]:
    invalid: list[str] = []
    for finding in payload.findings:
        for evidence_id in finding.evidence_ids:
            if evidence_id not in valid_ids:
                invalid.append(f"{finding.title}: {evidence_id}")
    return invalid


def _evidence_statement(evidence: Evidence) -> str:
    """Text a claim may be grounded in: the extracted statement plus its excerpt."""
    return " ".join(
        part
        for part in (evidence.extracted_statement or "", evidence.supporting_excerpt or "")
        if part.strip()
    )


def _statements(rows: list[Evidence]) -> list[str]:
    return [text for text in (_evidence_statement(row) for row in rows) if text]


def _first_sentence(text: str, limit: int = 400) -> str:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return ""
    match = re.search(r"(?<=[.!?])\s+", cleaned)
    sentence = cleaned[: match.start() + 1] if match else cleaned
    return sentence[:limit].strip()


def _summary_from_sections(sections, section_statements: list[str]) -> str:
    """Deterministic summary that only restates already-grounded sections.

    Each part is a verbatim first sentence of a section that survived
    grounding. The composed text is validated again before use; if it fails,
    no summary is produced.
    """
    parts: list[str] = []
    seen: set[str] = set()
    for field_name in FALLBACK_SUMMARY_SECTIONS:
        text = getattr(sections, field_name, "") or ""
        if not text or text == WITHHELD_SECTION:
            continue
        sentence = _first_sentence(text)
        key = sentence.lower()
        if not sentence or key in seen:
            continue
        seen.add(key)
        parts.append(f"{SECTION_LABELS[field_name]}: {sentence}")
    if not parts:
        return ""
    candidate = " ".join(parts)[:4000]
    if find_unsupported_claims(candidate, section_statements):
        return ""
    return candidate


def _research_gaps(payload: IntelligenceReportPayload, statements: list[str]) -> tuple[list[str], int]:
    """Keep only gaps whose text introduces no unsupported number/absolute."""
    kept: list[str] = []
    rejected = 0
    for raw in payload.research_gaps[:10]:
        text = " ".join((raw or "").split())[:500]
        if not text:
            continue
        if find_unsupported_claims(text, statements):
            rejected += 1
            continue
        kept.append(text)
    return kept, rejected


def _epistemic_metadata(finding, valid_evidence_count: int) -> tuple[float, dict, dict | None]:
    """Bound a finding's confidence by its epistemic type and evidence.

    This is a deterministic ceiling, not a new probability estimate. The
    model's own value is retained in metadata for audit.
    """
    model_type = finding.claim_type if finding.claim_type in CLAIM_TYPES else "evidence_backed_interpretation"
    claim_type = model_type
    downgrade = None
    if claim_type in ("verified_fact", "evidence_backed_interpretation") and valid_evidence_count == 0:
        claim_type = "hypothesis"
        downgrade = {
            "from": model_type,
            "to": claim_type,
            "reason": "No valid evidence was cited, so the claim was treated as a hypothesis.",
        }
    cap = CONFIDENCE_CAPS[claim_type]
    if valid_evidence_count == 0:
        cap = min(cap, 0.30)
    model_confidence = max(0.0, min(1.0, float(finding.confidence)))
    confidence = round(min(model_confidence, cap), 2)
    missing = finding.missing_information
    if claim_type == "hypothesis" and not missing:
        missing = "Not specified by the model."
    metadata = {
        "claimType": claim_type,
        "modelClaimType": model_type,
        "evidenceBasis": finding.evidence_basis,
        "whyItMatters": finding.why_it_matters,
        "missingInformation": missing,
        "recommendedExperiment": finding.recommended_experiment,
        "successCriteria": finding.success_criteria,
        "modelConfidence": model_confidence,
        "confidenceCap": cap,
        "downgradeReason": downgrade["reason"] if downgrade else "",
    }
    return confidence, metadata, downgrade


def _grounding_issues(
    payload: IntelligenceReportPayload,
    section_evidence: list[Evidence],
    evidence_by_id: dict[str, Evidence],
) -> list[dict]:
    """Every unsupported claim, tagged with the field that produced it."""
    section_statements = _statements(section_evidence)
    issues: list[dict] = []

    def check(kind: str, key: str, text: str | None, statements: list[str], title: str | None = None) -> None:
        for claim in find_unsupported_claims(text or "", statements):
            classification = classify_unsupported_claim(claim, statements)
            issues.append(
                {
                    "kind": kind,
                    "key": key,
                    "title": (title or key)[:200],
                    "claim": claim,
                    "fingerprint": {
                        "scope": f"{kind}:{key}",
                        "claimClass": classification["claimClass"],
                        "numericTokens": classification["numericTokens"],
                    },
                }
            )

    check("summary", "executive_summary", payload.executive_summary, section_statements)
    for field_name in SECTION_FIELDS:
        check("section", field_name, getattr(payload.sections, field_name, ""), section_statements)
    for field_name, value in payload.profile_update.model_dump().items():
        if value:
            check("profile", field_name, value, section_statements)
    for index, finding in enumerate(payload.findings):
        cited = [
            evidence_by_id[evidence_id]
            for evidence_id in finding.evidence_ids
            if evidence_id in evidence_by_id
        ]
        statements = _statements(cited)
        for field_name in (
            "problem_statement",
            "description",
            "root_cause_hypothesis",
            "validation_method",
            "suggested_next_step",
            "evidence_basis",
            "why_it_matters",
            "missing_information",
            "recommended_experiment",
            "success_criteria",
        ):
            check("finding", str(index), getattr(finding, field_name, None), statements, finding.title)
    return issues


def _sanitize_payload(
    payload: IntelligenceReportPayload, issues: list[dict]
) -> tuple[IntelligenceReportPayload, dict]:
    """Remove every unsupported claim and record what was withheld.

    Nothing flagged is persisted: sections are replaced with an explicit
    withheld notice, profile fields are cleared, and findings are dropped.
    """
    by_kind: dict[str, list[dict]] = {}
    for issue in issues:
        by_kind.setdefault(issue["kind"], []).append(issue)

    sections = payload.sections.model_copy()
    withheld_sections: list[str] = []
    for issue in by_kind.get("section", []):
        if issue["key"] not in withheld_sections:
            setattr(sections, issue["key"], WITHHELD_SECTION)
            withheld_sections.append(issue["key"])

    summary = payload.executive_summary
    summary_withheld = bool(by_kind.get("summary"))
    if summary_withheld:
        summary = WITHHELD_SUMMARY

    profile_update = payload.profile_update.model_copy()
    cleared_profile_fields: list[str] = []
    for issue in by_kind.get("profile", []):
        if issue["key"] not in cleared_profile_fields:
            setattr(profile_update, issue["key"], "")
            cleared_profile_fields.append(issue["key"])

    finding_issues: dict[int, list[dict]] = {}
    for issue in by_kind.get("finding", []):
        finding_issues.setdefault(int(issue["key"]), []).append(issue)
    kept_findings = []
    rejected_findings = []
    for index, finding in enumerate(payload.findings):
        if index in finding_issues:
            rejected_findings.append(
                {"title": finding.title[:200], "claimCount": len(finding_issues[index])}
            )
        else:
            kept_findings.append(finding)

    sanitized = payload.model_copy(
        update={
            "executive_summary": summary,
            "sections": sections,
            "profile_update": profile_update,
            "findings": kept_findings,
        }
    )
    audit = {
        "withheldSections": withheld_sections,
        "summaryWithheld": summary_withheld,
        "summaryFallbackFromSections": False,
        "clearedProfileFields": cleared_profile_fields,
        "rejectedFindings": rejected_findings,
        "rejectedFindingCount": len(rejected_findings),
        "unsupportedClaimCount": len(issues),
        "claimFingerprints": _claim_fingerprints(issues),
    }
    return sanitized, audit


def _claim_fingerprints(issues: list[dict], limit: int = 50) -> list[dict]:
    """Unique sanitized fingerprints: scope, claim class, numeric tokens only."""
    fingerprints: list[dict] = []
    seen: set[tuple] = set()
    for issue in issues:
        fingerprint = issue.get("fingerprint")
        if not fingerprint:
            continue
        key = (
            fingerprint["scope"],
            fingerprint["claimClass"],
            tuple(fingerprint["numericTokens"]),
        )
        if key in seen:
            continue
        seen.add(key)
        fingerprints.append(fingerprint)
        if len(fingerprints) >= limit:
            break
    return fingerprints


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
        "- The executive summary may ONLY restate claims already present in the report sections. It must not introduce a new number, price, customer name, metric or absolute claim.",
        "- Pricing claims must match a recorded price in the evidence exactly. If a plan's price is not in the evidence, say it is not recorded.",
        "- Any sentence with a number or absolute claim that the evidence does not support will be withheld from the saved report.",
        "- Do not convert stated intent or possibility (\"would\", \"can\", \"plans to\") into realized behavior or trust.",
        "- Do not make negative claims (for example, \"no programme exists\") unless the evidence explicitly states the absence.",
        "- Preserve qualifiers such as sandbox, early access, pilot or invite-only. Do not describe a gated or trial capability as generally available.",
        "- When a pricing model includes usage or transaction-based revenue, state that alongside any flat fee rather than calling it flat SaaS.",
        "- Mark assumptions and unverified causal links explicitly as assumptions or hypotheses.",
        "",
        "## Epistemic standard (required)",
        "Every finding must set claim_type to exactly one of:",
        "- verified_fact: directly stated by the cited evidence; cite the evidence ids.",
        "- evidence_backed_interpretation: an inference from cited evidence; explain the inference in evidence_basis.",
        "- hypothesis: unproven; use missing_information and do not present it as established.",
        "- recommendation: a proposed action derived from findings, not a fact about the company.",
        "Findings that claim verified_fact or evidence_backed_interpretation without valid evidence ids will be downgraded.",
        "Also fill evidence_basis, why_it_matters, missing_information, and - where justified - recommended_experiment and success_criteria.",
        "Recommendations must name a measurable experiment and success criterion when the evidence supports one; otherwise say what must be measured first.",
        "In recommended_experiment and success_criteria, name the metric and desired direction; do not invent numeric thresholds unless the evidence states them.",
        "",
        "## Report sections",
        "Fill every field of the `sections` object with 2–4 evidence-grounded sentences:",
        "- market_context: the market, customer segments and evidenced demand drivers. Do not assert market size without evidence.",
        "- competitive_landscape: named alternatives only when the evidence names them; explain evidenced differentiation rather than generic claims.",
        "- growth_diagnosis: the most important growth constraints, ordered by expected impact, each tied to a finding.",
        "- strategic_recommendations: concrete, prioritised next moves. For each, say why it follows from a finding and - where evidence supports it - name a measurable experiment and success criterion.",
        "- risks_and_assumptions: separate evidenced risks, untested assumptions and research gaps. State what would resolve each.",
        "Also return research_gaps: a short list of the specific unknowns the evidence could not resolve.",
        "If the evidence does not cover a section, say so explicitly instead of inventing detail. Never leave a section empty.",
        "Avoid generic filler ('focus on customers', 'improve marketing') and never state a causal relationship as proven without evidence.",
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
    all_evidence = list(
        db.execute(
            select(Evidence)
            .where(Evidence.company_id == company_id)
            .order_by(Evidence.collected_at, Evidence.id)
            .limit(500)
        ).scalars().all()
    )
    # Rank rather than take the 50 oldest rows: pricing, product and customer
    # evidence must reach the model even when a company has many records.
    evidence_rows, _truncated = evidence_quality.rank_evidence(
        all_evidence, company.website, max_records=40, max_chars=30_000
    )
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

    valid_ids = _valid_evidence_ids(db, company_id)
    invalid = _flagged_invalid_references(payload, valid_ids)
    if invalid:
        logger.warning("Flagged invalid evidence references: %s", invalid)

    cited_ids = {
        evidence_id
        for finding in payload.findings
        for evidence_id in (finding.evidence_ids or [])
        if evidence_id in valid_ids
    }
    cited_rows = (
        list(
            db.execute(
                select(Evidence).where(
                    Evidence.company_id == company_id, Evidence.id.in_(cited_ids)
                )
            ).scalars().all()
        )
        if cited_ids
        else []
    )
    evidence_for_grounding = {
        evidence.id: evidence for evidence in [*evidence_rows, *cited_rows]
    }
    grounding_issues = _grounding_issues(payload, list(evidence_rows), evidence_for_grounding)
    payload, grounding_audit = _sanitize_payload(payload, grounding_issues)
    if grounding_audit["summaryWithheld"]:
        # Deterministic fallback: restate only sections that already survived
        # grounding. It is re-validated inside _summary_from_sections.
        fallback_summary = _summary_from_sections(payload.sections, _statements(list(evidence_rows)))
        if fallback_summary:
            payload = payload.model_copy(update={"executive_summary": fallback_summary})
            grounding_audit["summaryFallbackFromSections"] = True
    section_statements = _statements(list(evidence_rows))
    research_gaps, rejected_gaps = _research_gaps(payload, section_statements)
    grounding_audit["rejectedResearchGaps"] = rejected_gaps
    epistemic_downgrades: list[dict] = []
    finding_metadata: list[dict] = []
    for index, finding in enumerate(payload.findings):
        valid_cited = [evidence_id for evidence_id in finding.evidence_ids if evidence_id in valid_ids]
        confidence, metadata, downgrade = _epistemic_metadata(finding, len(valid_cited))
        finding.confidence = confidence
        finding_metadata.append(metadata)
        if downgrade is not None:
            epistemic_downgrades.append({"scope": f"finding:{index}", **downgrade})
    grounding_audit["epistemicDowngrades"] = epistemic_downgrades
    if grounding_issues:
        logger.warning(
            "Intelligence grounding withheld %s unsupported claim(s): sections=%s summary=%s "
            "fallbackSummary=%s profile=%s findings=%s",
            len(grounding_issues),
            grounding_audit["withheldSections"],
            grounding_audit["summaryWithheld"],
            grounding_audit["summaryFallbackFromSections"],
            grounding_audit["clearedProfileFields"],
            grounding_audit["rejectedFindingCount"],
        )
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
        research_gaps=research_gaps or None,
        ai_usage_json={
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "model": usage.model,
            "invalid_evidence_references": invalid,
            "grounding": grounding_audit,
        },
        model=usage.model or None,
    )
    db.add(report)
    db.flush()
    for index, finding in enumerate(payload.findings):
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
                metadata_json=finding_metadata[index],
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
