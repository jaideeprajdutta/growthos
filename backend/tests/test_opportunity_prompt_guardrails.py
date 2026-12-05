"""Regression tests: opportunity prompt guardrails and latest-report scoping."""

from datetime import timedelta
from unittest.mock import patch

from app.ai.client import StructuredResult, Usage
from app.models import IntelligenceFinding, IntelligenceReport, Opportunity
from app.models.base import utc_now
from app.opportunities import generate_opportunities
from app.opportunities.engine import OpportunitiesPayload, OpportunityGenPayload, build_opportunities_prompt
from tests.helpers import make_company


def _gen(title):
    return OpportunityGenPayload(
        title=title,
        description="d",
        growth_category="g",
        target_outcome="t",
        intervention="i",
        expected_impact="e",
        confidence=0.5,
        effort=5,
    )


def test_prompt_lists_existing_opportunities_and_forbids_duplicates(db):
    company = make_company(db)
    existing = [
        Opportunity(
            company_id=company.id,
            title="Automate Developer Self-Service API Key Provisioning",
            description="Already selected and running.",
            status="selected",
        )
    ]

    prompt = build_opportunities_prompt(
        company, [], [], [], None, existing_opportunities=existing
    )

    assert "Automate Developer Self-Service API Key Provisioning" in prompt
    assert "[selected]" in prompt
    assert "do not duplicate" in prompt.lower()


def test_prompt_contains_anti_fabrication_guardrails(db):
    company = make_company(db)
    prompt = build_opportunities_prompt(company, [], [], [])
    lowered = prompt.lower()

    assert "invent" in lowered
    assert "prices" in lowered
    assert "metrics" in lowered
    assert "sandbox" in lowered
    assert "assumption" in lowered


def test_generate_opportunities_skips_titles_of_existing_opportunities(db):
    company = make_company(db)
    db.add(Opportunity(company_id=company.id, title="Launch campaign", status="discovered"))
    db.commit()

    payload = OpportunitiesPayload(opportunities=[_gen("Launch Campaign!")])
    result = StructuredResult(payload, Usage(5, 4, "test-model"), "test-model")
    with patch("app.opportunities.engine.generate_structured", return_value=result):
        created = generate_opportunities(db, company.id)

    assert created == []


def test_generate_opportunities_uses_only_latest_report_findings(db):
    company = make_company(db)
    old_report = IntelligenceReport(
        company_id=company.id, version=1, generated_at=utc_now() - timedelta(minutes=10)
    )
    new_report = IntelligenceReport(company_id=company.id, version=2, generated_at=utc_now())
    db.add_all([old_report, new_report])
    db.flush()
    db.add_all(
        [
            IntelligenceFinding(
                company_id=company.id,
                report_id=old_report.id,
                dimension="positioning",
                title="Old stale finding",
                category="gap",
                description="Should not drive a new opportunity.",
                status="active",
            ),
            IntelligenceFinding(
                company_id=company.id,
                report_id=new_report.id,
                dimension="positioning",
                title="Current finding",
                category="gap",
                description="Should drive the next opportunity.",
                status="active",
            ),
        ]
    )
    db.commit()

    captured = {}

    def fake_generate(schema, prompt, system_prompt=None, **kwargs):
        captured["prompt"] = prompt
        return StructuredResult(OpportunitiesPayload(opportunities=[]), Usage(), "test-model")

    with patch("app.opportunities.engine.generate_structured", side_effect=fake_generate):
        generate_opportunities(db, company.id)

    assert "Current finding" in captured["prompt"]
    assert "Old stale finding" not in captured["prompt"]
