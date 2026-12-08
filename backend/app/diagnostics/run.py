"""Diagnostic run generation.

Turns Stage 1 intelligence (report sections, findings, ranked evidence and the
company profile) into a prioritised growth diagnosis across ten dimensions.

AI produces the analysis; deterministic code owns everything that must be
reliable: evidence-id validation, epistemic downgrades, deduplication,
priority arithmetic and persistence. Missing evidence is never treated as
proof of a weakness - it becomes an explicit unknown.
"""

import logging
import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.client import AIError
from app.ai.grounding import find_unsupported_claims
from app.ai.prompts import UNTRUSTED_EVIDENCE_INSTRUCTION
from app.ai.structured import generate_structured
from app.core.exceptions import DomainValidationError
from app.diagnostics.schemas import DiagnosticFindingPayload, DiagnosticsPayload, SummaryRepairPayload
from app.models import (
    Company,
    CompanyIntelligenceProfile,
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    IntelligenceFinding,
    IntelligenceReport,
    utc_now,
)
from app.research import evidence_quality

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

# The ten dimensions are the growth engine; the business-model lens above tells
# the model how to read them for this company.
GROWTH_DIMENSIONS = {
    "icp_segments": "ICP and customer segments - who is served, segment clarity and fit",
    "positioning": "Positioning and differentiation - value proposition clarity and distinctness",
    "acquisition": "Acquisition and distribution - channels, discoverability and reach",
    "conversion": "Conversion - friction from discovery/consideration to purchase",
    "activation": "Activation and onboarding - how quickly customers reach value",
    "retention": "Retention and engagement - repeat usage, satisfaction and loyalty",
    "monetization": "Monetization and pricing - alignment between price, value and segment",
    "expansion": "Expansion and referrals - growing existing accounts and organic distribution",
    "sales_gtm": "Sales and go-to-market - motion, messaging and GTM fit",
    "growth_operations": "Growth operations - operational constraints on sustainable growth",
}

MAX_EVIDENCE_RECORDS = 40
MAX_EVIDENCE_CHARS = 30_000
MAX_FINDINGS = 12
# Repairs are extra AI calls: bound them per run.
MAX_REPAIR_ATTEMPTS = 3
# A repeated request inside this window reuses the persisted run instead of
# paying for another AI generation.
IDEMPOTENCY_SECONDS = 120


def framework_for_business_model(business_model: str | None) -> str:
    """Return the deterministic diagnostic lens for a business model."""
    return BUSINESS_MODEL_FRAMEWORKS.get((business_model or "other").lower(), BUSINESS_MODEL_FRAMEWORKS["other"])


def _dimension_block() -> str:
    return "\n".join(f"- {key}: {text}" for key, text in GROWTH_DIMENSIONS.items())


def build_diagnostics_prompt(
    company: Company,
    profile,
    findings: list,
    evidence_rows: list,
    report: IntelligenceReport | None = None,
) -> str:
    diversity = evidence_quality.diversity_summary(evidence_rows, company.website)
    domains = ", ".join(f"{domain} ({count})" for domain, count in sorted(diversity["domains"].items())) or "none"
    report_sections = (report.sections or {}) if report is not None else {}
    lines = [
        "You are a senior growth diagnostician analysing one specific digital business.",
        "Diagnose this company - never write generic startup advice. Use only the supplied context.",
        "",
        "## Ten growth dimensions",
        _dimension_block(),
        "",
        "## Grounding and reasoning rules",
        "- Base each finding strictly on cited evidence; do not generalise beyond what it states.",
        "- Missing evidence is NOT proof of a weakness. If a dimension lacks evidence, return an 'unknown_area' finding that says what is unknown and what would resolve it.",
        "- Distinguish a symptom from a root cause. Say which is which and cite the evidence.",
        "- Keep verified facts, evidence-backed inferences and hypotheses distinct (evidence_basis).",
        "- Never invent revenue, conversion, retention, customer counts, prices or baselines.",
        "- Do not repeat the same diagnosis in different words; merge related observations into one finding.",
        "- Connect findings across research categories when they share a cause.",
        "- Prefer a few specific, prioritised diagnoses over a long list.",
        "- Do not convert stated intent or possibility into realised behaviour; preserve sandbox/pilot qualifiers.",
        "- Return one dimension_assessments entry for EVERY one of the ten dimensions: status is problem_identified, opportunity_identified, no_substantiated_problem, insufficient_evidence or not_applicable, with a short reason. Never imply a dimension is healthy without evidence.",
        "- The summary may only restate the validated findings. It must contain no new numbers, absolutes or facts.",
        "",
        "## Company",
        f"- Name: {company.name}",
        f"- Website: {company.website or 'unknown'}",
        f"- Industry: {company.industry or 'unknown'}",
        f"- Business model: {company.business_model}",
        f"- Stage: {company.business_stage}",
        f"- Target audience: {company.target_audience or 'unknown'}",
        f"- Description: {company.company_description or 'unknown'}",
        f"- Strategic priorities: {profile.strategic_priorities if profile else 'none recorded'}",
        "",
        "## Business-model lens",
        framework_for_business_model(company.business_model),
    ]
    if not evidence_rows and report is None:
        lines += [
            "",
            "## Missing research input",
            "No research evidence or intelligence report is available. Do NOT assert any company "
            "weakness. Return 'unknown_area' findings that name what must be researched and why "
            "it matters, plus any diagnosis that follows directly from the supplied company fields.",
        ]
    if report_sections:
        lines += ["", "## Latest intelligence report (Stage 1)"]
        for name, text in report_sections.items():
            if text:
                lines.append(f"- {name}: {str(text)[:1200]}")
    if findings:
        lines += [
            "",
            "## Intelligence findings",
            *(f"- [{finding.category}] {finding.title} - {finding.description or ''}" for finding in findings[:40]),
        ]
    lines += [
        "",
        f"## Evidence ({len(evidence_rows)} records; domains: {domains})",
        UNTRUSTED_EVIDENCE_INSTRUCTION,
    ]
    for evidence in evidence_rows:
        reliability = evidence.reliability_json or {}
        lines.append(
            f"- {evidence.id} | {evidence.source_url} | {reliability.get('category') or evidence.dimension} | "
            f"{'independent' if reliability.get('sourceClass') == 'independent' else 'company-published'} | "
            f"{evidence.extracted_statement or ''} | {(evidence.supporting_excerpt or '')[:600]}"
        )
    return "\n".join(lines)


def _normalised_key(text: str) -> str:
    return re.sub(r"\W+", " ", (text or "").lower()).strip()[:120]


def _priority(impact: int, urgency: int, confidence: float, effort: int) -> float:
    """Deterministic ICE-style score; the model never supplies this value."""
    return round((impact * urgency * max(confidence, 0.05)) / max(effort, 1), 3)


def _post_process(payload: DiagnosticsPayload, valid_ids: set[str]) -> tuple[list[dict], list[str]]:
    """Validate, deduplicate and prioritise findings deterministically."""
    invalid_references: list[str] = []
    prepared: list[dict] = []
    seen: dict[str, dict] = {}

    for finding in payload.findings:
        evidence_ids = []
        for evidence_id in finding.evidence_ids or []:
            if evidence_id in valid_ids:
                if evidence_id not in evidence_ids:
                    evidence_ids.append(evidence_id)
            else:
                invalid_references.append(evidence_id)

        category = finding.category
        basis = finding.evidence_basis
        missing = finding.missing_information
        if category == "confirmed_issue" and not evidence_ids:
            # Never present an uncited issue as confirmed.
            category = "potential_bottleneck"
            basis = "hypothesis"
            missing = (
                (missing + " " if missing else "")
                + "No supporting evidence was cited, so this is a hypothesis, not a confirmed issue."
            )

        impact = finding.impact or finding.severity or 3
        item = {
            "dimension": finding.dimension,
            "problem_statement": finding.problem_statement,
            "description": finding.description,
            "category": category,
            "evidence_basis": basis,
            "impact": impact,
            "urgency": finding.urgency,
            "effort": finding.effort,
            "confidence": finding.confidence,
            "confidence_basis": finding.confidence_basis,
            "priority": _priority(impact, finding.urgency, finding.confidence, finding.effort),
            "why_it_matters": finding.why_it_matters,
            "root_cause_hypothesis": finding.root_cause_hypothesis,
            "validation_method": finding.validation_method,
            "suggested_next_step": finding.suggested_next_step,
            "missing_information": missing,
            "evidence_ids": evidence_ids,
        }
        key = _normalised_key(finding.problem_statement) or _normalised_key(finding.description)
        existing = seen.get(key)
        if existing is None or item["priority"] > existing["priority"]:
            seen[key] = item

    prepared = sorted(seen.values(), key=lambda item: (-item["priority"], item["dimension"]))[:MAX_FINDINGS]
    return prepared, sorted(set(invalid_references))


def _item_blocks(item: dict) -> list[str]:
    return [
        item.get("problem_statement"),
        item.get("description"),
        item.get("why_it_matters"),
        item.get("root_cause_hypothesis"),
        item.get("suggested_next_step"),
    ]


def _unsupported_blocks(blocks: list[str], statements: list[str]) -> list[str]:
    return [text for text in blocks if text and find_unsupported_claims(text, statements)]


def _repair_prompt(item: dict, evidence_rows: list, feedback: str) -> str:
    cited = [evidence for evidence in evidence_rows if evidence.id in item["evidence_ids"]]
    lines = [
        "Your previous growth-diagnosis finding was rejected by the evidence validator.",
        f"Validator feedback: {feedback}",
        "",
        "Rejected finding:",
        f"- dimension: {item['dimension']}",
        f"- problem: {item['problem_statement']}",
        f"- description: {item['description']}",
        f"- why it matters: {item['why_it_matters']}",
        f"- root cause: {item['root_cause_hypothesis']}",
        f"- next step: {item['suggested_next_step']}",
        "",
        "Evidence you may cite (use only these ids):",
    ]
    lines += [
        f"- {evidence.id} | {evidence.source_url} | {evidence.extracted_statement or ''} | {(evidence.supporting_excerpt or '')[:500]}"
        for evidence in cited
    ]
    lines += [
        "",
        "Return one corrected finding. Remove or rephrase every claim the evidence does not support.",
        "Never invent numbers. Keep the same dimension and cite only the evidence ids above.",
        "If nothing can be supported, use category 'unknown_area' and explain what evidence is missing.",
    ]
    return "\n".join(lines)


def _evidence_confidence(item: dict, evidence_rows: list, company_website: str | None) -> tuple[float, str]:
    """Transparent heuristic confidence - not a statistically calibrated score."""
    cited = [evidence for evidence in evidence_rows if evidence.id in item["evidence_ids"]]
    domains = {evidence_quality.source_domain(evidence.source_url) for evidence in cited}
    independent = {
        domain for domain in domains if domain and not evidence_quality.is_company_domain(domain, company_website)
    }
    basis = item["evidence_basis"]
    score = {"verified_fact": 0.75, "evidence_inference": 0.55, "hypothesis": 0.35}.get(basis, 0.5)
    reasons = [f"Basis: {basis.replace('_', ' ')}"]
    if independent:
        score += 0.1
        reasons.append(f"{len(independent)} independent domain(s) corroborate")
    elif cited:
        reasons.append("Only company-published evidence")
    if len(cited) >= 2:
        score += 0.05
        reasons.append(f"{len(cited)} cited evidence records")
    if not cited:
        score -= 0.1
        reasons.append("No cited evidence")
    if any((evidence.reliability_json or {}).get("imageAnalysis") for evidence in cited):
        score -= 0.1
        reasons.append("Image-derived evidence only")
    score = round(min(0.9, max(0.05, score)), 2)
    return score, "; ".join(reasons)


def _dimension_assessments(payload: DiagnosticsPayload, prepared: list[dict]) -> list[dict]:
    """One explicit status per dimension, reconciled with actual findings."""
    supplied = {assessment.dimension: assessment for assessment in payload.dimension_assessments}
    results: list[dict] = []
    for dimension in GROWTH_DIMENSIONS:
        assessment = supplied.get(dimension)
        dimension_findings = [item for item in prepared if item["dimension"] == dimension]
        if dimension_findings:
            if any(item["category"] in ("confirmed_issue", "potential_bottleneck") for item in dimension_findings):
                status = "problem_identified"
            elif any(item["category"] == "recommendation" for item in dimension_findings):
                status = "opportunity_identified"
            else:
                status = "insufficient_evidence"
            rationale = (assessment.rationale if assessment else "") or f"{len(dimension_findings)} finding(s) recorded."
        elif assessment is not None:
            status = assessment.status
            if status in ("problem_identified", "opportunity_identified"):
                # No finding backs a positive status: never imply health or a problem.
                status = "insufficient_evidence"
            rationale = assessment.rationale or "No finding was recorded for this dimension."
        else:
            status = "insufficient_evidence"
            rationale = "No finding was recorded and no assessment was supplied for this dimension."
        results.append({"dimension": dimension, "status": status, "rationale": rationale[:1000]})
    return results


def _fallback_summary(prepared: list[dict]) -> str:
    if not prepared:
        return "No growth diagnosis could be produced from the available evidence."
    top = prepared[0]
    unknown = sum(1 for item in prepared if item["category"] == "unknown_area")
    return (
        f"{len(prepared)} prioritised diagnoses across {len({item['dimension'] for item in prepared})} growth dimensions. "
        f"Highest priority: {top['problem_statement']} ({top['dimension']}, priority {top['priority']}). "
        f"{unknown} dimension(s) remain unknown pending more evidence."
    )


def generate_diagnostics(db: Session, company_id: str, force: bool = False) -> DiagnosticRun:
    """Run the diagnostic engine and persist a ``DiagnosticRun`` with findings.

    Raises ``DomainValidationError`` when there is no Stage 1 input and
    ``AIError`` when no AI provider is configured.
    """
    company = db.get(Company, company_id)
    if company is None:
        raise DomainValidationError(f"Company {company_id} not found.")

    latest_run = db.execute(
        select(DiagnosticRun)
        .where(DiagnosticRun.company_id == company_id)
        .order_by(DiagnosticRun.run_at.desc(), DiagnosticRun.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if (
        not force
        and latest_run is not None
        and latest_run.run_at is not None
        and (utc_now() - latest_run.run_at.replace(tzinfo=latest_run.run_at.tzinfo or utc_now().tzinfo)) < timedelta(seconds=IDEMPOTENCY_SECONDS)
    ):
        # Repeated clicks inside the window return the persisted diagnosis
        # instead of paying for an identical AI run.
        return latest_run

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
        findings_query = findings_query.where(IntelligenceFinding.report_id == latest_report.id)
    findings = db.execute(findings_query.order_by(IntelligenceFinding.created_at)).scalars().all()

    all_evidence = db.execute(
        select(Evidence)
        .where(Evidence.company_id == company_id)
        .order_by(Evidence.collected_at, Evidence.id)
        .limit(500)
    ).scalars().all()
    evidence_rows, _truncated = evidence_quality.rank_evidence(
        list(all_evidence),
        company.website,
        max_records=MAX_EVIDENCE_RECORDS,
        max_chars=MAX_EVIDENCE_CHARS,
    )
    prompt = build_diagnostics_prompt(company, profile, list(findings), evidence_rows, latest_report)
    result = generate_structured(
        DiagnosticsPayload,
        prompt,
        system_prompt=(
            "You are a senior growth diagnostician. Produce structured, evidence-backed diagnoses for this "
            "specific company, across the ten growth dimensions. Cite evidence IDs only when present in the "
            "provided evidence list. Distinguish confirmed issues, inferences and hypotheses. Never upgrade "
            "intent into realised behaviour, never assert an absence the evidence does not state, and never "
            "treat missing evidence as proof of a weakness."
        ),
    )
    payload = result.result
    usage = result.usage
    valid_ids = {evidence.id for evidence in evidence_rows}

    prepared, invalid_references = _post_process(payload, valid_ids)

    # Per-finding grounding gate: repair once where possible, then reject only
    # the unsupported finding. Never discard every valid diagnosis, and never
    # turn an unsupported number into a fact.
    kept: list[dict] = []
    rejected: list[dict] = []
    repairs = 0
    for item in prepared:
        statements = [evidence.extracted_statement or "" for evidence in evidence_rows if evidence.id in item["evidence_ids"]]
        unsupported = _unsupported_blocks(_item_blocks(item), statements)
        if unsupported and repairs < MAX_REPAIR_ATTEMPTS:
            repairs += 1
            try:
                repaired_result = generate_structured(
                    DiagnosticFindingPayload,
                    _repair_prompt(item, evidence_rows, unsupported[0]),
                    system_prompt=(
                        "You repair a diagnostic finding so every claim is supported by the cited "
                        "evidence. Never invent numbers and never upgrade an inference into a fact."
                    ),
                )
                repaired_payload = DiagnosticsPayload(summary="", findings=[repaired_result.result])
                repaired_items, _ = _post_process(repaired_payload, valid_ids)
                if repaired_items:
                    repaired = repaired_items[0]
                    repaired["dimension"] = item["dimension"]
                    repaired_statements = [
                        evidence.extracted_statement or ""
                        for evidence in evidence_rows
                        if evidence.id in repaired["evidence_ids"]
                    ]
                    if not _unsupported_blocks(_item_blocks(repaired), repaired_statements):
                        item = repaired
                        unsupported = []
            except Exception as exc:  # a failed repair must not abort the run
                logger.warning("Diagnosis repair failed: %s", exc)
        if unsupported:
            rejected.append(
                {"problem_statement": item["problem_statement"][:200], "reason": unsupported[0][:300]}
            )
            continue
        kept.append(item)

    if not kept:
        raise AIError(
            "Diagnostics generation failed: no finding could be grounded in the available evidence."
        )
    prepared = sorted(kept, key=lambda item: (-item["priority"], item["dimension"]))[:MAX_FINDINGS]

    # Confidence is deterministic and evidence-based; the model's number is
    # kept only for comparison in metadata.
    for item in prepared:
        item["model_confidence"] = item["confidence"]
        item["confidence"], item["confidence_basis"] = _evidence_confidence(
            item, evidence_rows, company.website
        )
        item["priority"] = _priority(item["impact"], item["urgency"], item["confidence"], item["effort"])
    prepared = sorted(prepared, key=lambda item: (-item["priority"], item["dimension"]))[:MAX_FINDINGS]

    all_statements = [evidence.extracted_statement or "" for evidence in evidence_rows]
    summary = (payload.summary or "").strip()
    if summary and find_unsupported_claims(summary, all_statements):
        repaired_summary = ""
        try:
            repaired_summary = generate_structured(
                SummaryRepairPayload,
                "Your previous overall assessment was rejected by the evidence validator.\n"
                f"Rejected summary: {summary}\n"
                "Validator feedback: it contains a numeric or absolute claim not supported by the evidence.\n"
                "Validated findings:\n"
                + "\n".join(f"- {item['problem_statement']}" for item in prepared)
                + "\n\nRewrite a short assessment using ONLY the validated findings. Remove every "
                "unsupported number or absolute claim. Do not add new facts.",
                system_prompt=(
                    "You repair an executive summary so every claim is supported by the listed "
                    "findings. Never invent numbers or absolutes."
                ),
            ).result.summary.strip()
        except Exception as exc:  # repair is best effort; the fallback is honest
            logger.warning("Summary repair failed: %s", exc)
        if repaired_summary and not find_unsupported_claims(repaired_summary, all_statements):
            summary = repaired_summary
        else:
            rejected.append(
                {"problem_statement": "overall summary", "reason": "unsupported numeric or absolute claim"}
            )
            summary = ""
    summary = summary or _fallback_summary(prepared)
    dimension_assessments = _dimension_assessments(payload, prepared)
    overall_confidence = round(
        payload.overall_confidence
        if payload.findings
        else 0.0,
        2,
    )
    dimension_counts: dict[str, int] = {}
    for item in prepared:
        dimension_counts[item["dimension"]] = dimension_counts.get(item["dimension"], 0) + 1

    run = DiagnosticRun(
        company_id=company_id,
        model=usage.model or None,
        summary=summary,
        ai_usage_json={
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "model": usage.model,
            "overall_confidence": overall_confidence,
            "finding_count": len(prepared),
            "dimension_counts": dimension_counts,
            "dimensions_covered": sorted(dimension_counts),
            # Explicit status for all ten dimensions (never implies health).
            "dimension_assessments": dimension_assessments,
            "evidence_count": len(evidence_rows),
            "business_model": company.business_model,
            "source_diversity": evidence_quality.diversity_summary(evidence_rows, company.website),
            "invalid_evidence_references": invalid_references,
            # Findings excluded after a failed repair, with the exact reason.
            "rejected_findings": rejected,
        },
        input_summary=prompt[:4000] or None,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    for item in prepared:
        db.add(
            DiagnosticFinding(
                run_id=run.id,
                company_id=company_id,
                dimension=item["dimension"],
                problem_statement=item["problem_statement"] or None,
                description=item["description"] or None,
                category=item["category"],
                severity=item["impact"],
                confidence=item["confidence"],
                evidence_ids=item["evidence_ids"] or None,
                root_cause_hypothesis=item["root_cause_hypothesis"] or None,
                validation_method=item["validation_method"] or None,
                suggested_next_step=item["suggested_next_step"] or None,
                metadata_json={
                    "impact": item["impact"],
                    "urgency": item["urgency"],
                    "effort": item["effort"],
                    "priority": item["priority"],
                    "evidenceBasis": item["evidence_basis"],
                    "whyItMatters": item["why_it_matters"],
                    "confidenceBasis": item["confidence_basis"],
                    "modelConfidence": item["model_confidence"],
                    "missingInformation": item["missing_information"],
                },
            )
        )
    db.commit()
    return run
