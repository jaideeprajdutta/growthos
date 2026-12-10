"""Regression tests: report-scoped findings, persisted sections and versions.

These cover the audit findings that a report could return every finding the
company ever produced, that ``sections`` was always empty, and that concurrent
force-refreshes could assign the same version twice.
"""

from unittest.mock import patch

from sqlalchemy import select

from app.ai.client import StructuredResult, Usage
from app.intelligence.report import generate_intelligence_report
from app.intelligence.schemas import (
    IntelligenceFindingPayload,
    IntelligenceReportPayload,
    IntelligenceSections,
)
from app.models import IntelligenceFinding
from tests.helpers import make_company


def _payload(finding_count=0, summary="Summary"):
    findings = [
        IntelligenceFindingPayload(
            title=f"Finding {index}",
            dimension="positioning",
            category="strength",
            description="Evidence-backed finding from the recorded research.",
            evidence_ids=[],
        )
        for index in range(finding_count)
    ]
    return IntelligenceReportPayload(
        executive_summary=summary,
        sections=IntelligenceSections(
            market_context="Market context.",
            competitive_landscape="Competitive landscape.",
            growth_diagnosis="Growth diagnosis.",
            strategic_recommendations="Strategic recommendations.",
            risks_and_assumptions="Risks and assumptions.",
        ),
        findings=findings,
    )


def _result(payload):
    return StructuredResult(payload, Usage(10, 5, "test-model"), "test-model")


def test_reports_return_only_their_own_findings(client):
    company = client.post("/api/v1/companies", json={"name": "Scope Co"}).json()
    first_result = _result(_payload(1))
    second_result = _result(_payload(2))

    with patch("app.intelligence.report.generate_structured", side_effect=[first_result, second_result]):
        first = client.post(f"/api/v1/companies/{company['id']}/intelligence/generate").json()
        second = client.post(f"/api/v1/companies/{company['id']}/intelligence/generate?force_refresh=true").json()

    assert first["findingsCount"] == 1
    assert len(first["findings"]) == 1
    assert second["findingsCount"] == 2
    assert len(second["findings"]) == 2

    listed = client.get(f"/api/v1/companies/{company['id']}/reports").json()
    by_id = {report["id"]: report for report in listed}
    assert len(by_id[first["id"]]["findings"]) == 1
    assert len(by_id[second["id"]]["findings"]) == 2

    # Reusing the latest report must not mix in the older report's findings.
    reuse = client.post(f"/api/v1/companies/{company['id']}/intelligence/generate").json()
    assert reuse["id"] == second["id"]
    assert reuse["findingsCount"] == 2
    assert len(reuse["findings"]) == 2


def test_sections_are_persisted_and_returned(client):
    company = client.post("/api/v1/companies", json={"name": "Sections Co"}).json()
    with patch("app.intelligence.report.generate_structured", return_value=_result(_payload(0))):
        response = client.post(f"/api/v1/companies/{company['id']}/intelligence/generate")

    assert response.status_code == 200
    sections = response.json()["sections"]
    assert sections["market_context"] == "Market context."
    assert sections["competitive_landscape"] == "Competitive landscape."
    assert sections["growth_diagnosis"] == "Growth diagnosis."
    assert sections["strategic_recommendations"] == "Strategic recommendations."
    assert sections["risks_and_assumptions"] == "Risks and assumptions."

    listed = client.get(f"/api/v1/companies/{company['id']}/reports").json()
    assert listed[0]["sections"] == sections


def test_force_refresh_versions_are_unique_and_findings_match_counts(db):
    company = make_company(db)
    results = [_result(_payload(count)) for count in (1, 2, 3, 4)]

    with patch("app.intelligence.report.generate_structured", side_effect=results):
        reports = [generate_intelligence_report(db, company.id)]
        reports.extend(generate_intelligence_report(db, company.id, force_refresh=True) for _ in range(3))

    assert [report.version for report in reports] == [1, 2, 3, 4]
    assert len({report.id for report in reports}) == 4
    for report in reports:
        findings = (
            db.execute(select(IntelligenceFinding).where(IntelligenceFinding.report_id == report.id))
            .scalars()
            .all()
        )
        assert len(findings) == report.findings_count
