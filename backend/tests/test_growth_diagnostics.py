"""Stage 2 growth diagnostics: prioritisation, dedupe, persistence, idempotency."""

from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.ai.client import AIError, StructuredResult, Usage
from app.diagnostics import generate_diagnostics
from app.diagnostics.schemas import (
    DiagnosticFindingPayload,
    DiagnosticsPayload,
    DimensionAssessmentPayload,
    SummaryRepairPayload,
)
from app.models import DiagnosticFinding
from tests.helpers import make_company


def finding(**overrides) -> DiagnosticFindingPayload:
    values = dict(
        dimension="positioning",
        problem_statement="Value proposition is unclear.",
        description="The homepage lists features without naming an audience.",
        category="potential_bottleneck",
        confidence=0.6,
        impact=4,
        urgency=3,
        effort=2,
    )
    values.update(overrides)
    return DiagnosticFindingPayload(**values)


def payload(findings) -> DiagnosticsPayload:
    return DiagnosticsPayload(
        summary="Positioning and conversion are the main constraints.",
        overall_confidence=0.65,
        findings=findings,
    )


def generate(db, company, data, *, force=False):
    result = StructuredResult(data, Usage(10, 5, "test-model"), "test-model")
    with patch("app.diagnostics.run.generate_structured", return_value=result) as mocked:
        run = generate_diagnostics(db, company.id, force=force)
    return run, mocked


def findings_for(db, run_id):
    return db.execute(
        select(DiagnosticFinding)
        .where(DiagnosticFinding.run_id == run_id)
        .order_by(DiagnosticFinding.created_at, DiagnosticFinding.id)
    ).scalars().all()


def test_prioritises_by_impact_urgency_confidence_and_effort(db):
    company = make_company(db)
    high = finding(
        dimension="conversion",
        problem_statement="Checkout friction is high.",
        impact=5,
        urgency=5,
        confidence=0.9,
        effort=1,
    )
    low = finding(
        dimension="retention",
        problem_statement="Onboarding email cadence is unknown.",
        impact=2,
        urgency=2,
        confidence=0.4,
        effort=4,
    )

    run, _ = generate(db, company, payload([low, high]))

    by_dimension = {row.dimension: row for row in findings_for(db, run.id)}
    assert (
        by_dimension["conversion"].metadata_json["priority"]
        > by_dimension["retention"].metadata_json["priority"]
    )


def test_duplicate_diagnoses_are_merged_keeping_the_stronger_one(db):
    company = make_company(db)
    first = finding(problem_statement="Value proposition is unclear.", impact=5)
    duplicate = finding(problem_statement="Value proposition is unclear!", impact=2)

    run, _ = generate(db, company, payload([first, duplicate]))

    rows = findings_for(db, run.id)
    assert len(rows) == 1
    assert rows[0].metadata_json["impact"] == 5


def test_summary_and_confidence_are_persisted(db):
    company = make_company(db)

    run, _ = generate(db, company, payload([finding()]))

    assert run.summary == "Positioning and conversion are the main constraints."
    assert run.ai_usage_json["overall_confidence"] == 0.65
    assert run.ai_usage_json["dimension_counts"] == {"positioning": 1}
    assert run.ai_usage_json["source_diversity"]["totalRecords"] == 0


def test_repeated_request_reuses_the_persisted_run(db):
    company = make_company(db)
    first, _ = generate(db, company, payload([finding()]))

    second = generate_diagnostics(db, company.id)

    assert second.id == first.id


def test_force_generates_a_new_run(db):
    company = make_company(db)
    first, _ = generate(db, company, payload([finding()]))

    second, _ = generate(db, company, payload([finding()]), force=True)

    assert second.id != first.id


def _result(data):
    return StructuredResult(data, Usage(5, 5, "test-model"), "test-model")


def _bad_finding():
    return finding(
        problem_statement="Enterprise pricing is steep.",
        description="The $60,000 annual commitment blocks seed startups.",
    )


def _good_finding():
    return finding(
        dimension="retention",
        problem_statement="Retention data is missing.",
        description="No retention evidence is recorded, so this stays unknown.",
        category="unknown_area",
    )


def test_unsupported_finding_is_repaired_and_kept(db):
    company = make_company(db)
    repaired = finding(
        problem_statement="Enterprise pricing is steep.",
        description="The published Issuing plan has a monthly subscription fee.",
    )
    with patch(
        "app.diagnostics.run.generate_structured",
        side_effect=[_result(payload([_bad_finding(), _good_finding()])), _result(repaired)],
    ):
        run = generate_diagnostics(db, company.id)

    assert len(findings_for(db, run.id)) == 2
    assert run.ai_usage_json["rejected_findings"] == []


def test_finding_is_rejected_when_repair_is_still_unsupported(db):
    company = make_company(db)
    with patch(
        "app.diagnostics.run.generate_structured",
        side_effect=[_result(payload([_bad_finding(), _good_finding()])), _result(_bad_finding())],
    ):
        run = generate_diagnostics(db, company.id)

    rows = findings_for(db, run.id)
    assert len(rows) == 1
    assert rows[0].dimension == "retention"
    assert len(run.ai_usage_json["rejected_findings"]) == 1
    assert "$60,000" in run.ai_usage_json["rejected_findings"][0]["reason"]


def test_repair_exception_drops_only_the_unsupported_finding(db):
    company = make_company(db)
    with patch(
        "app.diagnostics.run.generate_structured",
        side_effect=[_result(payload([_bad_finding(), _good_finding()])), AIError("provider down")],
    ):
        run = generate_diagnostics(db, company.id)

    assert len(findings_for(db, run.id)) == 1
    assert len(run.ai_usage_json["rejected_findings"]) == 1


def test_total_failure_when_no_finding_can_be_grounded(db):
    company = make_company(db)
    with patch(
        "app.diagnostics.run.generate_structured",
        side_effect=[_result(payload([_bad_finding()])), _result(_bad_finding())],
    ):
        with pytest.raises(AIError):
            generate_diagnostics(db, company.id)


def test_summary_is_repaired_when_unsupported(db):
    company = make_company(db)
    main = DiagnosticsPayload(summary="The company will capture 92% of the market.", findings=[_good_finding()])
    repair = SummaryRepairPayload(summary="Retention evidence is missing.")
    with patch("app.diagnostics.run.generate_structured", side_effect=[_result(main), _result(repair)]):
        run = generate_diagnostics(db, company.id)

    assert run.summary == "Retention evidence is missing."
    assert not any(item["problem_statement"] == "overall summary" for item in run.ai_usage_json["rejected_findings"])


def test_summary_falls_back_when_repair_is_still_unsupported(db):
    company = make_company(db)
    main = DiagnosticsPayload(summary="The company will capture 92% of the market.", findings=[_good_finding()])
    repair = SummaryRepairPayload(summary="It will capture 92% of the market.")
    with patch("app.diagnostics.run.generate_structured", side_effect=[_result(main), _result(repair)]):
        run = generate_diagnostics(db, company.id)

    assert "92%" not in run.summary
    assert any(item["problem_statement"] == "overall summary" for item in run.ai_usage_json["rejected_findings"])


def test_every_dimension_has_an_explicit_assessment(db):
    company = make_company(db)
    main = DiagnosticsPayload(
        summary="Conversion needs work.",
        findings=[finding(dimension="conversion")],
        dimension_assessments=[
            DimensionAssessmentPayload(
                dimension="retention", status="no_substantiated_problem", rationale="No retention problem was supported."
            ),
            DimensionAssessmentPayload(dimension="expansion", status="problem_identified", rationale="Unbacked."),
        ],
    )
    with patch("app.diagnostics.run.generate_structured", return_value=_result(main)):
        run = generate_diagnostics(db, company.id)

    assessments = {item["dimension"]: item for item in run.ai_usage_json["dimension_assessments"]}
    assert len(assessments) == 10
    assert assessments["conversion"]["status"] == "problem_identified"
    assert assessments["retention"]["status"] == "no_substantiated_problem"
    # A positive status with no supporting finding is never trusted.
    assert assessments["expansion"]["status"] == "insufficient_evidence"
    assert assessments["activation"]["status"] == "insufficient_evidence"


def test_all_ten_growth_dimensions_are_accepted(db):
    company = make_company(db)
    dimensions = [
        "icp_segments",
        "positioning",
        "acquisition",
        "conversion",
        "activation",
        "retention",
        "monetization",
        "expansion",
        "sales_gtm",
        "growth_operations",
    ]
    findings = [
        finding(
            dimension=dimension,
            problem_statement=f"Distinct problem for {dimension}.",
            description=f"Evidence-backed observation for {dimension}.",
        )
        for dimension in dimensions
    ]

    run, _ = generate(db, company, payload(findings))

    assert {row.dimension for row in findings_for(db, run.id)} == set(dimensions)
