"""Run-scoped intelligence reports: citations, limits, failures, idempotency."""

import pytest
from sqlalchemy import select

from app.ai.client import AIError, Usage
from app.models import Evidence, IntelligenceFinding, IntelligenceReport, ResearchRun
from app.research.report import (
    MAX_EVIDENCE_RECORDS,
    REPORT_AI_TIMEOUT_SECONDS,
    ReportGenerationError,
    ReportValidationError,
    SECTION_NAMES,
    WITHHELD_SECTION_TEXT,
    build_prompt,
    collect_evidence,
    generate_run_report,
)
from tests.helpers import make_company


class FakeAIClient:
    provider = "fake"

    def __init__(self, payload):
        self.payload = payload
        self.calls = 0
        self.timeouts: list[float] = []

    def generate_json(self, schema, prompt, system_prompt=None, timeout=60.0):
        self.calls += 1
        self.timeouts.append(timeout)
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload, Usage(input_tokens=10, output_tokens=20, model="fake-model")


def draft(evidence_ids, *, findings=None, sections=None):
    return {
        "executive_summary": "Acme sells launch software.",
        "sections": {name: "Covered by evidence." for name in SECTION_NAMES} if sections is None else sections,
        "findings": findings
        if findings is not None
        else [
            {
                "title": "Launch focus",
                "kind": "fact",
                "description": "Acme sells launch software.",
                "evidence_ids": evidence_ids,
                "confidence": 0.7,
            }
        ],
        "confidence": 0.6,
        "evidence_limitations": ["Only the company site was researched."],
    }


def make_run_with_evidence(db, count=2):
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://acme.test/", status="completed")
    db.add(run)
    db.flush()
    rows = []
    for index in range(count):
        row = Evidence(
            run_id=run.id,
            company_id=company.id,
            source_url=f"https://acme.test/page-{index}",
            source_type="website",
            dimension="website",
            extracted_statement=f"Acme statement {index}",
            supporting_excerpt="Acme excerpt " * 20,
        )
        db.add(row)
        rows.append(row)
    db.commit()
    return company, run, rows


def reports_for(db, run_id):
    return db.execute(select(IntelligenceReport).where(IntelligenceReport.run_id == run_id)).scalars().all()


def add_evidence(db, run, url, statement, *, excerpt="Acme excerpt " * 20, reliability=None):
    row = Evidence(
        run_id=run.id,
        company_id=run.company_id,
        source_url=url,
        source_type="website",
        dimension="website",
        extracted_statement=statement,
        supporting_excerpt=excerpt,
        reliability_json=reliability or {},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_unsupported_led_by_is_repaired_not_rejected(db):
    _company, run, _rows = make_run_with_evidence(db)
    funding = add_evidence(db, run, "https://acme.test/blog", "We raised an $8M seed round from Peak XV.")
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["company_overview"] = "The $8M round was led by Peak XV."
    client = FakeAIClient(draft([funding.id], sections=sections))

    report = generate_run_report(db, run, client=client, retries=1)

    assert report.sections["company_overview"] == "The $8M round was from Peak XV."
    assert any(
        "Reworded unsupported 'led by'" in item for item in report.ai_usage_json["evidence_limitations"]
    )


def test_led_by_is_kept_when_the_evidence_states_it(db):
    _company, run, _rows = make_run_with_evidence(db)
    funding = add_evidence(db, run, "https://acme.test/blog", "The round was led by Peak XV.")
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["company_overview"] = "The round was led by Peak XV."
    client = FakeAIClient(draft([funding.id], sections=sections))

    report = generate_run_report(db, run, client=client, retries=1)

    assert "led by" in report.sections["company_overview"]


def test_typical_run_evidence_fits_the_context_budget(db):
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://acme.test/", status="completed")
    db.add(run)
    db.commit()
    db.refresh(run)
    for index in range(28):
        add_evidence(
            db,
            run,
            f"https://acme.test/page-{index}",
            f"Statement {index} " + "x" * 80,
            excerpt="y" * 400,
            reliability={"category": "product"},
        )

    rows, truncated = collect_evidence(db, run)

    assert len(rows) == 28  # a full pilot run is no longer cut off
    assert truncated is False


def test_report_generation_uses_the_long_background_timeout(db):
    _company, run, rows = make_run_with_evidence(db)
    client = FakeAIClient(draft([rows[0].id]))

    generate_run_report(db, run, client=client, retries=1)

    assert client.timeouts == [REPORT_AI_TIMEOUT_SECONDS]


def test_single_domain_evidence_caps_confidence(db):
    _company, run, rows = make_run_with_evidence(db)
    finding = {
        "title": "Single-source fact",
        "kind": "fact",
        "description": "Acme sells software.",
        "evidence_ids": [rows[0].id],
        "confidence": 0.95,
    }
    payload = draft([rows[0].id], findings=[finding])
    payload["confidence"] = 0.95
    client = FakeAIClient(payload)

    report = generate_run_report(db, run, client=client, retries=1)

    stored = db.execute(
        select(IntelligenceFinding).where(IntelligenceFinding.report_id == report.id)
    ).scalars().one()
    assert stored.confidence == 0.7
    assert report.ai_usage_json["confidence"] == 0.6
    assert any("single source domain" in item for item in report.ai_usage_json["evidence_limitations"])


def test_unsupported_numeric_claim_in_a_section_is_withheld(db):
    _company, run, rows = make_run_with_evidence(db)
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["market_context"] = "The total market is worth $92 billion."
    client = FakeAIClient(draft([rows[0].id], sections=sections))

    report = generate_run_report(db, run, client=client, retries=1)

    assert report.sections["market_context"] == WITHHELD_SECTION_TEXT
    assert report.ai_usage_json["partial"] is True
    audit = report.ai_usage_json["grounding"]
    assert audit["withheldSections"] == ["market_context"]
    assert audit["claimFingerprints"] == [
        {"scope": "section:market_context", "claimClass": "numeric", "numericTokens": ["9e+01|b"]}
    ]
    assert "$92" not in str(report.sections)


def test_report_with_no_grounded_content_is_rejected(db):
    _company, run, rows = make_run_with_evidence(db)
    sections = {name: "The total market is worth $92 billion." for name in SECTION_NAMES}
    bad_finding = [
        {
            "title": "Invented market",
            "kind": "fact",
            "description": "The total market is worth $92 billion.",
            "evidence_ids": [rows[0].id],
            "confidence": 0.7,
        }
    ]
    client = FakeAIClient(
        draft(
            [rows[0].id],
            findings=bad_finding,
            sections=sections,
        )
    )
    client.payload["executive_summary"] = "The total market is worth $92 billion."

    with pytest.raises(ReportValidationError, match="no section or finding"):
        generate_run_report(db, run, client=client, retries=1)
    assert reports_for(db, run.id) == []


def test_unsupported_pricing_is_withheld_instead_of_failing_the_run_report(db):
    _company, run, rows = make_run_with_evidence(db, count=1)
    rows[0].extracted_statement = "Growth costs $299 per month."
    db.commit()
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["business_model"] = (
        "Sherpa publishes Pro at $49 per month and Growth at $299 per month."
    )
    client = FakeAIClient(draft([rows[0].id], sections=sections))

    report = generate_run_report(db, run, client=client, retries=1)

    assert report.id
    assert report.sections["business_model"] == WITHHELD_SECTION_TEXT
    assert "$49" not in str(report.sections)
    assert report.ai_usage_json["partial"] is True
    audit = report.ai_usage_json["grounding"]
    assert audit["withheldSections"] == ["business_model"]
    assert audit["claimFingerprints"][0]["numericTokens"] == ["5e+01|mo"]


def test_finding_with_unknown_evidence_is_dropped_but_report_persists(db):
    _company, run, rows = make_run_with_evidence(db)
    findings = [
        {
            "title": "Launch focus",
            "kind": "fact",
            "description": "Acme sells launch software.",
            "evidence_ids": [rows[0].id],
            "confidence": 0.7,
        },
        {
            "title": "Hallucinated source",
            "kind": "hypothesis",
            "description": "Acme has a secret product.",
            "evidence_ids": ["00000000-0000-0000-0000-000000000000"],
            "confidence": 0.4,
        },
    ]
    client = FakeAIClient(draft([rows[0].id], findings=findings))

    report = generate_run_report(db, run, client=client, retries=1)

    assert report.id
    assert report.findings_count == 1
    limitations = report.ai_usage_json["evidence_limitations"]
    assert any("unknown evidence" in limitation for limitation in limitations)
    assert "Hallucinated source" not in str(report.sections)


def test_report_is_rejected_when_every_finding_cites_unknown_evidence(db):
    _company, run, _rows = make_run_with_evidence(db)
    findings = [
        {
            "title": "Hallucinated source",
            "kind": "fact",
            "description": "Acme has a secret product.",
            "evidence_ids": ["00000000-0000-0000-0000-000000000000"],
            "confidence": 0.4,
        }
    ]
    client = FakeAIClient(draft([], findings=findings))

    with pytest.raises(ReportValidationError, match="unknown evidence"):
        generate_run_report(db, run, client=client, retries=1)
    assert reports_for(db, run.id) == []


def test_evidence_meta_statement_in_a_section_is_not_rejected(db):
    """Regression: 'the only evidence supplied is...' describes the evidence corpus."""
    _company, run, rows = make_run_with_evidence(db, count=1)
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["market_context"] = "The only evidence supplied is a self-published company statement."
    client = FakeAIClient(draft([rows[0].id], sections=sections))

    report = generate_run_report(db, run, client=client, retries=1)

    assert report.id
    assert report.sections["market_context"] == "The only evidence supplied is a self-published company statement."


def test_company_uniqueness_claim_is_withheld(db):
    _company, run, rows = make_run_with_evidence(db, count=1)
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["market_context"] = "Acme is the only provider of launch software."
    client = FakeAIClient(draft([rows[0].id], sections=sections))

    report = generate_run_report(db, run, client=client, retries=1)

    assert report.sections["market_context"] == WITHHELD_SECTION_TEXT
    assert report.ai_usage_json["partial"] is True


def test_fact_backed_only_by_image_interpretation_is_rejected(db):
    _company, run, _rows = make_run_with_evidence(db)
    image_evidence = add_evidence(
        db,
        run,
        "https://acme.test/deck.pdf",
        "Pricing table with three tiers.",
        reliability={"imageAnalysis": [{"page": 1, "imageIndex": 1, "confidence": 0.5}]},
    )
    finding = {
        "title": "Chart fact",
        "kind": "fact",
        "description": "Revenue tripled according to the chart.",
        "evidence_ids": [image_evidence.id],
        "confidence": 0.6,
    }
    client = FakeAIClient(draft([image_evidence.id], findings=[finding]))

    with pytest.raises(ReportValidationError, match="image-derived"):
        generate_run_report(db, run, client=client, retries=1)


def test_collect_evidence_ranks_pricing_above_legal(db):
    _company, run, _rows = make_run_with_evidence(db, count=0)
    add_evidence(db, run, "https://acme.test/terms", "Terms of use.", reliability={"category": "legal"})
    add_evidence(db, run, "https://acme.test/pricing", "Plans and pricing.", reliability={"category": "pricing"})

    rows, _truncated = collect_evidence(db, run)

    assert rows[0].source_url == "https://acme.test/pricing"


def test_prompt_states_source_diversity_and_independence(db):
    company, run, rows = make_run_with_evidence(db)

    prompt = build_prompt(company, run, rows, False)

    assert "Source domains: acme.test" in prompt
    assert "ALL evidence is self-published" in prompt
    assert "company-published" in prompt


def test_registered_office_is_repaired_to_headquarters_claim(db):
    _company, run, rows = make_run_with_evidence(db)
    add_evidence(
        db,
        run,
        "https://acme.test/terms",
        "Agentcard Corporation, registered office at 131 Continental Dr, Suite 305, Newark, DE.",
    )
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["company_overview"] = "Agentcard is headquartered in Newark, Delaware."
    client = FakeAIClient(draft([rows[0].id], sections=sections))

    report = generate_run_report(db, run, client=client, retries=1)

    assert "headquartered" not in report.sections["company_overview"].lower()
    assert "registered office" in report.sections["company_overview"].lower()
    assert any(
        "registered office" in item for item in report.ai_usage_json["evidence_limitations"]
    )


def test_lead_investor_wording_is_repaired_when_unsupported(db):
    _company, run, _rows = make_run_with_evidence(db)
    funding = add_evidence(
        db,
        run,
        "https://acme.test/blog",
        "We raised an $8M seed round from Peak XV, Fin Capital and Y Combinator.",
    )
    payload = draft([funding.id])
    payload["findings"][0]["title"] = "Funding"
    payload["findings"][0]["description"] = "The $8M round was led by Peak XV."
    client = FakeAIClient(payload)

    report = generate_run_report(db, run, client=client, retries=1)

    stored = db.execute(
        select(IntelligenceFinding).where(IntelligenceFinding.report_id == report.id)
    ).scalars().one()
    assert "led by" not in (stored.description or "")
    assert "from Peak XV" in (stored.description or "")
    assert any("Reworded unsupported 'led by'" in item for item in report.ai_usage_json["evidence_limitations"])


def test_role_contradiction_is_rejected(db):
    _company, run, _rows = make_run_with_evidence(db)
    add_evidence(db, run, "https://acme.test/about", "Dharmesh Shah CTO HubSpot.")
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["strengths_and_weaknesses"] = "HubSpot CEO Dharmesh Shah is an investor."
    client = FakeAIClient(draft([_rows[0].id], sections=sections))

    with pytest.raises(ReportValidationError, match="described as CEO"):
        generate_run_report(db, run, client=client, retries=1)


def test_missing_pricing_component_is_recorded_as_a_limitation(db):
    _company, run, _rows = make_run_with_evidence(db)
    pricing = add_evidence(
        db, run, "https://acme.test/pricing", "Issuing is $5,000 / month with a 1% revenue share."
    )
    payload = draft([pricing.id])
    payload["findings"][0]["title"] = "Issuing pricing"
    payload["findings"][0]["description"] = "Issuing costs $5,000 per month."
    client = FakeAIClient(payload)

    report = generate_run_report(db, run, client=client, retries=1)

    limitations = report.ai_usage_json["evidence_limitations"]
    assert any("Pricing may be incomplete" in item for item in limitations)


def test_invented_investor_name_is_recorded_as_a_limitation(db):
    _company, run, _rows = make_run_with_evidence(db)
    funding = add_evidence(db, run, "https://acme.test/blog", "We raised an $8M seed round from Peak XV.")
    payload = draft([funding.id])
    payload["findings"][0]["title"] = "Funding"
    payload["findings"][0]["description"] = "The $8M round included Sequoia Capital."
    client = FakeAIClient(payload)

    report = generate_run_report(db, run, client=client, retries=1)

    assert any("Sequoia" in item for item in report.ai_usage_json["evidence_limitations"])


def test_report_accepts_yearly_as_equivalent_to_per_year(db):
    _company, run, _rows = make_run_with_evidence(db)
    coverage = add_evidence(
        db,
        run,
        "https://acme.test/vault",
        "You can be reimbursed up to $250 per item and $1,000 per year.",
    )
    payload = draft([coverage.id])
    payload["findings"][0]["title"] = "Return protection"
    payload["findings"][0]["description"] = "Return protection covers up to $250 per item ($1,000 yearly max)."
    client = FakeAIClient(payload)

    report = generate_run_report(db, run, client=client, retries=1)

    assert report.id


def test_report_ignores_confidence_annotations_when_grounding(db):
    _company, run, rows = make_run_with_evidence(db)
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["risks_and_unknowns"] = "Confidence: 0.40."
    client = FakeAIClient(draft([rows[0].id], sections=sections))

    report = generate_run_report(db, run, client=client, retries=1)

    assert report.id


def test_generic_market_filler_is_recorded_as_a_limitation(db):
    _company, run, rows = make_run_with_evidence(db)
    sections = {name: "Covered by evidence." for name in SECTION_NAMES}
    sections["market_context"] = "The market is rapidly evolving."
    client = FakeAIClient(draft([rows[0].id], sections=sections))

    report = generate_run_report(db, run, client=client, retries=1)

    assert any("generic filler" in item for item in report.ai_usage_json["evidence_limitations"])


def test_weakly_supported_fact_is_downgraded_not_deleted(db):
    _company, run, rows = make_run_with_evidence(db)
    finding = {
        "title": "Quantum commercialization",
        "kind": "fact",
        "description": "Quantum teleportation commercialization will dominate interstellar logistics.",
        "evidence_ids": [rows[0].id],
        "confidence": 0.8,
    }
    client = FakeAIClient(draft([rows[0].id], findings=[finding]))

    report = generate_run_report(db, run, client=client, retries=1)

    stored = db.execute(
        select(IntelligenceFinding).where(IntelligenceFinding.report_id == report.id)
    ).scalars().one()
    assert stored.category == "hypothesis"
    assert any("terms appear in its cited evidence" in item for item in report.ai_usage_json["evidence_limitations"])


def test_valid_report_is_persisted_with_linked_evidence(db):
    company, run, rows = make_run_with_evidence(db)
    client = FakeAIClient(draft([rows[0].id, rows[1].id]))

    report = generate_run_report(db, run, client=client, retries=1)

    assert report.run_id == run.id
    assert report.company_id == company.id
    assert set(report.sections) == set(SECTION_NAMES)
    assert report.findings_count == 1
    assert report.model == "fake-model"
    assert report.ai_usage_json["evidence_count"] == len(rows)
    findings = db.execute(select(IntelligenceFinding).where(IntelligenceFinding.report_id == report.id)).scalars().all()
    assert findings[0].evidence_ids == [rows[0].id, rows[1].id]
    assert findings[0].category == "fact"


def test_fabricated_evidence_id_is_rejected(db):
    _company, run, _rows = make_run_with_evidence(db)
    client = FakeAIClient(draft(["ev-does-not-exist"]))

    with pytest.raises(ReportValidationError):
        generate_run_report(db, run, client=client, retries=1)
    assert reports_for(db, run.id) == []


def test_cross_workspace_evidence_is_rejected(db):
    _company, run, rows = make_run_with_evidence(db)
    foreign_company = make_company(db, name="Foreign Co", website="https://other.test")
    foreign = Evidence(
        run_id=run.id,
        company_id=foreign_company.id,
        source_url="https://other.test/secret",
        source_type="website",
        dimension="website",
        extracted_statement="Another workspace's private evidence.",
    )
    db.add(foreign)
    db.commit()
    client = FakeAIClient(draft([rows[0].id, foreign.id]))

    with pytest.raises(ReportValidationError):
        generate_run_report(db, run, client=client, retries=1)
    assert reports_for(db, run.id) == []


def test_finding_without_citations_is_rejected(db):
    _company, run, rows = make_run_with_evidence(db)
    finding = {"title": "Uncited", "kind": "fact", "description": "No evidence.", "evidence_ids": []}
    client = FakeAIClient(draft([rows[0].id], findings=[finding]))

    with pytest.raises(ReportValidationError):
        generate_run_report(db, run, client=client, retries=1)
    assert reports_for(db, run.id) == []


def test_empty_evidence_fails_without_calling_the_model(db):
    company = make_company(db)
    run = ResearchRun(company_id=company.id, source_url="https://acme.test/", status="completed")
    db.add(run)
    db.commit()
    client = FakeAIClient(draft(["x"]))

    with pytest.raises(ReportGenerationError):
        generate_run_report(db, run, client=client, retries=1)
    assert client.calls == 0


def test_evidence_input_is_bounded(db):
    _company, run, _rows = make_run_with_evidence(db, count=MAX_EVIDENCE_RECORDS + 5)

    rows, truncated = collect_evidence(db, run)

    assert len(rows) == MAX_EVIDENCE_RECORDS
    assert truncated is True


def test_provider_unavailable_raises_safe_error(db):
    _company, run, _rows = make_run_with_evidence(db)
    client = FakeAIClient(AIError("AI is temporarily unavailable. Please try again later."))

    with pytest.raises(AIError):
        generate_run_report(db, run, client=client, retries=1)
    assert reports_for(db, run.id) == []


def test_malformed_model_output_is_rejected(db):
    _company, run, _rows = make_run_with_evidence(db)
    client = FakeAIClient({"executive_summary": "Incomplete output."})

    with pytest.raises(AIError):
        generate_run_report(db, run, client=client, retries=1)
    assert reports_for(db, run.id) == []


def test_retry_is_idempotent_and_creates_one_report(db):
    _company, run, rows = make_run_with_evidence(db)
    client = FakeAIClient(draft([rows[0].id]))

    first = generate_run_report(db, run, client=client, retries=1)
    second = generate_run_report(db, run, client=client, retries=1)

    assert first.id == second.id
    assert client.calls == 1
    assert len(reports_for(db, run.id)) == 1
