"""Intelligence report quality across different company profiles.

These are deterministic fixture tests: they prove validation, epistemic
labelling and persistence behaviour, not real-world AI writing quality.
"""

from unittest.mock import patch

from sqlalchemy import select

from app.ai.client import StructuredResult, Usage
from app.intelligence import generate_intelligence_report
from app.intelligence.schemas import (
    IntelligenceFindingPayload,
    IntelligenceReportPayload,
    IntelligenceSections,
)
from app.models import Evidence, IntelligenceFinding, IntelligenceReport, ResearchRun
from tests.helpers import make_company


def _evidence(db, company, url, statement, excerpt=None):
    run = ResearchRun(company_id=company.id, source_url=company.website or "https://example.com")
    db.add(run)
    db.commit()
    db.refresh(run)
    row = Evidence(
        run_id=run.id,
        company_id=company.id,
        source_url=url,
        source_type="website",
        dimension="website",
        extracted_statement=statement,
        supporting_excerpt=excerpt,
        classification="observed",
        verification_status="unverified",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _generate(db, company, payload):
    result = StructuredResult(payload, Usage(10, 5, "test-model"), "test-model")
    with patch("app.intelligence.report.generate_structured", return_value=result):
        return generate_intelligence_report(db, company.id)


def _finding(title, description, evidence_ids, claim_type="evidence_backed_interpretation", **extra):
    return IntelligenceFindingPayload(
        title=title,
        dimension="positioning",
        category="weakness",
        description=description,
        evidence_ids=evidence_ids,
        claim_type=claim_type,
        **extra,
    )


def test_saas_company_keeps_epistemic_types_and_research_gaps(db):
    company = make_company(db, name="SaaS Co", website="https://saas.example")
    pricing = _evidence(db, company, "https://saas.example/pricing", "Starter costs $29 per month and Scale costs $99 per month.")
    compare = _evidence(db, company, "https://saas.example/compare", "The compare page names Acme and Beta as alternatives.")
    payload = IntelligenceReportPayload(
        executive_summary="Starter costs $29 per month and Scale costs $99 per month.",
        sections=IntelligenceSections(
            market_context="The company sells to small operations teams.",
            competitive_landscape="Acme and Beta are named alternatives.",
            growth_diagnosis="Pricing clarity is a constraint.",
            strategic_recommendations="Test a usage-based tier on the pricing page.",
            risks_and_assumptions="Retention is not yet measured.",
        ),
        research_gaps=[
            "No retention or churn data was found.",
            "Enterprise pricing is not recorded.",
        ],
        findings=[
            _finding(
                "Recorded two-tier pricing",
                "The pricing page lists Starter and Scale plans.",
                [pricing.id],
                claim_type="verified_fact",
                evidence_basis="The pricing page states both monthly prices.",
                why_it_matters="Plan structure shapes expansion.",
                recommended_experiment="Test a usage-based tier on the pricing page.",
                success_criteria="Paid conversion improves against the current plan mix.",
            ),
            _finding(
                "Retention may be a constraint",
                "No retention data is recorded, so the effect is unproven.",
                [],
                claim_type="hypothesis",
                missing_information="Churn and activation cohorts are not recorded.",
            ),
            _finding(
                "Add a partner comparison",
                "Acme and Beta already appear as alternatives, so a comparison page is a low-cost next step.",
                [compare.id],
                claim_type="recommendation",
                recommended_experiment="Add a comparison page and measure qualified signups.",
                success_criteria="Qualified signups from the comparison page exceed the site median.",
            ),
        ],
    )

    report = _generate(db, company, payload)

    assert report.research_gaps == [
        "No retention or churn data was found.",
        "Enterprise pricing is not recorded.",
    ]
    findings = db.execute(select(IntelligenceFinding)).scalars().all()
    by_title = {finding.title: finding for finding in findings}
    assert by_title["Recorded two-tier pricing"].metadata_json["claimType"] == "verified_fact"
    assert by_title["Recorded two-tier pricing"].confidence <= 0.9
    assert by_title["Retention may be a constraint"].metadata_json["claimType"] == "hypothesis"
    assert by_title["Retention may be a constraint"].confidence <= 0.5
    assert by_title["Add a partner comparison"].metadata_json["claimType"] == "recommendation"


def test_early_stage_startup_with_thin_evidence_downgrades_unproven_facts(db):
    company = make_company(db, name="Early Co", website="https://early.example")
    homepage = _evidence(db, company, "https://early.example/", "The homepage describes a scheduling tool for clinics.")
    payload = IntelligenceReportPayload(
        executive_summary="The product is a scheduling tool for clinics.",
        findings=[
            _finding(
                "Clinics need this product",
                "Clinics are the primary customer.",
                [],
                claim_type="verified_fact",
                confidence=0.95,
            )
        ],
    )

    report = _generate(db, company, payload)

    finding = db.execute(select(IntelligenceFinding)).scalars().one()
    assert finding.metadata_json["claimType"] == "hypothesis"
    assert finding.metadata_json["modelClaimType"] == "verified_fact"
    assert finding.metadata_json["downgradeReason"]
    assert finding.confidence <= 0.3
    assert homepage.id not in (finding.evidence_ids or [])
    audit = report.ai_usage_json["grounding"]
    assert audit["epistemicDowngrades"][0]["from"] == "verified_fact"
    assert audit["epistemicDowngrades"][0]["to"] == "hypothesis"


def test_conflicting_pricing_evidence_drops_only_the_unsupported_finding(db):
    company = make_company(db, name="Service Co", website="https://service.example")
    pro = _evidence(db, company, "https://service.example/pricing", "The pricing page lists Pro at $49 per month.")
    blog = _evidence(db, company, "https://service.example/blog", "A blog post says pricing starts at $19 per month.")
    payload = IntelligenceReportPayload(
        executive_summary="The recorded sources disagree: pricing is listed at $49 per month on one page and $19 per month in a blog post.",
        findings=[
            _finding("Invented Pro price", "Pro costs $79 per month.", [pro.id], claim_type="verified_fact"),
            _finding("Recorded Pro price", "Pro costs $49 per month.", [pro.id], claim_type="verified_fact"),
        ],
    )

    report = _generate(db, company, payload)

    findings = db.execute(select(IntelligenceFinding)).scalars().all()
    assert [item.description for item in findings] == ["Pro costs $49 per month."]
    assert all("$79" not in (item.description or "") for item in findings)
    assert report.ai_usage_json["grounding"]["rejectedFindingCount"] == 1
    assert blog.id  # both sources exist; the unsupported claim is still rejected


def test_rich_competitor_evidence_still_rejects_invented_market_share(db):
    company = make_company(db, name="Competitor Co", website="https://comp.example")
    compare = _evidence(db, company, "https://comp.example/compare", "The compare page names Acme and Beta as alternatives.")
    payload = IntelligenceReportPayload(
        executive_summary="Acme and Beta are named alternatives.",
        sections=IntelligenceSections(competitive_landscape="Acme and Beta are named alternatives."),
        findings=[
            _finding("Acme share invented", "Acme has 40% market share.", [compare.id], claim_type="verified_fact"),
            _finding("Named alternatives", "Acme and Beta are named alternatives.", [compare.id], claim_type="verified_fact"),
        ],
    )

    report = _generate(db, company, payload)

    assert report.sections["competitive_landscape"] == "Acme and Beta are named alternatives."
    findings = db.execute(select(IntelligenceFinding)).scalars().all()
    assert [item.title for item in findings] == ["Named alternatives"]
    assert report.ai_usage_json["grounding"]["rejectedFindingCount"] == 1


def test_incomplete_evidence_keeps_sections_withheld_and_gaps_honest(db):
    company = make_company(db, name="Startup Co", website="https://startup.example")
    _evidence(db, company, "https://startup.example/", "The homepage describes a workflow tool.")
    payload = IntelligenceReportPayload(
        executive_summary="The workflow tool serves teams.",
        sections=IntelligenceSections(
            market_context="The workflow market is $9B.",
            growth_diagnosis="No retention evidence is recorded.",
        ),
        research_gaps=["Churn is 40% but unrecorded in the evidence."],
    )

    report = _generate(db, company, payload)

    assert report.sections["market_context"].startswith("This section was withheld")
    assert report.sections["growth_diagnosis"] == "No retention evidence is recorded."
    assert report.research_gaps in ([], None)
    assert report.ai_usage_json["grounding"]["rejectedResearchGaps"] == 1


def test_older_reports_without_new_fields_still_serialize(client, db):
    company = client.post("/api/v1/companies", json={"name": "Legacy Co"}).json()
    report = IntelligenceReport(
        company_id=company["id"],
        run_id=None,
        version=1,
        executive_summary="Legacy summary.",
        sections={"market_context": "Legacy market context."},
        findings_count=1,
        ai_usage_json=None,
    )
    db.add(report)
    db.flush()
    db.add(
        IntelligenceFinding(
            company_id=company["id"],
            report_id=report.id,
            run_id=None,
            dimension="positioning",
            title="Legacy finding",
            category="strength",
            description="Legacy description.",
            evidence_ids=[],
            status="active",
        )
    )
    db.commit()

    body = client.get(f"/api/v1/companies/{company['id']}/reports").json()[0]
    assert body["researchGaps"] == []
    assert body["findings"][0]["metadata"] is None
