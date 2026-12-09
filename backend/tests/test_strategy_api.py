"""Stage 3 strategy API tests: CRUD, version history, handoff and isolation."""

from unittest.mock import patch

from sqlalchemy import select

from app.models import DiagnosticFinding, DiagnosticRun, Evidence, Experiment, GrowthStrategy, ResearchRun, StrategyVersion, utc_now
from app.strategies.engine import GenerationResult


def _company(client, name="A"):
    response = client.post("/api/v1/companies", json={"name": name})
    assert response.status_code == 201
    return response.json()


def _diagnosis(db, company_id, dimension="conversion"):
    run = DiagnosticRun(company_id=company_id, summary="Onboarding friction.")
    db.add(run)
    db.flush()
    finding = DiagnosticFinding(
        run_id=run.id,
        company_id=company_id,
        dimension=dimension,
        problem_statement="Too many onboarding steps.",
        description="Five steps before first value.",
        category="confirmed_issue",
        confidence=0.6,
        evidence_ids=[],
    )
    db.add(finding)
    db.commit()
    db.refresh(finding)
    return finding


def _evidence(db, company_id, statement="Onboarding takes five steps."):
    run = ResearchRun(company_id=company_id, source_url="https://example.com")
    db.add(run)
    db.flush()
    evidence = Evidence(
        run_id=run.id,
        company_id=company_id,
        source_url="https://example.com/onboarding",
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


def _create(client, company_id, **overrides):
    payload = {
        "title": "Shorten onboarding",
        "objective": "Reach first value sooner.",
        "targetSegment": "New workspaces",
        "growthMechanism": "Move optional steps after activation.",
        "growthLever": "conversion",
        "supportingDiagnosis": "Five steps before first value.",
        "expectedImpact": "Higher activation share, measured not projected.",
        "impact": 4,
        "confidence": 0.6,
        "urgency": 4,
        "effort": 2,
        "cost": 1,
        "timeToLearnDays": 14,
        **overrides,
    }
    return client.post(f"/api/v1/companies/{company_id}/strategies", json=payload)


def test_strategy_lifecycle_with_version_history_and_experiment_handoff(client, db):
    company = _company(client)
    finding = _diagnosis(db, company["id"])

    created = _create(client, company["id"], diagnosticFindingId=finding.id)
    assert created.status_code == 201
    body = created.json()
    assert body["priorityScore"] > 0
    assert body["priorityBreakdown"]["formula"]
    assert body["version"] == 1
    assert body["source"] == "manual"

    listed = client.get(f"/api/v1/companies/{company['id']}/strategies").json()
    assert [item["id"] for item in listed] == [body["id"]]

    updated = client.put(
        f"/api/v1/companies/{company['id']}/strategies/{body['id']}",
        json={"objective": "Reach first value in the first session.", "note": "Clarified after review"},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    versions = client.get(
        f"/api/v1/companies/{company['id']}/strategies/{body['id']}/versions"
    ).json()
    assert len(versions) == 1
    assert versions[0]["changeReason"] == "Clarified after review"
    assert versions[0]["snapshot"]["objective"] == "Reach first value sooner."

    experiment_response = client.post(
        f"/api/v1/companies/{company['id']}/strategies/{body['id']}/experiments", json={}
    )
    assert experiment_response.status_code == 201
    experiment = experiment_response.json()
    assert experiment["strategyId"] == body["id"]
    assert experiment["design"] is not None
    assert experiment["design"]["evidenceIds"] == []
    duplicate = client.post(
        f"/api/v1/companies/{company['id']}/strategies/{body['id']}/experiments", json={}
    )
    assert duplicate.status_code == 409

    detail = client.get(f"/api/v1/companies/{company['id']}/strategies/{body['id']}").json()
    assert detail["strategy"]["experimentCount"] == 1
    assert detail["experiments"][0]["id"] == experiment["id"]

    deleted = client.delete(f"/api/v1/companies/{company['id']}/strategies/{body['id']}")
    assert deleted.status_code == 204
    assert db.execute(select(GrowthStrategy)).scalars().all() == []
    assert db.execute(select(StrategyVersion)).scalars().all() == []
    kept = db.execute(select(Experiment)).scalars().one()
    assert kept.strategy_id is None  # work is preserved, only detached


def test_strategy_rejects_foreign_evidence_and_finding(client, db):
    company = _company(client, "A")
    other = _company(client, "B")
    foreign_evidence = _evidence(db, other["id"])
    foreign_finding = _diagnosis(db, other["id"])

    evidence_response = _create(client, company["id"], evidenceIds=[foreign_evidence.id])
    assert evidence_response.status_code == 422
    finding_response = _create(client, company["id"], diagnosticFindingId=foreign_finding.id)
    assert finding_response.status_code == 422


def test_strategy_routes_are_company_scoped(client, db):
    a = _company(client, "A")
    b = _company(client, "B")
    created = _create(client, a["id"]).json()

    assert client.get(f"/api/v1/companies/{b['id']}/strategies").json() == []
    assert client.get(f"/api/v1/companies/{b['id']}/strategies/{created['id']}").status_code == 404
    assert (
        client.put(
            f"/api/v1/companies/{b['id']}/strategies/{created['id']}", json={"status": "active"}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/companies/{b['id']}/strategies/{created['id']}").status_code == 404


def test_generation_endpoint_reports_partial_success(client, db):
    company = _company(client)
    finding = _diagnosis(db, company["id"])
    strategy = GrowthStrategy(
        company_id=company["id"],
        diagnostic_finding_id=finding.id,
        title="Generated one",
        objective="Objective",
        growth_lever="conversion",
        impact=4,
        confidence=0.6,
        urgency=4,
        effort=2,
        cost=1,
        time_to_learn_days=14,
        priority_score=70,
        priority_breakdown={"score": 70},
        status="proposed",
        source="ai",
        version=1,
    )
    db.add(strategy)
    db.commit()
    db.refresh(strategy)
    outcome = GenerationResult(
        generation_id="gen-1",
        status="partial",
        created=1,
        skipped=1,
        experiments_created=1,
        rejected=[{"kind": "experiment", "title": "Vague test", "reason": "Hypothesis is too vague."}],
        strategies=[strategy],
        model="test-model",
    )
    with patch("app.api.v1.strategies.generate_strategies", return_value=outcome):
        response = client.post(f"/api/v1/companies/{company['id']}/strategies/generate")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "partial"
    assert body["created"] == 1
    assert body["experimentsCreated"] == 1
    assert body["rejected"][0]["reason"] == "Hypothesis is too vague."
    assert body["strategies"][0]["id"] == strategy.id
    assert body["model"] == "test-model"
