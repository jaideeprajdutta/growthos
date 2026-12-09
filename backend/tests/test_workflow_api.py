"""Stage 4 Workflow Audit API tests: generation contract, reads, updates and scoping."""

from unittest.mock import patch

from sqlalchemy import select

from app.ai.client import AIError, StructuredResult, Usage
from app.models import Evidence, ResearchRun, WorkflowFinding, utc_now
from app.workflows.engine import (
    FindingPayload,
    ImprovementPayload,
    StepPayload,
    WorkflowAuditPayload,
    WorkflowPayload,
)


def _company(client, name="A"):
    response = client.post("/api/v1/companies", json={"name": name})
    assert response.status_code == 201
    return response.json()


def _evidence(db, company_id, statement="The team follows up with inbound leads by email."):
    run = ResearchRun(company_id=company_id, source_url="https://example.com")
    db.add(run)
    db.flush()
    evidence = Evidence(
        run_id=run.id,
        company_id=company_id,
        source_url="https://example.com/contact",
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


def _payload(evidence_id):
    return WorkflowAuditPayload(
        summary="Inbound handling was mapped from the contact page.",
        workflows=[
            WorkflowPayload(
                name="Inbound lead qualification",
                category="lead_capture_qualification",
                objective="Turn inbound interest into a reply.",
                trigger="A prospect submits the form.",
                expected_outcome="A prospect receives a reply.",
                status="supported",
                confidence=0.8,
                rationale="Mapped from the contact page.",
                evidence_ids=[evidence_id],
                steps=[
                    StepPayload(
                        name="Reply to inbound form",
                        description="The team reads the form and replies by email.",
                        owner_role="Founder",
                        tools=["Email"],
                        inputs=["Submitted form"],
                        outputs=["Email reply"],
                        handoff_to="Prospect",
                        automation_level="manual",
                        evidence_ids=[evidence_id],
                        inferred=False,
                    )
                ],
                findings=[
                    FindingPayload(
                        category="slow_handoff",
                        problem="Inbound replies depend on one person reading email.",
                        step_name="Reply to inbound form",
                        business_impact="Prospects wait when the founder is busy.",
                        affected_stakeholders=["Founder", "Prospect"],
                        root_cause_hypothesis="Ownership of the shared queue is unclear.",
                        confidence=0.8,
                        evidence_limitations="Only public website evidence.",
                        validation_method="Track submission-to-reply time for two weeks.",
                        dependencies=["Shared inbox"],
                        impact=4,
                        urgency=4,
                        frequency_scale=3,
                        effort=2,
                        time_to_validate_days=14,
                        evidence_ids=[evidence_id],
                        improvements=[
                            ImprovementPayload(
                                improvement_type="ownership_handoff",
                                description="Give the inbound queue a named owner and a daily slot.",
                                expected_benefit="Shorter reply time.",
                                benefit_basis="hypothesis",
                                effort=2,
                                success_measure="Median submission-to-reply time.",
                            )
                        ],
                    )
                ],
            )
        ],
    )


def _generate(client, db, company_id):
    evidence = _evidence(db, company_id)
    ai_result = StructuredResult(_payload(evidence.id), Usage(5, 5, "test-model"), "test-model")
    with patch("app.workflows.engine.generate_structured", return_value=ai_result):
        response = client.post(f"/api/v1/companies/{company_id}/workflow-audits/generate")
    assert response.status_code == 200, response.text
    return response.json()


def test_generation_contract_and_full_read_surface(client, db):
    company = _company(client)
    generated = _generate(client, db, company["id"])

    assert generated["reused"] is False
    assert generated["workflows"] == 9
    assert generated["supportedWorkflows"] == 1
    assert generated["findings"] == 1
    assert generated["improvements"] == 1
    audit_id = generated["audit"]["id"]
    assert generated["audit"]["counts"]["steps"] == 1
    assert generated["audit"]["status"] == "completed"

    listed = client.get(f"/api/v1/companies/{company['id']}/workflow-audits").json()
    assert [item["id"] for item in listed] == [audit_id]

    detail = client.get(f"/api/v1/companies/{company['id']}/workflow-audits/{audit_id}").json()
    assert len(detail["workflows"]) == 9
    assert len(detail["findings"]) == 1
    assert detail["findings"][0]["improvements"][0]["improvementType"] == "ownership_handoff"

    workflows = client.get(f"/api/v1/companies/{company['id']}/workflow-audits/{audit_id}/workflows").json()
    mapped = next(item for item in workflows if item["category"] == "lead_capture_qualification")
    assert mapped["steps"][0]["sequence"] == 1
    assert mapped["findingCount"] == 1

    findings = client.get(f"/api/v1/companies/{company['id']}/workflow-audits/{audit_id}/findings").json()
    assert len(findings) == 1
    finding_id = findings[0]["id"]
    one = client.get(
        f"/api/v1/companies/{company['id']}/workflow-audits/{audit_id}/findings/{finding_id}"
    ).json()
    assert one["priorityScore"] == findings[0]["priorityScore"]

    updated = client.put(
        f"/api/v1/companies/{company['id']}/workflow-audits/{audit_id}/findings/{finding_id}",
        json={"status": "accepted"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "accepted"
    assert db.execute(select(WorkflowFinding).where(WorkflowFinding.id == finding_id)).scalars().one().status == "accepted"


def test_audit_routes_are_company_scoped(client, db):
    a = _company(client, "A")
    b = _company(client, "B")
    generated = _generate(client, db, a["id"])
    audit_id = generated["audit"]["id"]

    assert client.get(f"/api/v1/companies/{b['id']}/workflow-audits").json() == []
    assert client.get(f"/api/v1/companies/{b['id']}/workflow-audits/{audit_id}").status_code == 404
    assert (
        client.get(f"/api/v1/companies/{b['id']}/workflow-audits/{audit_id}/workflows").status_code
        == 404
    )


def test_invalid_finding_status_is_rejected(client, db):
    company = _company(client)
    generated = _generate(client, db, company["id"])
    audit_id = generated["audit"]["id"]
    finding_id = client.get(
        f"/api/v1/companies/{company['id']}/workflow-audits/{audit_id}/findings"
    ).json()[0]["id"]

    response = client.put(
        f"/api/v1/companies/{company['id']}/workflow-audits/{audit_id}/findings/{finding_id}",
        json={"status": "done"},
    )
    assert response.status_code == 422


def test_ai_failure_returns_503_and_persists_nothing(client, db):
    company = _company(client)
    _evidence(db, company["id"])
    with patch("app.workflows.engine.generate_structured", side_effect=AIError("No AI provider is configured.")):
        response = client.post(f"/api/v1/companies/{company['id']}/workflow-audits/generate")
    assert response.status_code == 503
    assert "No AI provider" in response.json()["detail"]
    assert client.get(f"/api/v1/companies/{company['id']}/workflow-audits").json() == []
