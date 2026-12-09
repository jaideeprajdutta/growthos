"""Stage 3 strategy/experiment generation engine tests."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import select, update

from app.ai.client import AIError, StructuredResult, Usage
from app.core.exceptions import DomainValidationError
from app.models import (
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    Experiment,
    GrowthStrategy,
    IntelligenceFinding,
    IntelligenceReport,
    ResearchRun,
    StrategyVersion,
    utc_now,
)
from app.schemas.strategies import StrategyRepairPayload
from app.strategies import generate_strategies
from app.strategies.engine import (
    ExperimentDesignPayload,
    StrategiesPayload,
    StrategyPayload,
)
from tests.helpers import make_company


def _result(payload):
    return StructuredResult(payload, Usage(10, 5, "test-model"), "test-model")


def stage_inputs(db, company):
    """Minimal real Stage 1 + Stage 2 records for one company."""
    research = ResearchRun(company_id=company.id, source_url="https://example.com")
    db.add(research)
    db.commit()
    db.refresh(research)
    evidence = Evidence(
        run_id=research.id,
        company_id=company.id,
        source_url="https://example.com/pricing",
        source_type="website",
        dimension="website",
        extracted_statement="The team says onboarding takes five steps before first value.",
        supporting_excerpt="Onboarding: five steps before the first dashboard.",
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
        sections={"company_overview": "A workflow product for small teams."},
        findings_count=1,
    )
    db.add(report)
    db.flush()
    db.add(
        IntelligenceFinding(
            company_id=company.id,
            report_id=report.id,
            run_id=research.id,
            dimension="conversion",
            title="Onboarding has five steps",
            category="friction",
            description="New workspaces face five steps before first value.",
            status="published",
        )
    )
    diagnosis = DiagnosticRun(company_id=company.id, summary="Onboarding friction limits activation.")
    db.add(diagnosis)
    db.flush()
    finding = DiagnosticFinding(
        run_id=diagnosis.id,
        company_id=company.id,
        dimension="conversion",
        problem_statement="Too many steps before first value.",
        description="The onboarding flow requires five steps before the dashboard.",
        category="confirmed_issue",
        confidence=0.6,
        evidence_ids=[evidence.id],
        metadata_json={"impact": 4, "urgency": 4, "effort": 3, "priority": 2.1},
    )
    db.add(finding)
    db.commit()
    db.refresh(finding)
    return evidence, finding


def design(**overrides):
    values = dict(
        name="Collapse optional onboarding steps",
        hypothesis=(
            "If optional setup questions move after first value, more new workspaces will reach "
            "the dashboard in their initial session."
        ),
        target_segment="New trial workspaces",
        intervention="Move optional profile questions into a single post-activation step.",
        execution_method="Ship the change to half of new workspaces and compare activation cohorts.",
        primary_metric="Share of new workspaces reaching value in their initial session",
        secondary_metrics=["Time to first dashboard"],
        guardrail_metrics=["Setup completion rate", "Support contacts per new workspace"],
        baseline_context="",
        baseline_instruction="Record the primary metric before launch; do not assume a baseline.",
        target_notes="Target: a directional increase over the recorded baseline; this is a target, not a guarantee.",
        measurement_methodology=(
            "Compare activation share before and after using the recorded first-value event; "
            "report counts and share, never extrapolated revenue."
        ),
        duration_days=21,
        effort=2,
        cost=1,
        time_to_learn_days=21,
        dependencies=["First-value analytics event"],
        risks=["Less personalisation if optional answers are skipped."],
        assumptions=["The activation event is already instrumented."],
        success_criteria="Activation share improves versus the pre-change baseline on comparable cohorts.",
        failure_criteria="Activation share does not improve, or setup completion drops materially.",
        inconclusive_criteria="Cohorts are too small or the event is unreliable; extend the window and re-measure.",
        evidence_ids=[],
        reasoning="The diagnosis records five onboarding steps; moving optional steps is the narrowest testable change.",
    )
    values.update(overrides)
    return ExperimentDesignPayload(**values)


def strategy(finding, evidence, **overrides):
    values = dict(
        title="Shorten the path to first value",
        objective="Increase activation by removing optional work from early sessions.",
        target_segment="New trial workspaces",
        growth_mechanism="Move optional setup after the early value moment so the core loop starts sooner.",
        growth_lever="conversion",
        supporting_diagnosis="The latest diagnosis records five steps before the dashboard.",
        diagnostic_finding_id=finding.id,
        assumptions=["The activation event is instrumented."],
        dependencies=["Product analytics"],
        risks=["Less personalisation if optional answers are skipped."],
        expected_impact="Higher activation share; validate with the experiment's primary metric, not a projection.",
        impact=4,
        confidence=0.6,
        urgency=4,
        effort=2,
        cost=2,
        time_to_learn_days=14,
        evidence_ids=[evidence.id],
        experiments=[design(evidence_ids=[evidence.id])],
    )
    values.update(overrides)
    return StrategyPayload(**values)


def generate(db, company, payload, *, force=False, extra=None):
    result = _result(payload)
    side_effect = [result, *(extra or [])]
    with patch("app.strategies.engine.generate_structured", side_effect=side_effect) as mocked:
        outcome = generate_strategies(db, company.id, force=force)
    return outcome, mocked


def _age_strategies(db):
    db.execute(
        update(GrowthStrategy).values(updated_at=utc_now() - timedelta(minutes=10))
    )
    db.commit()


def test_generation_persists_strategy_and_designed_experiment(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)

    outcome, _ = generate(db, company, StrategiesPayload(strategies=[strategy(finding, evidence)]))

    assert outcome.created == 1
    assert outcome.experiments_created == 1
    stored = db.execute(select(GrowthStrategy)).scalars().one()
    assert stored.title == "Shorten the path to first value"
    assert stored.diagnostic_finding_id == finding.id
    assert stored.priority_score > 0
    assert stored.priority_breakdown["formula"]
    assert evidence.id in stored.evidence_ids
    experiment = db.execute(select(Experiment)).scalars().one()
    assert experiment.strategy_id == stored.id
    assert experiment.source == "ai"
    assert experiment.generation_key
    assert experiment.design_json["primaryMetric"]
    assert experiment.design_json["successCriteria"]
    assert experiment.priority_score is not None
    assert evidence.id in experiment.design_json["evidenceIds"]


def test_invalid_diagnosis_reference_is_rejected_while_valid_strategy_persists(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    invalid = strategy(finding, evidence, title="Disconnected idea", diagnostic_finding_id="not-a-finding")
    valid = strategy(finding, evidence, title="Connected idea")

    outcome, _ = generate(db, company, StrategiesPayload(strategies=[invalid, valid]))

    assert outcome.created == 1
    assert [item["kind"] for item in outcome.rejected] == ["strategy"]
    assert "diagnostic finding" in outcome.rejected[0]["reason"]
    assert [item.title for item in db.execute(select(GrowthStrategy)).scalars().all()] == ["Connected idea"]


def test_duplicate_titles_in_one_payload_are_skipped(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    payload = StrategiesPayload(
        strategies=[
            strategy(finding, evidence),
            strategy(finding, evidence, objective="A reworded duplicate."),
        ]
    )

    outcome, _ = generate(db, company, payload)

    assert outcome.created == 1
    assert outcome.skipped == 1
    assert db.execute(select(GrowthStrategy)).scalars().all().__len__() == 1


def test_titles_differing_only_by_case_and_punctuation_are_duplicates(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    payload = StrategiesPayload(
        strategies=[
            strategy(finding, evidence, title="Launch the Beta!"),
            strategy(finding, evidence, title="launch the beta"),
        ]
    )

    outcome, _ = generate(db, company, payload)

    assert outcome.created == 1
    assert outcome.skipped == 1
    assert len(db.execute(select(GrowthStrategy)).scalars().all()) == 1


def test_repeated_generation_reuses_without_duplicates(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    generate(db, company, StrategiesPayload(strategies=[strategy(finding, evidence)]))
    _age_strategies(db)

    with patch(
        "app.strategies.engine.generate_structured",
        return_value=_result(StrategiesPayload(strategies=[strategy(finding, evidence)])),
    ) as mocked:
        outcome = generate_strategies(db, company.id)

    assert outcome.status == "reused"
    assert outcome.created == 0
    assert mocked.call_count == 1  # one AI call, then every item was skipped
    assert len(db.execute(select(GrowthStrategy)).scalars().all()) == 1
    assert len(db.execute(select(Experiment)).scalars().all()) == 1


def test_force_regeneration_snapshots_history_and_updates_in_place(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    generate(db, company, StrategiesPayload(strategies=[strategy(finding, evidence)]))
    _age_strategies(db)

    changed = strategy(finding, evidence, objective="A sharper objective after new evidence.")
    outcome, _ = generate(db, company, StrategiesPayload(strategies=[changed]), force=True)

    assert outcome.created == 0
    assert outcome.updated == 1
    assert outcome.experiments_updated == 1
    stored = db.execute(select(GrowthStrategy)).scalars().one()
    assert stored.version == 2
    assert stored.objective == "A sharper objective after new evidence."
    versions = db.execute(select(StrategyVersion)).scalars().all()
    assert len(versions) == 1
    assert versions[0].snapshot["objective"] == "Increase activation by removing optional work from early sessions."
    assert len(db.execute(select(Experiment)).scalars().all()) == 1


def test_force_regeneration_preserves_a_running_experiment(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    generate(db, company, StrategiesPayload(strategies=[strategy(finding, evidence)]))
    _age_strategies(db)
    experiment = db.execute(select(Experiment)).scalars().one()
    experiment.status = "running"
    original_hypothesis = experiment.hypothesis
    db.commit()

    changed = strategy(finding, evidence, objective="Regenerated objective.")
    changed.experiments[0].execution_method = "A different execution plan for the same hypothesis."
    outcome, _ = generate(db, company, StrategiesPayload(strategies=[changed]), force=True)

    assert outcome.updated == 1
    assert outcome.experiments_created == 0
    assert outcome.experiments_updated == 0
    assert any("already running" in item["reason"] for item in outcome.rejected)
    refreshed = db.execute(select(Experiment)).scalars().one()
    assert refreshed.hypothesis == original_hypothesis


def test_missing_diagnosis_is_a_domain_error(db):
    company = make_company(db)
    with pytest.raises(DomainValidationError, match="growth diagnosis"):
        generate_strategies(db, company.id)


def test_unsupported_strategy_is_repaired(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    bad = strategy(
        finding,
        evidence,
        objective="This will raise activation by 40%.",
    )
    repaired = StrategyRepairPayload(
        title=bad.title,
        objective="Increase activation by shortening the path to first value.",
        target_segment=bad.target_segment,
        growth_mechanism=bad.growth_mechanism,
        supporting_diagnosis=bad.supporting_diagnosis,
        expected_impact="Higher activation share, validated by the experiment.",
        assumptions=bad.assumptions,
        dependencies=bad.dependencies,
        risks=bad.risks,
    )

    outcome, mocked = generate(
        db,
        company,
        StrategiesPayload(strategies=[bad]),
        extra=[_result(repaired)],
    )

    assert outcome.created == 1
    assert mocked.call_count == 2
    stored = db.execute(select(GrowthStrategy)).scalars().one()
    assert "40%" not in stored.objective
    assert stored.objective == "Increase activation by shortening the path to first value."


def test_unrepaired_unsupported_strategy_is_rejected_without_persistence(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    bad = strategy(finding, evidence, objective="This will raise activation by 40%.")
    bad_repair = StrategyRepairPayload(
        title=bad.title,
        objective="This will raise activation by 40%.",
        target_segment=bad.target_segment,
        growth_mechanism=bad.growth_mechanism,
        supporting_diagnosis=bad.supporting_diagnosis,
        expected_impact="",
    )

    with pytest.raises(AIError, match="no grounded strategies"):
        generate(db, company, StrategiesPayload(strategies=[bad]), extra=[_result(bad_repair)])

    assert db.execute(select(GrowthStrategy)).scalars().all() == []
    assert db.execute(select(Experiment)).scalars().all() == []


def test_unsupported_experiment_is_repaired(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    bad_design = design(
        hypothesis="If billing moves after activation, 50% more trial workspaces will convert.",
        evidence_ids=[evidence.id],
    )
    repaired_design = design(evidence_ids=[evidence.id])
    payload = StrategiesPayload(strategies=[strategy(finding, evidence, experiments=[bad_design])])

    outcome, mocked = generate(
        db,
        company,
        payload,
        extra=[_result(repaired_design)],
    )

    assert outcome.experiments_created == 1
    assert outcome.rejected == []
    assert mocked.call_count == 2
    experiment = db.execute(select(Experiment)).scalars().one()
    assert "50%" not in experiment.hypothesis


def test_qualitative_baseline_is_guidance_not_a_baseline_value(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    qualitative = design(
        baseline_context="The pricing page lists one flat monthly plan.",
        baseline_instruction="Measure the current conversion rate before launch.",
        evidence_ids=[evidence.id],
    )
    payload = StrategiesPayload(strategies=[strategy(finding, evidence, experiments=[qualitative])])

    outcome, _ = generate(db, company, payload)

    assert outcome.experiments_created == 1
    experiment = db.execute(select(Experiment)).scalars().one()
    assert experiment.baseline == ""
    assert experiment.design_json["baselineGuidance"] == "Measure the current conversion rate before launch."
    assert experiment.design_json["baselineContext"] == "The pricing page lists one flat monthly plan."


def _evidence_with_statement(db, company, statement):
    research = ResearchRun(company_id=company.id, source_url="https://example.com/more")
    db.add(research)
    db.flush()
    row = Evidence(
        run_id=research.id,
        company_id=company.id,
        source_url="https://example.com/pricing-2",
        source_type="website",
        dimension="website",
        extracted_statement=statement,
        classification="observed",
        verification_status="unverified",
        collected_at=utc_now(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_numeric_baseline_is_stored_only_when_cited_evidence_states_it(db):
    company = make_company(db)
    _evidence, finding = stage_inputs(db, company)
    measured = _evidence_with_statement(db, company, "The trial-to-paid conversion rate is 12%.")
    accepted = design(
        primary_metric="Trial-to-paid conversion rate",
        baseline_metric="Trial-to-paid conversion rate",
        baseline_value="12%",
        baseline_evidence_id=measured.id,
        baseline_context="Recorded on the pricing page.",
        evidence_ids=[measured.id],
    )
    payload = StrategiesPayload(strategies=[strategy(finding, measured, experiments=[accepted])])

    outcome, _ = generate(db, company, payload)

    assert outcome.experiments_created == 1
    experiment = db.execute(select(Experiment)).scalars().one()
    assert "12%" in experiment.baseline
    assert experiment.design_json["baselineValue"] == "12%"
    assert experiment.design_json["baselineEvidenceId"] == measured.id


def test_market_fact_is_never_stored_as_a_measured_baseline(db):
    company = make_company(db)
    _evidence, finding = stage_inputs(db, company)
    market = _evidence_with_statement(db, company, "opencommerce covers 5,000+ online stores.")
    misleading = design(
        primary_metric="Partner checkout integration completion velocity",
        baseline_metric="Online stores covered",
        baseline_value="5,000+ stores",
        baseline_evidence_id=market.id,
        evidence_ids=[market.id],
    )
    payload = StrategiesPayload(strategies=[strategy(finding, market, experiments=[misleading])])

    outcome, _ = generate(db, company, payload)

    assert outcome.experiments_created == 1
    experiment = db.execute(select(Experiment)).scalars().one()
    assert experiment.baseline == ""
    assert "discarded" in experiment.design_json["baselineContext"]
    assert "does not match" in experiment.design_json["baselineRejected"]


def test_baseline_number_must_come_from_its_cited_evidence(db):
    company = make_company(db)
    _evidence, finding = stage_inputs(db, company)
    measured = _evidence_with_statement(db, company, "The trial-to-paid conversion rate is 12%.")
    wrong = design(
        primary_metric="Trial-to-paid conversion rate",
        baseline_metric="Trial-to-paid conversion rate",
        baseline_value="40%",
        baseline_evidence_id=measured.id,
        evidence_ids=[measured.id],
    )
    payload = StrategiesPayload(strategies=[strategy(finding, measured, experiments=[wrong])])

    generate(db, company, payload)

    experiment = db.execute(select(Experiment)).scalars().one()
    assert experiment.baseline == ""
    assert "does not state" in experiment.design_json["baselineRejected"]


def test_model_max_inputs_are_calibrated_from_the_diagnosis(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    overconfident = strategy(
        finding,
        evidence,
        impact=5,
        urgency=5,
        effort=5,
        cost=5,
        confidence=1.0,
    )

    generate(db, company, StrategiesPayload(strategies=[overconfident]))

    stored = db.execute(select(GrowthStrategy)).scalars().one()
    # Stage 2 metadata wins over the model's maxima.
    assert (stored.impact, stored.urgency, stored.effort) == (4, 4, 3)
    # Ordinal cost from effort (3) + one dependency -> ceil(4/2) = 2.
    assert stored.cost == 2
    # Evidence-weighted: 0.60 diagnosis + 0.05 confirmed issue (single
    # company-published record adds no independent-domain bonus).
    assert stored.confidence == 0.65
    calibration = stored.priority_breakdown["calibration"]
    assert calibration["modelInputs"] == {
        "impact": 5,
        "urgency": 5,
        "effort": 5,
        "cost": 5,
        "confidence": 1.0,
    }
    assert calibration["sources"]["confidence"] == "evidence-weighted"


def test_partial_experiment_failure_keeps_the_strategy_and_valid_experiment(db):
    company = make_company(db)
    evidence, finding = stage_inputs(db, company)
    invalid = design(
        name="Vague test",
        hypothesis="Improve onboarding.",  # too short / vague
        evidence_ids=[evidence.id],
    )
    payload = StrategiesPayload(
        strategies=[strategy(finding, evidence, experiments=[invalid, design(evidence_ids=[evidence.id])])]
    )

    outcome, _ = generate(db, company, payload)

    assert outcome.created == 1
    assert outcome.experiments_created == 1
    assert any(item["kind"] == "experiment" for item in outcome.rejected)
    assert len(db.execute(select(Experiment)).scalars().all()) == 1


def test_generation_is_isolated_by_company(db):
    company = make_company(db)
    other = make_company(db, name="Other")
    evidence, finding = stage_inputs(db, company)

    generate(db, company, StrategiesPayload(strategies=[strategy(finding, evidence)]))

    assert len(db.execute(select(GrowthStrategy).where(GrowthStrategy.company_id == company.id)).scalars().all()) == 1
    assert db.execute(select(GrowthStrategy).where(GrowthStrategy.company_id == other.id)).scalars().all() == []
