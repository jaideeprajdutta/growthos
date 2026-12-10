"""Regression tests for the Sherpa-style Pro/Growth pricing rejection.

The production failure rejected an entire intelligence report because pricing
claims were unsupported. These tests pin the corrected behaviour:

- relevant pricing evidence is retrieved even when it is old or beyond the
  previous 50-row window;
- a price in the supporting excerpt counts as evidence;
- unsupported pricing is withheld from sections, cleared from the profile and
  drops only its finding - the report still persists;
- no unsupported price is ever stored.
"""

from datetime import datetime, timedelta, timezone
import json
from unittest.mock import patch

from sqlalchemy import select

from app.ai.client import StructuredResult, Usage
from app.intelligence import generate_intelligence_report
from app.intelligence.report import WITHHELD_SECTION, WITHHELD_SUMMARY
from app.intelligence.schemas import (
    CompanyIntelligenceUpdatePayload,
    IntelligenceFindingPayload,
    IntelligenceReportPayload,
    IntelligenceSections,
)
from app.models import CompanyIntelligenceProfile, Evidence, IntelligenceFinding, ResearchRun
from tests.helpers import make_company

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _run(db, company) -> ResearchRun:
    run = ResearchRun(company_id=company.id, source_url=company.website or "https://pricing.example")
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _evidence(db, company, run, url, statement, excerpt=None, minute=0) -> Evidence:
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
        collected_at=BASE + timedelta(minutes=minute),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _generate(db, company, payload):
    result = StructuredResult(payload, Usage(10, 5, "test-model"), "test-model")
    with patch("app.intelligence.report.generate_structured", return_value=result):
        return generate_intelligence_report(db, company.id)


def _payload(summary="Summary.", sections=None, findings=None, profile=None) -> IntelligenceReportPayload:
    return IntelligenceReportPayload(
        executive_summary=summary,
        sections=sections or IntelligenceSections(),
        findings=findings or [],
        profile_update=profile or CompanyIntelligenceUpdatePayload(),
    )


def _finding(title, description, evidence_ids) -> IntelligenceFindingPayload:
    return IntelligenceFindingPayload(
        title=title,
        dimension="monetisation",
        category="weakness",
        description=description,
        evidence_ids=evidence_ids,
    )


def test_pricing_evidence_beyond_the_old_50_row_window_is_retrieved(db):
    company = make_company(db, name="Pricing Co", website="https://pricing.example")
    run = _run(db, company)
    for index in range(55):
        _evidence(
            db,
            company,
            run,
            f"https://pricing.example/general-{index}",
            "General product information without recorded metrics.",
            minute=index,
        )
    # The one relevant pricing record is the 56th by collection time.
    _evidence(
        db,
        company,
        run,
        "https://pricing.example/pricing",
        "The pricing page lists Pro at $49 per month and Growth at $149 per month.",
        minute=56,
    )

    report = _generate(
        db,
        company,
        _payload(sections=IntelligenceSections(competitive_landscape="Pro costs $49 per month and Growth costs $149 per month.")),
    )

    assert "$49" in report.sections["competitive_landscape"]
    assert report.sections["competitive_landscape"] != WITHHELD_SECTION
    assert report.ai_usage_json["grounding"]["withheldSections"] == []


def test_pricing_in_the_supporting_excerpt_counts_as_evidence(db):
    company = make_company(db, name="Excerpt Co", website="https://excerpt.example")
    run = _run(db, company)
    _evidence(
        db,
        company,
        run,
        "https://excerpt.example/pricing",
        "The pricing page describes several plans.",
        excerpt="Pro is $49 per month and Growth is $149 per month.",
    )

    report = _generate(
        db,
        company,
        _payload(sections=IntelligenceSections(competitive_landscape="Pro is $49 per month and Growth is $149 per month.")),
    )

    assert report.sections["competitive_landscape"] != WITHHELD_SECTION
    assert "$149" in report.sections["competitive_landscape"]


def test_unsupported_pricing_drops_only_its_finding(db):
    company = make_company(db, name="Finding Co", website="https://finding.example")
    run = _run(db, company)
    evidence = _evidence(
        db, company, run, "https://finding.example/pricing", "Pro costs $49 per month."
    )

    report = _generate(
        db,
        company,
        _payload(
            findings=[
                _finding("Bad Growth price", "Growth costs $999 per month.", [evidence.id]),
                _finding("Recorded Pro price", "Pro costs $49 per month.", [evidence.id]),
            ]
        ),
    )

    assert report.findings_count == 1
    stored = db.execute(select(IntelligenceFinding)).scalars().all()
    assert [item.description for item in stored] == ["Pro costs $49 per month."]
    assert all("$999" not in (item.description or "") for item in stored)
    grounding = report.ai_usage_json["grounding"]
    assert grounding["rejectedFindingCount"] == 1
    assert grounding["rejectedFindings"][0]["title"] == "Bad Growth price"


def test_unsupported_pricing_in_a_section_is_withheld_not_stored(db):
    company = make_company(db, name="Section Co", website="https://section.example")
    run = _run(db, company)
    _evidence(db, company, run, "https://section.example/pricing", "Pro costs $49 per month.")

    report = _generate(
        db,
        company,
        _payload(sections=IntelligenceSections(growth_diagnosis="Growth costs $999 per month.")),
    )

    assert report.sections["growth_diagnosis"] == WITHHELD_SECTION
    assert "$999" not in report.sections["growth_diagnosis"]
    assert report.ai_usage_json["grounding"]["withheldSections"] == ["growth_diagnosis"]


def test_unsupported_profile_pricing_is_cleared(db):
    company = make_company(db, name="Profile Co", website="https://profile.example")
    run = _run(db, company)
    _evidence(db, company, run, "https://profile.example/pricing", "Pro costs $49 per month.")

    report = _generate(
        db,
        company,
        _payload(profile=CompanyIntelligenceUpdatePayload(pricing_model="Growth costs $999 per month.")),
    )

    profile = db.execute(
        select(CompanyIntelligenceProfile).where(CompanyIntelligenceProfile.company_id == company.id)
    ).scalars().one()
    assert "$999" not in (profile.pricing_model or "")
    assert report.ai_usage_json["grounding"]["clearedProfileFields"] == ["pricing_model"]


def test_unsupported_summary_is_replaced_by_grounded_section_fallback(db):
    company = make_company(db, name="Fallback Co", website="https://fallback.example")
    run = _run(db, company)
    _evidence(db, company, run, "https://fallback.example/pricing", "Pro costs $49 per month.")

    report = _generate(
        db,
        company,
        _payload(
            summary="Growth costs $999 per month.",
            sections=IntelligenceSections(
                market_context="Pro costs $49 per month.",
                growth_diagnosis="The pricing page lists a Pro plan.",
            ),
        ),
    )

    assert report.executive_summary != WITHHELD_SUMMARY
    assert report.executive_summary.startswith("Market context:")
    assert "$49" in report.executive_summary
    assert "Growth diagnosis:" in report.executive_summary
    assert "$999" not in report.executive_summary
    audit = report.ai_usage_json["grounding"]
    assert audit["summaryWithheld"] is True
    assert audit["summaryFallbackFromSections"] is True


def test_valid_summary_is_preserved(db):
    company = make_company(db, name="Valid Summary Co", website="https://valid.example")
    run = _run(db, company)
    _evidence(db, company, run, "https://valid.example/pricing", "Pro costs $49 per month.")

    report = _generate(db, company, _payload(summary="Pro costs $49 per month."))

    assert report.executive_summary == "Pro costs $49 per month."
    audit = report.ai_usage_json["grounding"]
    assert audit["summaryWithheld"] is False
    assert audit["summaryFallbackFromSections"] is False


def test_claim_fingerprints_are_sanitized(db):
    company = make_company(db, name="Fingerprint Co", website="https://fingerprint.example")
    run = _run(db, company)
    _evidence(db, company, run, "https://fingerprint.example/pricing", "Pro costs $49 per month.")

    report = _generate(
        db,
        company,
        _payload(
            summary="Growth costs $999 per month and is the best platform.",
            profile=CompanyIntelligenceUpdatePayload(pricing_model="Growth costs $999 per month."),
        ),
    )

    fingerprints = report.ai_usage_json["grounding"]["claimFingerprints"]
    summary_print = next(item for item in fingerprints if item["scope"] == "summary:executive_summary")
    assert summary_print["claimClass"] == "numeric+absolute"
    assert summary_print["numericTokens"] == ["1e+03|mo"]
    profile_print = next(item for item in fingerprints if item["scope"] == "profile:pricing_model")
    assert profile_print["claimClass"] == "numeric"
    assert profile_print["numericTokens"] == ["1e+03|mo"]
    serialized = json.dumps(fingerprints)
    for forbidden in ("$999", "Growth costs", "best platform"):
        assert forbidden not in serialized


def test_all_unsupported_content_still_persists_an_honest_report(db):
    company = make_company(db, name="Unsupported Co", website="https://unsupported.example")

    report = _generate(
        db,
        company,
        _payload(
            summary="Revenue reached $8M.",
            sections=IntelligenceSections(
                market_context="The market is $999B.",
                competitive_landscape="Growth costs $999 per month.",
                growth_diagnosis="Churn is 88%.",
                strategic_recommendations="Raise prices by 77%.",
                risks_and_assumptions="No risk exists.",
            ),
            findings=[_finding("Invented", "Growth costs $777 per month.", [])],
            profile=CompanyIntelligenceUpdatePayload(pricing_model="Growth costs $999 per month."),
        ),
    )

    assert report.executive_summary == WITHHELD_SUMMARY
    assert all(report.sections[name] == WITHHELD_SECTION for name in report.sections)
    assert report.findings_count == 0
    assert report.ai_usage_json["grounding"]["unsupportedClaimCount"] >= 6
    assert report.ai_usage_json["grounding"]["summaryFallbackFromSections"] is False
    assert "$999" not in str(report.sections)
    assert "$777" not in str(report.sections)
