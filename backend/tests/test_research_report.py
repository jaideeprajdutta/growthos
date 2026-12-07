"""Run-scoped intelligence reports: citations, limits, failures, idempotency."""

import pytest
from sqlalchemy import select

from app.ai.client import AIError, Usage
from app.models import Evidence, IntelligenceFinding, IntelligenceReport, ResearchRun
from app.research.report import (
    MAX_EVIDENCE_RECORDS,
    ReportGenerationError,
    ReportValidationError,
    SECTION_NAMES,
    collect_evidence,
    generate_run_report,
)
from tests.helpers import make_company


class FakeAIClient:
    provider = "fake"

    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def generate_json(self, schema, prompt, system_prompt=None, timeout=60.0):
        self.calls += 1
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
