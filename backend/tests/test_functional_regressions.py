"""Regression tests for functional defects found during the module audit."""

import pytest
from sqlalchemy import func, select

from app.models import Evidence, Experiment, OpportunityEvidence, ResearchRun
from app.models.base import utc_now
from app.opportunities import scoring
from app.research.crawler import _same_host
from app.research.url_safety import UnsafeUrlError, is_safe_url


def _create_company(client, name="Regression Co"):
    response = client.post("/api/v1/companies", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def _create_opportunity(client, company_id, **overrides):
    payload = {
        "title": "Tighten onboarding",
        "description": "Reduce setup friction.",
        "confidence": 80,
        "effort": 3,
        "status": "proposed",
    }
    payload.update(overrides)
    response = client.post(f"/api/v1/companies/{company_id}/opportunities", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _create_running_experiment(client, company_id):
    created = client.post(
        f"/api/v1/companies/{company_id}/experiments",
        json={"hypothesis": "Shortening setup raises activation."},
    )
    assert created.status_code == 201, created.text
    experiment = created.json()
    for status in ("approved", "running", "completed"):
        response = client.post(
            f"/api/v1/companies/{company_id}/experiments/{experiment['id']}/status",
            json={"status": status},
        )
        assert response.status_code == 200, response.text
    return experiment


def test_experiments_cannot_be_created_outside_the_validated_start(client):
    company = _create_company(client)
    for status in ("running", "completed", "cancelled"):
        response = client.post(
            f"/api/v1/companies/{company['id']}/experiments",
            json={"hypothesis": "Bypass approval", "status": status},
        )
        assert response.status_code == 422, (status, response.text)


def test_deleting_an_opportunity_detaches_experiments_and_removes_links(client, db):
    company = _create_company(client, "Delete Co")
    opportunity = _create_opportunity(client, company["id"])

    run = ResearchRun(company_id=company["id"], source_url="https://example.com", status="completed")
    db.add(run)
    db.flush()
    evidence = Evidence(
        run_id=run.id,
        company_id=company["id"],
        source_url="https://example.com/",
        source_type="website",
        dimension="website",
        collected_at=utc_now(),
    )
    db.add(evidence)
    db.flush()
    db.add(OpportunityEvidence(opportunity_id=opportunity["id"], evidence_id=evidence.id))
    experiment = Experiment(company_id=company["id"], opportunity_id=opportunity["id"], hypothesis="Keep me")
    db.add(experiment)
    db.commit()

    response = client.delete(f"/api/v1/companies/{company['id']}/opportunities/{opportunity['id']}")
    assert response.status_code == 204, response.text
    db.expire_all()

    assert db.execute(
        select(func.count()).select_from(OpportunityEvidence).where(
            OpportunityEvidence.opportunity_id == opportunity["id"]
        )
    ).scalar_one() == 0
    detached = db.execute(select(Experiment).where(Experiment.id == experiment.id)).scalar_one()
    assert detached.opportunity_id is None


def test_outcome_review_requires_an_actual_measurement(client):
    company = _create_company(client, "Learning Co")
    experiment = _create_running_experiment(client, company["id"])
    base = f"/api/v1/companies/{company['id']}/experiments/{experiment['id']}"

    blocked = client.post(base + "/learning", json={"outcome": "successful"})
    assert blocked.status_code == 422
    assert "measurement" in blocked.json()["detail"].lower()

    measured = client.post(
        base + "/results",
        json={
            "baselineValue": 10,
            "observedValue": 8,
            "targetValue": 9,
            "direction": "decrease",
        },
    )
    assert measured.status_code == 201, measured.text
    learned = client.post(base + "/learning", json={"outcome": "successful", "metTarget": True})
    assert learned.status_code == 201, learned.text


def test_csv_preview_rejects_non_finite_numbers(client):
    company = _create_company(client, "CSV Finite Co")
    experiment = client.post(
        f"/api/v1/companies/{company['id']}/experiments",
        json={"hypothesis": "CSV validation"},
    ).json()
    base = f"/api/v1/companies/{company['id']}/experiments/{experiment['id']}"

    for value in ("nan", "inf", "-inf", "Infinity"):
        preview = client.post(
            base + "/results/preview-csv",
            json={"csv": f"baseline,observed,target\n10,{value},12\n"},
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["rows"] == [], value
        assert any("finite" in error for error in preview.json()["errors"]), preview.json()

    # Send the non-standard JSON literal directly: httpx refuses to encode NaN,
    # but a non-JavaScript client could still transmit it.
    imported = client.post(
        base + "/results/import",
        content='{"rows":[{"baselineValue":10,"observedValue":NaN,"targetValue":12}]}',
        headers={"Content-Type": "application/json"},
    )
    assert imported.status_code == 422, imported.text


def test_measurement_and_experiment_dates_accept_mixed_awareness(client):
    company = _create_company(client, "Dates Co")
    created = client.post(
        f"/api/v1/companies/{company['id']}/experiments",
        json={
            "hypothesis": "Mixed datetime awareness",
            "startDate": "2026-11-10T00:00:00",
            "endDate": "2026-11-24T00:00:00Z",
        },
    )
    assert created.status_code == 201, created.text
    experiment = created.json()
    base = f"/api/v1/companies/{company['id']}/experiments/{experiment['id']}"

    reversed_dates = client.post(
        base + "/results",
        json={
            "outcome": "recorded",
            "measurementStart": "2026-11-24T00:00:00Z",
            "measurementEnd": "2026-11-10T00:00:00",
        },
    )
    assert reversed_dates.status_code == 422, reversed_dates.text


def test_opportunity_handoff_handles_multiple_linked_experiments(client, db):
    company = _create_company(client, "Handoff Co")
    opportunity = _create_opportunity(client, company["id"])
    for hypothesis in ("First", "Second"):
        db.add(Experiment(company_id=company["id"], opportunity_id=opportunity["id"], hypothesis=hypothesis))
    db.commit()

    response = client.post(
        f"/api/v1/companies/{company['id']}/opportunities/{opportunity['id']}/experiments"
    )
    assert response.status_code == 409, response.text


def test_invalid_port_is_rejected_without_a_server_error():
    with pytest.raises(UnsafeUrlError):
        is_safe_url("https://example.com:99999")


def test_crawler_treats_www_and_apex_as_the_same_host():
    assert _same_host("https://example.com", "https://www.example.com/about")
    assert not _same_host("https://example.com", "https://other.example")


def test_execution_action_created_as_executed_has_a_timestamp(client):
    company = _create_company(client, "Execution Co")
    response = client.post(
        f"/api/v1/companies/{company['id']}/execution-actions",
        json={"title": "Already executed", "status": "executed"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["executedAt"] is not None


def test_opportunity_score_follows_recorded_inputs(client):
    company = _create_company(client, "Scoring Co")
    opportunity = _create_opportunity(
        client, company["id"], confidence=80, effort=3, status="approved"
    )
    assert opportunity["priorityScore"] == 63

    updated = client.put(
        f"/api/v1/companies/{company['id']}/opportunities/{opportunity['id']}",
        json={"confidence": 100},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["priorityScore"] == 71
    assert updated.json()["priorityScore"] == scoring.score_opportunity(
        type("O", (), {"confidence": 100, "effort": 3, "status": "approved", "outcome_adjustment": 0})()
    )
