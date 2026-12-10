"""Regression tests: deterministic AI evidence-grounding validation.

Covers the final-hardening mission items:

- Numeric claims must be traceable to supporting evidence statements.
- Absolute / superlative / negated-existence claims need an uncertainty qualifier.
- Intelligence generation rejects payloads with unsupported claims.
- Opportunity generation skips opportunities with unsupported claims.
- Diagnostics generation rejects findings with unsupported claims.
"""

from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.ai.client import AIError, StructuredResult, Usage
from app.ai.grounding import classify_unsupported_claim, find_unsupported_claims, numeric_tokens
from app.diagnostics import generate_diagnostics
from app.diagnostics.schemas import DiagnosticFindingPayload, DiagnosticsPayload
from app.intelligence.report import generate_intelligence_report
from app.intelligence.schemas import IntelligenceReportPayload, IntelligenceSections
from app.models import Evidence, IntelligenceFinding, ResearchRun
from app.opportunities import generate_opportunities
from app.opportunities.engine import OpportunitiesPayload, OpportunityGenPayload
from app.models.base import utc_now
from tests.helpers import make_company


def _evidence(db, company, source_url, statement):
    run = ResearchRun(company_id=company.id, source_url="https://example.com/")
    db.add(run)
    db.commit()
    db.refresh(run)
    evidence = Evidence(
        run_id=run.id,
        company_id=company.id,
        source_url=source_url,
        source_type="website",
        dimension="website",
        extracted_statement=statement,
        classification="observed",
        verification_status="unverified",
        collected_at=utc_now(),
    )
    db.add(evidence)
    db.commit()
    db.refresh(evidence)
    return evidence


def _intelligence_payload(summary: str, findings=None) -> IntelligenceReportPayload:
    return IntelligenceReportPayload(
        executive_summary=summary,
        sections=IntelligenceSections(
            market_context="",
            competitive_landscape="",
            growth_diagnosis="",
            strategic_recommendations="",
            risks_and_assumptions="",
        ),
        findings=findings or [],
    )


def test_numeric_tokens_are_canonicalized():
    assert numeric_tokens("Agentcard raised $8M in seed funding.") == numeric_tokens("The company raised $8M.") == {"8|m"}
    assert numeric_tokens("$5,000/month") == numeric_tokens("$5,000 a month") == {"5000|mo"}
    assert numeric_tokens("92% of consumers") == {"92|pct"}
    assert numeric_tokens("under 20 seconds") == {"20|"}


def test_yearly_and_per_year_are_equivalent():
    assert numeric_tokens("$1,000 yearly") == numeric_tokens("$1,000 per year") == {"1000|yr"}


@pytest.mark.parametrize("alias", ["yearly", "annual", "annually", "per year", "a year"])
def test_year_aliases_normalize(alias):
    assert numeric_tokens(f"$1,000 {alias}") == {"1000|yr"}


def test_mismatched_amount_or_unit_is_still_rejected():
    assert find_unsupported_claims("The cap is $2,000 yearly.", ["The cap is $1,000 per year."]) != []
    assert find_unsupported_claims("The fee is $1,000 monthly.", ["The fee is $1,000 per year."]) != []


def test_confidence_and_severity_annotations_are_ignored():
    assert find_unsupported_claims("Confidence: 0.40.", []) == []
    assert find_unsupported_claims("Severity: high.", []) == []
    assert find_unsupported_claims("Finding summary. Confidence: 0.4. Severity: medium.", []) == []


def test_real_claims_next_to_metadata_are_still_validated():
    assert find_unsupported_claims("Confidence: 0.40. The platform raised $8M.", ["Unrelated."]) != []
    assert find_unsupported_claims("Confidence: 0.40. The platform raised $8M.", ["The platform raised $8M."]) == []


def test_prose_containing_confidence_is_not_treated_as_metadata():
    assert find_unsupported_claims("Customer confidence rose 92%.", ["No numbers here."]) != []


def test_supported_numeric_claim_has_no_unsupported_flags():
    assert find_unsupported_claims("Agentcard raised $8M in seed funding.", ["The company raised $8M in seed funding from Peak XV."]) == []


def test_unsupported_numeric_claim_is_flagged():
    unsupported = find_unsupported_claims("The platform raised $8M in seed funding.", ["Some unrelated statement."])
    assert unsupported
    assert any("$8M" in text for text in unsupported)


def test_absolute_superlative_claim_is_flagged_without_qualifier():
    assert find_unsupported_claims("The first native billing integration is now live.", []) != []
    assert find_unsupported_claims("The first native billing integration was reportedly live.", ["The first native billing integration was reportedly live."]) == []


def test_negated_existence_claim_is_flagged():
    assert find_unsupported_claims("No product in the market provides this today.", []) != []


def test_evidence_limitation_statements_are_not_negative_claims():
    text = "The evidence contains no explicit comparative metrics, market share data, or named competitors."
    assert find_unsupported_claims(text, []) == []


def test_numeric_claims_inside_limitation_statements_are_still_checked():
    assert find_unsupported_claims("The evidence contains no $92B market estimate.", []) != []


def test_evidence_reference_markers_are_not_treated_as_numeric_claims():
    """Regression: bracketed evidence IDs like ``[uuid]`` must not be read as numbers."""
    text = "Agentcard is a fintech startup backed by $8M in seed funding. [2998c439-e7b8-4245-ad05-197330e21f02]"
    assert find_unsupported_claims(text, ["Agentcard raised $8M in seed funding from Peak XV."]) == []


def test_intelligence_generation_withholds_unsupported_claims(db):
    from app.intelligence.report import WITHHELD_SUMMARY

    company = make_company(db)
    payload = _intelligence_payload("The platform raised $8M in seed funding.")
    result = StructuredResult(payload, Usage(10, 5, "test-model"), "test-model")
    with patch("app.intelligence.report.generate_structured", return_value=result):
        report = generate_intelligence_report(db, company.id)

    # The report is still persisted, but the unsupported summary is never stored.
    assert report.executive_summary == WITHHELD_SUMMARY
    assert "$8M" not in (report.executive_summary or "")
    assert report.ai_usage_json["grounding"]["summaryWithheld"] is True
    assert report.ai_usage_json["grounding"]["unsupportedClaimCount"] == 1


def test_intelligence_generation_accepts_supported_claims(db):
    company = make_company(db)
    evidence = _evidence(db, company, "https://agentcard.com/blog/seed", "Agentcard raised $8M in seed funding from Peak XV.")

    payload = _intelligence_payload("Agentcard raised $8M in seed funding.")
    result = StructuredResult(payload, Usage(10, 5, "test-model"), "test-model")
    with patch("app.intelligence.report.generate_structured", return_value=result):
        report = generate_intelligence_report(db, company.id)

    assert report.findings_count == 0
    findings = db.execute(select(IntelligenceFinding).where(IntelligenceFinding.company_id == company.id)).scalars().all()
    assert findings == []


def test_opportunity_generation_skips_unsupported_opportunities(db):
    company = make_company(db)
    evidence = _evidence(db, company, "https://agentcard.com/opencommerce", "Opencommerce processes purchases in under 20 seconds.")

    payload = OpportunitiesPayload(
        opportunities=[
            OpportunityGenPayload(
                title="Cut checkout latency",
                description="Reduce checkout time.",
                growth_category="conversion",
                target_outcome="Faster checkout",
                intervention="Streamline checkout.",
                expected_impact="Reduce checkout to under 5 minutes.",
                confidence=0.7,
                effort=4,
                evidence_ids=[evidence.id],
            )
        ]
    )
    result = StructuredResult(payload, Usage(5, 4, "test-model"), "test-model")
    with patch("app.opportunities.engine.generate_structured", return_value=result):
        created = generate_opportunities(db, company.id)

    assert created == []


def test_opportunity_generation_creates_supported_opportunities(db):
    company = make_company(db)
    evidence = _evidence(db, company, "https://agentcard.com/opencommerce", "Opencommerce processes purchases in under 20 seconds.")

    payload = OpportunitiesPayload(
        opportunities=[
            OpportunityGenPayload(
                title="Publish latency benchmarks",
                description="Surface latency benchmarks.",
                growth_category="conversion",
                target_outcome="Faster checkout",
                intervention="Publish benchmarks.",
                expected_impact="Opencommerce completes purchases under 20 seconds.",
                confidence=0.7,
                effort=4,
                evidence_ids=[evidence.id],
            )
        ]
    )
    result = StructuredResult(payload, Usage(5, 4, "test-model"), "test-model")
    with patch("app.opportunities.engine.generate_structured", return_value=result):
        created = generate_opportunities(db, company.id)

    assert len(created) == 1


def test_diagnostics_generation_rejects_unsupported_claims(db):
    company = make_company(db)
    payload = DiagnosticsPayload(
        summary="Activation friction found.",
        findings=[
            DiagnosticFindingPayload(
                dimension="activation",
                problem_statement="Mandatory calls slow onboarding.",
                description="The setup process takes under 5 minutes to complete.",
                category="confirmed_issue",
                severity=3,
                confidence=0.9,
            )
        ],
    )
    result = StructuredResult(payload, Usage(2, 3, "test-model"), "test-model")
    with patch("app.diagnostics.run.generate_structured", return_value=result):
        with pytest.raises(AIError):
            generate_diagnostics(db, company.id)


def test_temporal_first_is_not_treated_as_an_absolute_claim():
    assert find_unsupported_claims("Measure activation in the first session.", []) == []
    assert find_unsupported_claims("Use the first 30 days as the baseline window.", ["The baseline window is 30 days."]) == []
    assert find_unsupported_claims("Review the first dashboard visit.", []) == []


def test_market_uniqueness_first_claim_is_still_flagged():
    unsupported = find_unsupported_claims("We are the first native billing integration.", [])
    assert unsupported == ["We are the first native billing integration."]


def test_corpus_meta_statements_require_explicit_context():
    accepted = [
        "The only evidence supplied is a self-published statement.",
        "The only evidence available is the pricing page.",
        "The only evidence cited is the company website.",
        "The only source supplied is example.com, which states that its domain is intended exclusively for documentation examples without requiring permission and is not a service.",
        "The only source supplied is example.com, which describes itself as a documentation domain.",
        "The only source provided is the company website.",
    ]
    for text in accepted:
        assert find_unsupported_claims(text, []) == [], text

    rejected = [
        "The only evidence is the company website.",
        "The only evidence of revenue is subscriptions.",
        "The only record is the company website.",
        "The only data center is in Ohio.",
        "The only record of revenue is subscriptions.",
        "The only source of revenue is subscriptions.",
        "The only source of our product data is X.",
        "The only source of customer data is our internal database.",
        "We are the only source of this service.",
        "The only source is the company website.",
        "The only source available is subscriptions for revenue.",
        "The only source provided for our revenue is subscriptions.",
        "The only source available is example.com for revenue.",
        "We offer the only billing integration.",
    ]
    for text in rejected:
        assert find_unsupported_claims(text, []) != [], text

    # Numeric validation still applies to exempt meta statements.
    assert find_unsupported_claims("The only evidence supplied shows $92B in revenue.", []) != []
    assert find_unsupported_claims("The only source supplied reports $92B in revenue.", []) != []


def test_corpus_observation_dates_are_not_business_metrics():
    exact = (
        "The evidence observed on 2026-12-10 contains no information regarding recent corporate "
        "developments, funding rounds, strategic announcements, or product updates."
    )
    variants = [
        exact,
        "The evidence collected on 2026-11-01 contains no information about funding.",
        "The research reviewed as of December 10, 2026 found no public pricing data.",
        "The sources gathered on 10 December 2026 contain no competitor information.",
        "Research coverage as of 2026-12-10 is incomplete.",
    ]
    for text in variants:
        assert find_unsupported_claims(text, []) == [], text

    # Business figures in the same sentence are still validated.
    assert find_unsupported_claims("The evidence observed on 2026-12-10 shows revenue of $92B.", []) != []
    assert find_unsupported_claims("The evidence observed on 2026-12-10 contains no information about our 40% churn.", []) != []
    # A business date is not a corpus-observation date and is not stripped.
    assert find_unsupported_claims("The company was founded on 2020-01-01.", []) != []


def test_corpus_date_stripping_does_not_apply_to_company_claims():
    from app.ai.grounding import _without_corpus_dates

    for claim in (
        "The company has no funding.",
        "The company has never announced a product update.",
        "There are no competitors.",
        "The company operates exclusively in India.",
    ):
        assert _without_corpus_dates(claim) == claim


def test_company_absolute_company_claims_are_rejected():
    rejected = [
        "The company has no funding.",
        "The company has never announced a product update.",
        "There are no competitors.",
        "The company operates exclusively in India.",
        "The company had no funding.",
        "The company does not have any funding.",
        "The company has not announced a product update.",
        "We have never launched a product update.",
        "There were no competitors.",
        "There are currently no alternatives.",
        "The business serves exclusively enterprise customers.",
        "The company exclusively operates in India.",
        "We sell only to enterprise customers.",
        "Our company only operates in Europe.",
        "The company has zero funding.",
        "According to available sources, the company has no funding.",
        "The company lacks funding.",
        "We are without competitors.",
        "The company possesses no funding.",
        "The company has yet to announce a product update.",
    ]
    for text in rejected:
        assert find_unsupported_claims(text, []) != [], text


def test_company_absolute_rules_spare_corpus_limitations_and_qualified_claims():
    accepted = [
        "The evidence contains no information about funding.",
        "The evidence never mentions competitors.",
        "The research did not cover product updates.",
        "No funding information was found in the sources.",
        "The company reportedly has no funding.",
        "According to the evidence, there are no competitors.",
        "The evidence is exclusively from the company website.",
        "The company operates in India, the US and the UK.",
        "The company serves enterprise customers.",
        "We have funding from two investors.",
        "The research evidence exclusively covers public pages.",
        "The evidence contains no information that the company has no funding.",
        "The company lacks funding information in the available evidence.",
        "The evidence has yet to cover pricing.",
        "The company is without a data center.",
        "The company possesses no customer data.",
        "The evidence observed on 2026-12-10 contains no information regarding recent corporate developments, funding rounds, strategic announcements, or product updates.",
    ]
    for text in accepted:
        assert find_unsupported_claims(text, []) == [], text


def test_company_absolute_claims_are_classified_as_absolute():
    assert classify_unsupported_claim("The company has no funding.", [])["claimClass"] == "absolute"
    assert (
        classify_unsupported_claim("According to available sources, the company has no funding.", [])[
            "claimClass"
        ]
        == "absolute"
    )


def test_corpus_dates_are_not_persisted_as_numeric_fingerprints():
    fingerprint = classify_unsupported_claim(
        "The evidence observed on 2026-12-10 shows revenue of $92B.", []
    )
    assert fingerprint["numericTokens"] == ["9e+01|b"]


def test_numeric_fingerprints_omit_identifiers_and_bucket_metrics():
    for identifier in (
        "Call 555-123-4567.",
        "Card 4111 1111 1111 1111.",
        "Account 1234567890.",
    ):
        fingerprint = classify_unsupported_claim(identifier, [])
        assert fingerprint["numericTokens"] == [], identifier
    assert classify_unsupported_claim("Growth costs $999 per month.", [])["numericTokens"] == ["1e+03|mo"]
    assert classify_unsupported_claim("Churn is 12%.", [])["numericTokens"] == ["1e+01|pct"]
    assert classify_unsupported_claim("Revenue was $8M.", [])["numericTokens"] == ["8e+00|m"]


def test_temporal_first_still_checks_numbers():
    # The ordinal exemption is about absolutes; an unsupported number is still rejected.
    assert find_unsupported_claims("In the first session, 40% of users churn.", []) != []
