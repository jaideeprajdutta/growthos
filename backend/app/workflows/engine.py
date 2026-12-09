"""Stage 4 Workflow Audit generation.

Maps a company's actual operating workflows from Stage 1 evidence and Stage 2
diagnosis, then records evidence-backed bottlenecks and improvement
opportunities. AI writes the analysis; deterministic code owns validation:

- evidence ids are checked against the company's evidence store;
- diagnostic references are checked against the latest Stage 2 run;
- narrative claims pass the grounding gate;
- a workflow that claims to be supported without evidence is downgraded;
- steps without evidence are explicitly marked inferred;
- priority inputs are calibrated and scored deterministically;
- valid items are persisted even when others are rejected.

Stage 4 never executes an automation.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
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
from app.models import (
    Company,
    CompanyIntelligenceProfile,
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    GrowthStrategy,
    IntelligenceFinding,
    IntelligenceReport,
    Workflow,
    WorkflowAudit,
    WorkflowFinding,
    WorkflowImprovement,
    WorkflowStep,
)
from app.research import evidence_quality
from app.workflows import calibration, scoring

logger = logging.getLogger("growthos.workflows")

WORKFLOW_CATEGORIES: dict[str, str] = {
    "lead_capture_qualification": "Lead capture and qualification",
    "sales_pipeline": "Sales and pipeline management",
    "customer_onboarding": "Customer onboarding",
    "support_resolution": "Customer support and issue resolution",
    "marketing_operations": "Marketing and campaign operations",
    "approvals_handoffs": "Internal approvals and handoffs",
    "data_reporting": "Data management and reporting",
    "retention_success": "Retention and customer success",
    "administrative_operations": "Repetitive administrative operations",
}

WORKFLOW_STATUSES = ("supported", "inferred", "not_applicable", "insufficient_evidence")
FINDING_CATEGORIES = (
    "repetitive_manual_work",
    "unnecessary_approval",
    "slow_handoff",
    "duplicate_data_entry",
    "poor_tool_integration",
    "unclear_ownership",
    "process_gap",
    "reporting_blind_spot",
    "customer_friction",
    "scalability_risk",
)
IMPROVEMENT_TYPES = (
    "process_simplification",
    "ownership_handoff",
    "tool_configuration",
    "integration",
    "automation",
    "human_approval",
)
FINDING_STATUSES = ("proposed", "accepted", "rejected", "deferred")

MAX_WORKFLOW_ITEMS = 20
MAX_STEPS = 12
MAX_FINDINGS_PER_WORKFLOW = 5
MAX_IMPROVEMENTS = 3
MAX_EVIDENCE_RECORDS = 40
MAX_EVIDENCE_CHARS = 30_000
MAX_REPAIR_ATTEMPTS = 3

# -- AI payload ---------------------------------------------------------------


class StepPayload(BaseModel):
    name: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=4000)
    owner_role: str = Field(default="", max_length=300)
    tools: list[str] = Field(default_factory=list)
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    handoff_to: str = Field(default="", max_length=300)
    automation_level: str = Field(default="unknown", max_length=30)
    approval_point: bool = False
    dependencies: list[str] = Field(default_factory=list)
    bottleneck_notes: str = Field(default="", max_length=3000)
    evidence_ids: list[str] = Field(default_factory=list)
    inferred: bool = False


class ImprovementPayload(BaseModel):
    improvement_type: str = Field(default="process_simplification", max_length=50)
    description: str = Field(default="", max_length=4000)
    expected_benefit: str = Field(default="", max_length=3000)
    benefit_basis: str = Field(default="hypothesis", max_length=20)
    required_tools: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    effort: int = Field(default=3, ge=0, le=100)
    requires_approval: bool = False
    automation_opportunity: bool = False
    success_measure: str = Field(default="", max_length=3000)


class FindingPayload(BaseModel):
    category: str = Field(default="process_gap", max_length=50)
    problem: str = Field(default="", max_length=4000)
    step_name: str = Field(default="", max_length=300)
    business_impact: str = Field(default="", max_length=4000)
    affected_stakeholders: list[str] = Field(default_factory=list)
    root_cause_hypothesis: str = Field(default="", max_length=4000)
    confidence: float = Field(default=0.4, ge=-10, le=10)
    evidence_limitations: str = Field(default="", max_length=3000)
    validation_method: str = Field(default="", max_length=3000)
    dependencies: list[str] = Field(default_factory=list)
    impact: int = Field(default=3, ge=0, le=100)
    urgency: int = Field(default=3, ge=0, le=100)
    frequency_scale: int = Field(default=2, ge=0, le=100)
    effort: int = Field(default=3, ge=0, le=100)
    time_to_validate_days: int = Field(default=14, ge=0, le=1000)
    evidence_ids: list[str] = Field(default_factory=list)
    diagnostic_finding_id: str = Field(default="", max_length=36)
    improvements: list[ImprovementPayload] = Field(default_factory=list)


class WorkflowPayload(BaseModel):
    name: str = Field(default="", max_length=300)
    category: str = Field(default="", max_length=50)
    objective: str = Field(default="", max_length=4000)
    trigger: str = Field(default="", max_length=3000)
    expected_outcome: str = Field(default="", max_length=3000)
    status: str = Field(default="insufficient_evidence", max_length=30)
    confidence: float = Field(default=0.3, ge=-10, le=10)
    rationale: str = Field(default="", max_length=3000)
    evidence_ids: list[str] = Field(default_factory=list)
    steps: list[StepPayload] = Field(default_factory=list)
    findings: list[FindingPayload] = Field(default_factory=list)


class WorkflowRepairPayload(BaseModel):
    name: str = Field(default="", max_length=300)
    objective: str = Field(default="", max_length=4000)
    trigger: str = Field(default="", max_length=3000)
    expected_outcome: str = Field(default="", max_length=3000)
    rationale: str = Field(default="", max_length=3000)


class WorkflowAuditPayload(BaseModel):
    summary: str = Field(default="", max_length=5000)
    workflows: list[WorkflowPayload] = Field(default_factory=list)


@dataclass
class WorkflowAuditResult:
    audit: WorkflowAudit
    reused: bool = False
    workflows: int = 0
    supported_workflows: int = 0
    findings: int = 0
    improvements: int = 0
    rejected: list[dict] = field(default_factory=list)
    status: str = "completed"


# -- helpers ------------------------------------------------------------------


def _normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _generation_key(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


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


def _bounded_int(value, low: int, high: int, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _statements(evidence_ids: list[str], evidence_by_id: dict) -> list[str]:
    return [
        evidence_by_id[evidence_id].extracted_statement or ""
        for evidence_id in evidence_ids
        if evidence_by_id.get(evidence_id) is not None
    ]


def _unsupported(texts: list[str], statements: list[str]) -> list[str]:
    return [text for text in texts if text and find_unsupported_claims(text, statements)]


def _workflow_texts(item: WorkflowPayload) -> list[str]:
    return [
        text
        for text in (item.name, item.objective, item.trigger, item.expected_outcome, item.rationale)
        if text and text.strip()
    ]


def _step_texts(step: StepPayload) -> list[str]:
    return [
        text
        for text in (step.name, step.description, step.owner_role, step.handoff_to, step.bottleneck_notes)
        if text and text.strip()
    ]


def _finding_texts(item: FindingPayload) -> list[str]:
    texts = [
        item.problem,
        item.business_impact,
        item.root_cause_hypothesis,
        item.evidence_limitations,
        item.validation_method,
        *item.affected_stakeholders,
        *item.dependencies,
    ]
    for improvement in item.improvements:
        texts += [
            improvement.description,
            improvement.expected_benefit,
            improvement.success_measure,
            *improvement.required_tools,
            *improvement.dependencies,
            *improvement.risks,
        ]
    return [text for text in texts if text and text.strip()]


def _workflow_confidence(
    status: str, cited_ids: list[str], company_website: str | None, evidence_by_id: dict
) -> float:
    from app.strategies.calibration import evidence_confidence

    if status == "not_applicable":
        return 0.5
    cited = [evidence_by_id[evidence_id] for evidence_id in cited_ids if evidence_id in evidence_by_id]
    base = evidence_confidence(
        SimpleNamespace(category="potential_bottleneck", confidence=0.4), cited, company_website
    )[0]
    if status == "inferred":
        return round(min(base, 0.5), 2)
    if status == "insufficient_evidence":
        return round(min(base, 0.3), 2)
    return base


def _validate_evidence_ids(ids: list[str], valid_ids: set[str]) -> list[str]:
    result: list[str] = []
    for evidence_id in ids or []:
        if evidence_id in valid_ids and evidence_id not in result:
            result.append(evidence_id)
    return result


# -- prompt -------------------------------------------------------------------


def build_workflow_audit_prompt(
    company: Company,
    profile,
    report: IntelligenceReport | None,
    intelligence_findings: list,
    diagnosis_run: DiagnosticRun | None,
    diagnostic_findings: list,
    strategies: list,
    evidence_rows: list,
    previous_workflows: list[str],
) -> str:
    report_sections = (report.sections or {}) if report is not None else {}
    lines = [
        "You are a senior operations auditor mapping how ONE specific company actually works.",
        "This is a workflow audit, not a strategy essay: map real processes, their steps, owners, tools,",
        "handoffs, approvals and failure points, then name specific bottlenecks and improvements.",
        "",
        "## Non-negotiable rules",
        "- Use only the supplied Stage 1 intelligence, Stage 2 diagnosis, Stage 3 strategies and evidence.",
        "- Never invent process steps, teams, tools, owners, volumes, times, costs, savings or performance metrics.",
        "- Every observation needs an evidence id from the evidence list. If evidence is thin, mark the workflow",
        "  'inferred' or 'insufficient_evidence' and say what is missing - do not fill gaps with plausible detail.",
        "- Distinguish verified current process (supported) from an inference or a proposed future process.",
        "- A recommendation is never written as an existing workflow fact.",
        "- Do not execute or promise automation; describe opportunities only.",
        "- Return exactly one workflow entry per category key below, in this order. Use 'not_applicable' when the",
        "  business does not have that workflow, and 'insufficient_evidence' when the evidence cannot support it.",
        "- For supported/inferred workflows provide ordered steps; for not_applicable/insufficient_evidence leave",
        "  steps and findings empty.",
        "- Findings must be specific to this company's process, not generic advice.",
        "- Expected benefits are hypotheses unless measured data supports them; never promise time or money saved.",
        "- diagnostic_finding_id must be an exact id from the Stage 2 finding list, or empty.",
        "- Frequency/scale above 'low' is only allowed when the evidence states a volume, count or duration.",
        "",
        "## Nine workflow categories (use these exact keys)",
        *(f"- {key}: {label}" for key, label in WORKFLOW_CATEGORIES.items()),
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
        "",
    ]
    if report_sections:
        lines += ["## Stage 1 intelligence report (latest)"]
        for name, text in report_sections.items():
            if text:
                lines.append(f"- {name}: {str(text)[:1000]}")
    if intelligence_findings:
        lines += [
            "",
            "## Stage 1 intelligence findings",
            *(
                f"- [{finding.category}] {finding.title} - {finding.description or ''}"
                for finding in intelligence_findings[:25]
            ),
        ]
    if diagnosis_run is not None:
        lines += [
            "",
            "## Stage 2 diagnosis (latest run)",
            f"- Overall assessment: {diagnosis_run.summary or 'not recorded'}",
            "- Findings (use exact ids when referencing one):",
            *(
                f"- id={finding.id} | dimension={finding.dimension} | category={finding.category} | "
                f"problem={finding.problem_statement or ''} | root cause={finding.root_cause_hypothesis or ''}"
                for finding in diagnostic_findings
            ),
        ]
    if strategies:
        lines += [
            "",
            "## Stage 3 strategies already in the workspace (do not duplicate them as workflow facts)",
            *(
                f"- {strategy.title} [{strategy.growth_lever}] - {(strategy.objective or '')[:240]}"
                for strategy in strategies[:12]
            ),
        ]
    if previous_workflows:
        lines += [
            "",
            "## Workflows already mapped in earlier audits (avoid duplicate names)",
            *(f"- {name}" for name in previous_workflows[:20]),
        ]
    lines += [
        "",
        f"## Evidence ({len(evidence_rows)} ranked records)",
        UNTRUSTED_EVIDENCE_INSTRUCTION,
        *(
            f"- {evidence.id} | {evidence.source_url} | {evidence.dimension} | {evidence.extracted_statement or ''}"
            for evidence in evidence_rows
        ),
        "",
        "Produce the audit now. Be concise: 1-3 sentences per narrative field, at most 8 steps per workflow",
        "and at most 3 findings per workflow.",
    ]
    return "\n".join(lines)


# -- generation ---------------------------------------------------------------


def _recent_audit(db: Session, company_id: str, generation_key: str) -> WorkflowAudit | None:
    return db.execute(
        select(WorkflowAudit)
        .where(WorkflowAudit.company_id == company_id, WorkflowAudit.generation_key == generation_key)
        .order_by(WorkflowAudit.created_at.desc(), WorkflowAudit.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def _repair_workflow(item: WorkflowPayload, evidence_rows: list, statements: list[str], feedback: str):
    cited = [evidence for evidence in evidence_rows if evidence.id in set(item.evidence_ids)]
    lines = [
        "Your previous workflow mapping was rejected by the evidence validator.",
        f"Validator feedback: {feedback}",
        "",
        "Rejected workflow:",
        json.dumps(
            {
                "name": item.name,
                "objective": item.objective,
                "trigger": item.trigger,
                "expected_outcome": item.expected_outcome,
                "rationale": item.rationale,
            },
            ensure_ascii=False,
        )[:5000],
        "",
        "Evidence you may use (only these ids):",
        *(
            f"- {evidence.id} | {evidence.source_url} | {evidence.extracted_statement or ''}"
            for evidence in cited
        ),
        "",
        "Rewrite only the workflow narrative so every claim is supported by the evidence.",
        "Remove unsupported numbers, absolutes and guarantees. Keep the same intent.",
    ]
    try:
        return generate_structured(
            WorkflowRepairPayload,
            "\n".join(lines),
            system_prompt=(
                "You repair a workflow narrative so every claim is supported by the cited evidence. "
                "Never invent steps, tools, owners, numbers or guarantees."
            ),
        ).result
    except Exception as exc:  # a failed repair must not abort the audit
        logger.warning("Workflow repair failed: %s", exc)
        return None


def _fallback_summary(supported: int, findings: int) -> str:
    if supported == 0:
        return "The available evidence did not support a workflow map. More operational evidence is needed."
    if findings == 0:
        return "Workflows were mapped from the available evidence; no specific bottleneck could be grounded yet."
    return "Workflows were mapped from the available evidence and specific bottlenecks were prioritised. See the findings for evidence and limitations."


def generate_workflow_audit(db: Session, company_id: str, force: bool = False) -> WorkflowAuditResult:
    """Run a workflow audit and persist the mapped workflows, findings and improvements.

    Raises ``DomainValidationError`` when there is no research evidence and
    ``AIError`` when AI is unavailable or no workflow can be grounded.
    """
    company = db.get(Company, company_id)
    if company is None:
        raise DomainValidationError(f"Company {company_id} not found.")

    all_evidence = list(
        db.execute(
            select(Evidence)
            .where(Evidence.company_id == company_id)
            .order_by(Evidence.collected_at, Evidence.id)
            .limit(500)
        ).scalars().all()
    )
    if not all_evidence:
        raise DomainValidationError(
            "Run website research first - a workflow audit needs evidence to trace every observation."
        )
    evidence_by_id = {evidence.id: evidence for evidence in all_evidence}
    valid_evidence_ids = set(evidence_by_id)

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
    diagnosis_run = db.execute(
        select(DiagnosticRun)
        .where(DiagnosticRun.company_id == company_id)
        .order_by(DiagnosticRun.run_at.desc(), DiagnosticRun.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    diagnostic_findings = (
        list(
            db.execute(
                select(DiagnosticFinding)
                .where(DiagnosticFinding.company_id == company_id, DiagnosticFinding.run_id == diagnosis_run.id)
                .order_by(DiagnosticFinding.created_at, DiagnosticFinding.id)
            ).scalars().all()
        )
        if diagnosis_run is not None
        else []
    )
    diagnostic_by_id = {finding.id: finding for finding in diagnostic_findings}
    strategies = list(
        db.execute(
            select(GrowthStrategy)
            .where(GrowthStrategy.company_id == company_id)
            .order_by(GrowthStrategy.priority_score.desc(), GrowthStrategy.created_at.desc())
        ).scalars().all()
    )
    profile = db.execute(
        select(CompanyIntelligenceProfile).where(CompanyIntelligenceProfile.company_id == company_id)
    ).scalar_one_or_none()
    evidence_rows, _truncated = evidence_quality.rank_evidence(
        all_evidence, company.website, max_records=MAX_EVIDENCE_RECORDS, max_chars=MAX_EVIDENCE_CHARS
    )

    generation_key = _generation_key(
        company_id,
        report.id if report else "",
        diagnosis_run.id if diagnosis_run else "",
        str(len(all_evidence)),
        ",".join(sorted(strategy.id for strategy in strategies)),
    )
    existing = _recent_audit(db, company_id, generation_key)
    if existing is not None and not force:
        return WorkflowAuditResult(
            audit=existing,
            reused=True,
            status=existing.status,
            rejected=(existing.ai_usage_json or {}).get("rejected", []),
        )

    previous_names = list(
        db.execute(
            select(Workflow.name).where(Workflow.company_id == company_id).order_by(Workflow.created_at.desc()).limit(20)
        ).scalars().all()
    )
    prompt = build_workflow_audit_prompt(
        company,
        profile,
        report,
        intelligence_findings,
        diagnosis_run,
        diagnostic_findings,
        strategies,
        evidence_rows,
        previous_names,
    )
    result = generate_structured(
        WorkflowAuditPayload,
        prompt,
        system_prompt=(
            "You are a senior operations auditor. Map this company's real workflows from the supplied "
            "evidence, cite evidence ids only when they appear in the list, mark inferred processes as "
            "inferred, and never invent operational details, volumes, costs or time savings."
        ),
    )
    payload = result.result
    usage = result.usage

    audit = WorkflowAudit(
        company_id=company_id,
        status="completed",
        summary="",
        model=usage.model or None,
        generation_key=generation_key,
        source="ai",
        input_summary=prompt[:4000] or None,
    )
    db.add(audit)
    db.flush()

    rejected: list[dict] = []
    category_rows: dict[str, Workflow] = {}
    repairs = 0
    supported_count = 0
    finding_count = 0
    improvement_count = 0

    try:
        for item in payload.workflows[:MAX_WORKFLOW_ITEMS]:
            category = (item.category or "").strip()
            if category not in WORKFLOW_CATEGORIES:
                rejected.append(
                    {"kind": "workflow", "title": item.name or category or "(untitled)", "reason": "Unknown workflow category."}
                )
                continue
            if category in category_rows:
                rejected.append(
                    {"kind": "workflow", "title": item.name, "reason": f"Duplicate entry for category {category}."}
                )
                continue

            cited = _validate_evidence_ids(item.evidence_ids, valid_evidence_ids)
            statements = _statements(cited, evidence_by_id)
            unsupported = _unsupported(_workflow_texts(item), statements)
            if unsupported and repairs < MAX_REPAIR_ATTEMPTS:
                repairs += 1
                repaired = _repair_workflow(item, evidence_rows, statements, unsupported[0])
                if repaired is not None:
                    item.name = repaired.name or item.name
                    item.objective = repaired.objective
                    item.trigger = repaired.trigger
                    item.expected_outcome = repaired.expected_outcome
                    item.rationale = repaired.rationale
                    unsupported = _unsupported(_workflow_texts(item), statements)
            if unsupported:
                rejected.append(
                    {
                        "kind": "workflow",
                        "title": item.name or category,
                        "reason": f"Unsupported claim: {unsupported[0][:300]}",
                    }
                )
                continue

            status = item.status if item.status in WORKFLOW_STATUSES else "insufficient_evidence"
            rationale = (item.rationale or "").strip()
            if status == "supported" and not cited:
                status = "inferred"
                rationale = (rationale + " " if rationale else "") + "No evidence was cited, so this is inferred, not verified."
            if status not in ("supported", "inferred"):
                workflow = Workflow(
                    audit_id=audit.id,
                    company_id=company_id,
                    name=(item.name or WORKFLOW_CATEGORIES[category])[:200],
                    category=category,
                    objective=item.objective,
                    trigger=item.trigger,
                    expected_outcome=item.expected_outcome,
                    status=status,
                    confidence=_workflow_confidence(status, cited, company.website, evidence_by_id),
                    rationale=rationale or "No supported workflow was identified for this area.",
                    evidence_ids=cited,
                    metadata_json={"modelConfidence": item.confidence, "modelStatus": item.status},
                )
                db.add(workflow)
                db.flush()
                category_rows[category] = workflow
                continue

            step_rows: list[WorkflowStep] = []
            seen_steps: set[str] = set()
            for step in item.steps[:MAX_STEPS]:
                name = (step.name or "").strip()
                if not name:
                    continue
                key = _normalise(name)
                if key in seen_steps:
                    continue
                seen_steps.add(key)
                step_cited = _validate_evidence_ids(step.evidence_ids, valid_evidence_ids)
                step_statements = _statements(step_cited, evidence_by_id)
                step_unsupported = _unsupported(_step_texts(step), step_statements or statements)
                if step_unsupported:
                    rejected.append(
                        {
                            "kind": "step",
                            "title": name[:200],
                            "reason": f"Unsupported claim: {step_unsupported[0][:300]}",
                        }
                    )
                    continue
                automation = step.automation_level if step.automation_level in (
                    "manual",
                    "automated",
                    "semi_automated",
                    "unknown",
                ) else "unknown"
                step_row = WorkflowStep(
                    workflow_id="",
                    company_id=company_id,
                    sequence=len(step_rows) + 1,
                    name=name[:200],
                    description=step.description,
                    owner_role=step.owner_role[:200],
                    tools=_clean_list(step.tools),
                    inputs=_clean_list(step.inputs),
                    outputs=_clean_list(step.outputs),
                    handoff_to=step.handoff_to[:200],
                    automation_level=automation,
                    approval_point=bool(step.approval_point),
                    dependencies=_clean_list(step.dependencies),
                    bottleneck_notes=step.bottleneck_notes,
                    evidence_ids=step_cited,
                    # A step without evidence is always inferred, whatever the model says.
                    is_inferred=bool(step.inferred) or not step_cited,
                )
                step_rows.append(step_row)

            if not step_rows:
                status = "insufficient_evidence"
                rationale = (rationale + " " if rationale else "") + "No step could be grounded in the evidence."
            workflow_cited = cited[:]
            for step_row in step_rows:
                for evidence_id in step_row.evidence_ids or []:
                    if evidence_id not in workflow_cited:
                        workflow_cited.append(evidence_id)

            workflow = Workflow(
                audit_id=audit.id,
                company_id=company_id,
                name=(item.name or WORKFLOW_CATEGORIES[category])[:200],
                category=category,
                objective=item.objective,
                trigger=item.trigger,
                expected_outcome=item.expected_outcome,
                status=status,
                confidence=_workflow_confidence(status, workflow_cited, company.website, evidence_by_id),
                rationale=rationale,
                evidence_ids=workflow_cited,
                metadata_json={"modelConfidence": item.confidence, "modelStatus": item.status},
            )
            db.add(workflow)
            db.flush()
            category_rows[category] = workflow
            for step_row in step_rows:
                step_row.workflow_id = workflow.id
                db.add(step_row)
            db.flush()
            if status in ("supported", "inferred"):
                supported_count += 1

            step_by_name = {_normalise(step_row.name): step_row for step_row in step_rows}
            seen_findings: set[str] = set()
            for finding_payload in item.findings[:MAX_FINDINGS_PER_WORKFLOW]:
                problem = (finding_payload.problem or "").strip()
                if not problem:
                    rejected.append({"kind": "finding", "title": item.name, "reason": "Missing problem statement."})
                    continue
                problem_key = _normalise(problem)
                if problem_key in seen_findings:
                    continue
                seen_findings.add(problem_key)

                finding_cited = _validate_evidence_ids(finding_payload.evidence_ids, valid_evidence_ids)
                for evidence_id in workflow_cited:
                    if evidence_id not in finding_cited:
                        finding_cited.append(evidence_id)
                if not finding_cited:
                    rejected.append(
                        {"kind": "finding", "title": problem[:120], "reason": "No evidence could be linked."}
                    )
                    continue
                finding_statements = _statements(finding_cited, evidence_by_id)
                missing = [
                    label
                    for label, value in (
                        ("business impact", finding_payload.business_impact),
                        ("root cause", finding_payload.root_cause_hypothesis),
                        ("validation method", finding_payload.validation_method),
                    )
                    if not (value or "").strip()
                ]
                if missing:
                    rejected.append(
                        {
                            "kind": "finding",
                            "title": problem[:120],
                            "reason": f"Missing {', '.join(missing)}.",
                        }
                    )
                    continue
                finding_unsupported = _unsupported(_finding_texts(finding_payload), finding_statements)
                if finding_unsupported:
                    rejected.append(
                        {
                            "kind": "finding",
                            "title": problem[:120],
                            "reason": f"Unsupported claim: {finding_unsupported[0][:300]}",
                        }
                    )
                    continue

                diagnostic = diagnostic_by_id.get(finding_payload.diagnostic_finding_id)
                category_name = finding_payload.category if finding_payload.category in FINDING_CATEGORIES else "process_gap"
                model_inputs = {
                    "impact": finding_payload.impact,
                    "urgency": finding_payload.urgency,
                    "frequency_scale": finding_payload.frequency_scale,
                    "confidence": finding_payload.confidence,
                    "effort": finding_payload.effort,
                    "time_to_validate_days": finding_payload.time_to_validate_days,
                }
                cited_rows = [evidence_by_id[evidence_id] for evidence_id in finding_cited if evidence_by_id.get(evidence_id)]
                calibrated = calibration.calibrate_finding_inputs(
                    model_inputs=model_inputs,
                    category=category_name,
                    diagnostic_finding=diagnostic,
                    cited_evidence=cited_rows,
                    dependencies=_clean_list(finding_payload.dependencies),
                    company_website=company.website,
                )
                breakdown = scoring.explain_finding(
                    impact=calibrated["impact"],
                    confidence=calibrated["confidence"],
                    urgency=calibrated["urgency"],
                    frequency_scale=calibrated["frequency_scale"],
                    effort=calibrated["effort"],
                    time_to_validate_days=calibrated["time_to_validate_days"],
                    dependency_count=len(finding_payload.dependencies or []),
                )
                breakdown["calibration"] = calibrated["calibration"]
                step_row = step_by_name.get(_normalise(finding_payload.step_name))
                finding_row = WorkflowFinding(
                    audit_id=audit.id,
                    workflow_id=workflow.id,
                    step_id=step_row.id if step_row is not None else None,
                    company_id=company_id,
                    diagnostic_finding_id=diagnostic.id if diagnostic is not None else None,
                    category=category_name,
                    problem=problem,
                    business_impact=finding_payload.business_impact,
                    affected_stakeholders=_clean_list(finding_payload.affected_stakeholders),
                    root_cause_hypothesis=finding_payload.root_cause_hypothesis,
                    confidence=calibrated["confidence"],
                    confidence_basis=calibrated["confidence_basis"],
                    evidence_limitations=finding_payload.evidence_limitations,
                    validation_method=finding_payload.validation_method,
                    dependencies=_clean_list(finding_payload.dependencies),
                    impact=calibrated["impact"],
                    urgency=calibrated["urgency"],
                    frequency_scale=calibrated["frequency_scale"],
                    effort=calibrated["effort"],
                    time_to_validate_days=calibrated["time_to_validate_days"],
                    priority_score=breakdown["score"],
                    priority_breakdown=breakdown,
                    status="proposed",
                    evidence_ids=finding_cited,
                    metadata_json={
                        "modelInputs": calibrated["calibration"]["modelInputs"],
                        "calibration": calibrated["calibration"],
                        "stepName": finding_payload.step_name,
                    },
                )
                db.add(finding_row)
                db.flush()
                kept_improvements = 0
                for improvement_payload in finding_payload.improvements[:MAX_IMPROVEMENTS]:
                    description = (improvement_payload.description or "").strip()
                    if not description or kept_improvements >= MAX_IMPROVEMENTS:
                        continue
                    improvement_type = (
                        improvement_payload.improvement_type
                        if improvement_payload.improvement_type in IMPROVEMENT_TYPES
                        else "process_simplification"
                    )
                    benefit_basis = (
                        "measured" if improvement_payload.benefit_basis == "measured" else "hypothesis"
                    )
                    if benefit_basis == "measured":
                        benefit_statements = _statements(finding_cited, evidence_by_id)
                        claimed = numeric_tokens(improvement_payload.expected_benefit or "")
                        if not claimed or claimed - supporting_tokens(benefit_statements):
                            # No measured number supports this benefit: it stays a hypothesis.
                            benefit_basis = "hypothesis"
                    db.add(
                        WorkflowImprovement(
                            finding_id=finding_row.id,
                            company_id=company_id,
                            improvement_type=improvement_type,
                            description=description,
                            expected_benefit=improvement_payload.expected_benefit,
                            benefit_basis=benefit_basis,
                            required_tools=_clean_list(improvement_payload.required_tools),
                            dependencies=_clean_list(improvement_payload.dependencies),
                            risks=_clean_list(improvement_payload.risks),
                            effort=_bounded_int(improvement_payload.effort, 1, 5, 3),
                            requires_approval=bool(improvement_payload.requires_approval),
                            automation_opportunity=bool(improvement_payload.automation_opportunity),
                            success_measure=improvement_payload.success_measure,
                        )
                    )
                    kept_improvements += 1
                if kept_improvements == 0:
                    db.delete(finding_row)
                    rejected.append(
                        {
                            "kind": "finding",
                            "title": problem[:120],
                            "reason": "No valid improvement was proposed.",
                        }
                    )
                    continue
                finding_count += 1
                improvement_count += kept_improvements

        # Every category gets an explicit, honest status.
        for category in WORKFLOW_CATEGORIES:
            if category in category_rows:
                continue
            workflow = Workflow(
                audit_id=audit.id,
                company_id=company_id,
                name=WORKFLOW_CATEGORIES[category],
                category=category,
                status="insufficient_evidence",
                confidence=0.2,
                rationale="The audit did not return a supported assessment for this area.",
                evidence_ids=[],
            )
            db.add(workflow)
            category_rows[category] = workflow
        db.flush()

        if supported_count == 0:
            raise AIError("Workflow audit produced no workflow that could be mapped from the evidence.")

        all_statements = [evidence.extracted_statement or "" for evidence in evidence_rows]
        summary = (payload.summary or "").strip()
        if summary and find_unsupported_claims(summary, all_statements):
            rejected.append({"kind": "summary", "title": "audit summary", "reason": "Unsupported claim; replaced with a factual fallback."})
            summary = ""
        audit.summary = summary or _fallback_summary(supported_count, finding_count)
        audit.status = "partially_completed" if rejected else "completed"
        audit.ai_usage_json = {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "model": usage.model,
            "workflows": len(category_rows),
            "supported_workflows": supported_count,
            "findings": finding_count,
            "improvements": improvement_count,
            "rejected": rejected,
            "generation_id": str(uuid4()),
        }
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(audit)
    return WorkflowAuditResult(
        audit=audit,
        reused=False,
        workflows=len(category_rows),
        supported_workflows=supported_count,
        findings=finding_count,
        improvements=improvement_count,
        rejected=rejected,
        status=audit.status,
    )
