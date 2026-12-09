"""Stage 4 Workflow Audit engine tests."""

from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.ai.client import AIError, StructuredResult, Usage
from app.core.exceptions import DomainValidationError
from app.models import (
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    IntelligenceFinding,
    IntelligenceReport,
    ResearchRun,
    Workflow,
    WorkflowAudit,
    WorkflowFinding,
    WorkflowImprovement,
    WorkflowStep,
    utc_now,
)
from app.workflows import generate_workflow_audit
from app.workflows.engine import (
    FindingPayload,
    ImprovementPayload,
    StepPayload,
    WorkflowAuditPayload,
    WorkflowPayload,
    WorkflowRepairPayload,
)
from tests.helpers import make_company


def _result(payload):
    return StructuredResult(payload, Usage(10, 5, "test-model"), "test-model")


def stage_inputs(db, company):
    research = ResearchRun(company_id=company.id, source_url="https://example.com")
    db.add(research)
    db.commit()
    db.refresh(research)
    evidence = Evidence(
        run_id=research.id,
        company_id=company.id,
        source_url="https://example.com/contact",
        source_type="website",
        dimension="website",
        extracted_statement="The contact page asks prospects to submit a form and the team follows up to book a call.",
        supporting_excerpt="Contact us and our team will book a call.",
        classification="observed",
        verification_status="unverified",
        collected_at=utc_now(),
    )
    db.add(evidence)
    db.flush()
    report = IntelligenceReport(
        company_id=company.id,
        run_id=research.id,
        version=1,
        sections={"company_overview": "A small B2B services company."},
        findings_count=1,
    )
    db.add(report)
    db.flush()
    db.add(
        IntelligenceFinding(
            company_id=company.id,
            report_id=report.id,
            run_id=research.id,
            dimension="operations",
            title="Manual inbound follow-up",
            category="process",
            description="The team follows up with inbound leads manually.",
            status="published",
        )
    )
    diagnosis = DiagnosticRun(company_id=company.id, summary="Lead handling is manual.")
    db.add(diagnosis)
    db.flush()
    diagnostic = DiagnosticFinding(
        run_id=diagnosis.id,
        company_id=company.id,
        dimension="conversion",
        problem_statement="Inbound leads wait for a manual review.",
        description="No owner is assigned to the review queue.",
        category="confirmed_issue",
        confidence=0.6,
        evidence_ids=[evidence.id],
        metadata_json={"impact": 4, "urgency": 4, "effort": 3},
    )
    db.add(diagnostic)
    db.commit()
    db.refresh(diagnostic)
    return evidence, diagnostic


def step(**overrides):
    values = dict(
        name="Qualify inbound lead",
        description="A founder reviews the submitted form and books a call.",
        owner_role="Founder",
        tools=["Email"],
        inputs=["Inbound form"],
        outputs=["Booked call"],
        handoff_to="Sales",
        automation_level="manual",
        approval_point=False,
        dependencies=[],
        bottleneck_notes="The review waits for founder attention.",
        evidence_ids=[],
        inferred=False,
    )
    values.update(overrides)
    return StepPayload(**values)


def improvement(**overrides):
    values = dict(
        improvement_type="ownership_handoff",
        description="Assign the inbound review queue to one named owner with a daily slot.",
        expected_benefit="Shorter wait before a prospect is contacted.",
        benefit_basis="hypothesis",
        required_tools=["Shared inbox"],
        dependencies=[],
        risks=["Owner capacity could become the next bottleneck."],
        effort=2,
        requires_approval=False,
        automation_opportunity=False,
        success_measure="Median wait from form submission to first reply, tracked weekly.",
    )
    values.update(overrides)
    return ImprovementPayload(**values)


def finding_payload(evidence_id, diagnostic_id=None, **overrides):
    values = dict(
        category="slow_handoff",
        problem="Inbound leads wait for a manual review before anyone books a call.",
        step_name="Qualify inbound lead",
        business_impact="Qualified prospects wait and may choose a competitor.",
        affected_stakeholders=["Founder", "Prospect"],
        root_cause_hypothesis="The review queue has no named owner.",
        confidence=1.0,
        evidence_limitations="Only public website evidence was collected.",
        validation_method="Compare submission-to-reply time before and after assigning an owner.",
        dependencies=["Shared inbox"],
        impact=5,
        urgency=5,
        frequency_scale=5,
        effort=5,
        time_to_validate_days=14,
        evidence_ids=[evidence_id],
        diagnostic_finding_id=diagnostic_id or "",
        improvements=[improvement()],
    )
    values.update(overrides)
    return FindingPayload(**values)


def workflow_payload(evidence_id, diagnostic_id=None, **overrides):
    values = dict(
        name="Inbound lead qualification",
        category="lead_capture_qualification",
        objective="Turn inbound interest into a booked call.",
        trigger="A prospect submits the website form.",
        expected_outcome="A qualified prospect books a call.",
        status="supported",
        confidence=0.9,
        rationale="Mapped from the published contact flow.",
        evidence_ids=[evidence_id],
        steps=[step(evidence_ids=[evidence_id])],
        findings=[finding_payload(evidence_id, diagnostic_id)],
    )
    values.update(overrides)
    return WorkflowPayload(**values)


def generate(db, company, payload, *, force=False, extra=None):
    with patch(
        "app.workflows.engine.generate_structured",
        side_effect=[_result(payload), *(extra or [])],
    ) as mocked:
        result = generate_workflow_audit(db, company.id, force=force)
    return result, mocked


def _audit_rows(db):
    return db.execute(select(WorkflowAudit)).scalars().all()


def test_generation_persists_audit_workflows_steps_findings_and_improvements(db):
    company = make_company(db)
    evidence, diagnostic = stage_inputs(db, company)

    result, _ = generate(
        db, company, WorkflowAuditPayload(summary="Lead handling is manual.", workflows=[workflow_payload(evidence.id, diagnostic.id)])
    )

    assert result.status == "completed"
    assert result.supported_workflows == 1
    assert result.findings == 1
    assert result.improvements == 1
    audit = _audit_rows(db)[0]
    assert audit.summary == "Lead handling is manual."
    assert audit.model == "test-model"
    workflows = db.execute(select(Workflow)).scalars().all()
    assert len(workflows) == 9  # every category has an explicit status
    mapped = next(item for item in workflows if item.category == "lead_capture_qualification")
    assert mapped.status == "supported"
    assert mapped.evidence_ids == [evidence.id]
    steps = db.execute(select(WorkflowStep)).scalars().all()
    assert len(steps) == 1
    assert steps[0].sequence == 1
    assert steps[0].is_inferred is False
    finding = db.execute(select(WorkflowFinding)).scalars().one()
    assert finding.diagnostic_finding_id == diagnostic.id
    assert finding.priority_score > 0
    assert finding.priority_breakdown["calibration"]["sources"]["confidence"] == "evidence-weighted"
    assert finding.confidence < 1.0
    assert finding.frequency_scale == 2  # no evidenced volume
    improvements = db.execute(select(WorkflowImprovement)).scalars().all()
    assert len(improvements) == 1
    assert improvements[0].benefit_basis == "hypothesis"


def test_supported_workflow_without_evidence_is_downgraded_and_steps_inferred(db):
    company = make_company(db)
    evidence, _diagnostic = stage_inputs(db, company)
    item = workflow_payload(evidence.id, status="supported", evidence_ids=[], steps=[step(evidence_ids=[])], findings=[])

    generate(db, company, WorkflowAuditPayload(workflows=[item]))

    workflow = db.execute(select(Workflow).where(Workflow.category == "lead_capture_qualification")).scalars().one()
    assert workflow.status == "inferred"
    assert "inferred" in workflow.rationale.lower()
    mapped_step = db.execute(select(WorkflowStep)).scalars().one()
    assert mapped_step.is_inferred is True


def test_workflow_without_steps_is_insufficient_evidence(db):
    company = make_company(db)
    evidence, _ = stage_inputs(db, company)
    empty = workflow_payload(evidence.id, steps=[], findings=[])
    mapped = workflow_payload(
        evidence.id,
        category="sales_pipeline",
        name="Pipeline review",
        findings=[],
    )

    generate(db, company, WorkflowAuditPayload(workflows=[empty, mapped]))

    workflow = db.execute(select(Workflow).where(Workflow.category == "lead_capture_qualification")).scalars().one()
    assert workflow.status == "insufficient_evidence"
    assert "No step" in workflow.rationale


def test_invalid_diagnostic_reference_is_not_persisted_as_a_link(db):
    company = make_company(db)
    evidence, _ = stage_inputs(db, company)
    item = workflow_payload(evidence.id, diagnostic_id="not-a-real-finding")

    generate(db, company, WorkflowAuditPayload(workflows=[item]))

    finding = db.execute(select(WorkflowFinding)).scalars().one()
    assert finding.diagnostic_finding_id is None


def test_unsupported_finding_is_rejected_while_valid_finding_persists(db):
    company = make_company(db)
    evidence, _ = stage_inputs(db, company)
    bad = finding_payload(
        evidence.id,
        problem="This saves 40 hours every week.",
        improvements=[improvement()],
    )
    good = finding_payload(evidence.id, problem="A second, grounded bottleneck.")
    item = workflow_payload(evidence.id, findings=[bad, good])

    result, _ = generate(db, company, WorkflowAuditPayload(workflows=[item]))

    assert result.status == "partially_completed"
    assert any(rejection["kind"] == "finding" for rejection in result.rejected)
    findings = db.execute(select(WorkflowFinding)).scalars().all()
    assert len(findings) == 1
    assert findings[0].problem == "A second, grounded bottleneck."


def test_measured_benefit_without_a_number_is_downgraded_to_hypothesis(db):
    company = make_company(db)
    evidence, _ = stage_inputs(db, company)
    item = workflow_payload(
        evidence.id,
        findings=[
            finding_payload(
                evidence.id,
                improvements=[improvement(expected_benefit="Faster replies", benefit_basis="measured")],
            )
        ],
    )

    generate(db, company, WorkflowAuditPayload(workflows=[item]))

    stored = db.execute(select(WorkflowImprovement)).scalars().one()
    assert stored.benefit_basis == "hypothesis"


def test_not_applicable_workflow_drops_steps_and_findings(db):
    company = make_company(db)
    evidence, _ = stage_inputs(db, company)
    irrelevant = workflow_payload(
        evidence.id,
        category="marketing_operations",
        name="Marketing operations",
        status="not_applicable",
        steps=[step(evidence_ids=[evidence.id])],
        findings=[finding_payload(evidence.id)],
    )
    mapped = workflow_payload(evidence.id, category="sales_pipeline", name="Pipeline review", findings=[])

    generate(db, company, WorkflowAuditPayload(workflows=[irrelevant, mapped]))

    workflow = db.execute(select(Workflow).where(Workflow.category == "marketing_operations")).scalars().one()
    assert workflow.status == "not_applicable"
    assert db.execute(select(WorkflowStep).where(WorkflowStep.workflow_id == workflow.id)).scalars().all() == []
    assert db.execute(select(WorkflowFinding).where(WorkflowFinding.workflow_id == workflow.id)).scalars().all() == []


def test_repeated_generation_reuses_the_same_audit_without_an_ai_call(db):
    company = make_company(db)
    evidence, _ = stage_inputs(db, company)
    first, _ = generate(db, company, WorkflowAuditPayload(workflows=[workflow_payload(evidence.id)]))

    with patch("app.workflows.engine.generate_structured") as mocked:
        second = generate_workflow_audit(db, company.id)

    assert second.reused is True
    assert second.audit.id == first.audit.id
    assert mocked.call_count == 0
    assert len(_audit_rows(db)) == 1


def test_force_generation_preserves_the_previous_audit(db):
    company = make_company(db)
    evidence, _ = stage_inputs(db, company)
    first, _ = generate(db, company, WorkflowAuditPayload(workflows=[workflow_payload(evidence.id)]))
    second, _ = generate(db, company, WorkflowAuditPayload(workflows=[workflow_payload(evidence.id)]), force=True)

    assert second.audit.id != first.audit.id
    assert len(_audit_rows(db)) == 2
    old = db.execute(select(WorkflowAudit).where(WorkflowAudit.id == first.audit.id)).scalars().one()
    assert old.summary == first.audit.summary


def test_generation_is_isolated_by_company(db):
    company = make_company(db)
    other = make_company(db, name="Other")
    evidence, _ = stage_inputs(db, company)

    generate(db, company, WorkflowAuditPayload(workflows=[workflow_payload(evidence.id)]))

    assert db.execute(select(WorkflowAudit).where(WorkflowAudit.company_id == company.id)).scalars().all()
    assert db.execute(select(WorkflowAudit).where(WorkflowAudit.company_id == other.id)).scalars().all() == []


def test_no_evidence_is_a_domain_error(db):
    company = make_company(db)
    with pytest.raises(DomainValidationError, match="website research"):
        generate_workflow_audit(db, company.id)


def test_no_mapped_workflow_raises_and_persists_nothing(db):
    company = make_company(db)
    evidence, _ = stage_inputs(db, company)
    item = workflow_payload(
        evidence.id,
        status="not_applicable",
        steps=[],
        findings=[],
    )

    with pytest.raises(AIError, match="no workflow"):
        generate(db, company, WorkflowAuditPayload(workflows=[item]))

    assert _audit_rows(db) == []


def test_unsupported_workflow_narrative_is_repaired(db):
    company = make_company(db)
    evidence, _ = stage_inputs(db, company)
    item = workflow_payload(evidence.id, rationale="This reduces handling time by 60%.")
    repaired = WorkflowRepairPayload(
        name=item.name,
        objective=item.objective,
        trigger=item.trigger,
        expected_outcome=item.expected_outcome,
        rationale="Mapped from the published contact flow.",
    )

    result, mocked = generate(
        db,
        company,
        WorkflowAuditPayload(workflows=[item]),
        extra=[_result(repaired)],
    )

    workflow = db.execute(select(Workflow).where(Workflow.category == "lead_capture_qualification")).scalars().one()
    assert "60%" not in workflow.rationale
    assert workflow.rationale == "Mapped from the published contact flow."
    assert mocked.call_count == 2
    assert result.supported_workflows == 1
