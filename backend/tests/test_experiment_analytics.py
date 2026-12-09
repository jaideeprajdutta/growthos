"""Stage 6 deterministic experiment outcome tests."""


def _company(client, name="A"):
    response = client.post("/api/v1/companies", json={"name": name})
    assert response.status_code == 201
    return response.json()


def _experiment(client, company_id, **overrides):
    payload = {
        "name": "Checkout conversion test",
        "hypothesis": "A shorter checkout will convert more trial users.",
        "successMetric": "Checkout conversion rate",
        **overrides,
    }
    response = client.post(f"/api/v1/companies/{company_id}/experiments", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _result(client, company_id, experiment_id, **overrides):
    payload = {
        "baselineValue": 10,
        "observedValue": 25,
        "targetValue": 20,
        "direction": "increase",
        "measurementStart": "2026-01-01T00:00:00Z",
        "measurementEnd": "2026-01-31T00:00:00Z",
        "dataSource": "user_entered",
        "sourceName": "Checkout dashboard",
        **overrides,
    }
    response = client.post(
        f"/api/v1/companies/{company_id}/experiments/{experiment_id}/results", json=payload
    )
    assert response.status_code == 201, response.text
    return response.json()


def _outcome(client, company_id, experiment_id):
    response = client.get(f"/api/v1/companies/{company_id}/analytics/experiments")
    assert response.status_code == 200
    return next(item for item in response.json() if item["experimentId"] == experiment_id)


def test_target_met_is_success(client):
    company = _company(client)
    experiment = _experiment(client, company["id"])
    _result(client, company["id"], experiment["id"], observedValue=25, targetValue=20)
    outcome = _outcome(client, company["id"], experiment["id"])
    assert outcome["classification"] == "success"
    assert outcome["criteria"]["metTarget"] is True
    assert outcome["confidence"] > 0.4


def test_target_missed_and_worse_than_baseline_is_failure(client):
    company = _company(client)
    experiment = _experiment(client, company["id"])
    _result(client, company["id"], experiment["id"], baselineValue=10, observedValue=5, targetValue=20)
    outcome = _outcome(client, company["id"], experiment["id"])
    assert outcome["classification"] == "failure"
    assert outcome["criteria"]["metTarget"] is False


def test_target_missed_but_improved_is_inconclusive(client):
    company = _company(client)
    experiment = _experiment(client, company["id"])
    _result(client, company["id"], experiment["id"], baselineValue=10, observedValue=15, targetValue=20)
    outcome = _outcome(client, company["id"], experiment["id"])
    assert outcome["classification"] == "inconclusive"
    assert "improved over the baseline" in outcome["criteria"]["reason"]


def test_missing_target_or_measurement_is_inconclusive(client):
    company = _company(client)
    no_target = _experiment(client, company["id"], name="No target")
    _result(client, company["id"], no_target["id"], targetValue=None)
    assert _outcome(client, company["id"], no_target["id"])["classification"] == "inconclusive"

    no_measurement = _experiment(client, company["id"], name="No measurement")
    outcome = _outcome(client, company["id"], no_measurement["id"])
    assert outcome["classification"] == "inconclusive"
    assert outcome["observedValue"] is None
    assert "No numeric observed value" in outcome["criteria"]["reason"]


def test_execution_completion_does_not_make_an_experiment_successful(client):
    company = _company(client)
    experiment = _experiment(client, company["id"], name="Execution only")
    converted = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/from-source",
        json={"sourceType": "experiment", "sourceId": experiment["id"]},
    ).json()
    task = converted["task"]
    version = task["version"]
    for status in ("ready", "in_progress"):
        response = client.post(
            f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}/status",
            json={"status": status, "expectedVersion": version},
        )
        assert response.status_code == 200, response.text
        version = response.json()["version"]
    completed = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}/complete",
        json={"completionNotes": "All planned work delivered.", "expectedVersion": version},
    )
    assert completed.status_code == 200

    outcome = _outcome(client, company["id"], experiment["id"])
    assert outcome["classification"] == "inconclusive"
    assert outcome["executionCompletedCount"] == 1
    assert "execution" not in outcome["criteria"]["rule"].lower()


def test_outcome_snapshot_is_idempotent_and_keeps_history(client):
    company = _company(client)
    experiment = _experiment(client, company["id"])
    _result(client, company["id"], experiment["id"])
    first = client.post(
        f"/api/v1/companies/{company['id']}/analytics/experiments/{experiment['id']}/outcome"
    )
    assert first.status_code == 200
    assert first.json()["created"] is True
    second = client.post(
        f"/api/v1/companies/{company['id']}/analytics/experiments/{experiment['id']}/outcome"
    )
    assert second.json()["created"] is False
    assert second.json()["outcome"]["id"] == first.json()["outcome"]["id"]
    history = client.get(
        f"/api/v1/companies/{company['id']}/analytics/experiments/{experiment['id']}/outcomes"
    ).json()
    assert len(history) == 1
    assert history[0]["classification"] == "success"


def test_manual_learning_does_not_override_the_deterministic_classification(client, db):
    from app.models import ExperimentLearning

    company = _company(client)
    experiment = _experiment(client, company["id"])
    _result(client, company["id"], experiment["id"], baselineValue=10, observedValue=12, targetValue=20)
    # A human can record a learning, but the criteria check stays authoritative.
    db.add(
        ExperimentLearning(
            company_id=company["id"],
            experiment_id=experiment["id"],
            outcome="successful",
            what_changed="Looks better.",
            recorded_by="Test User",
        )
    )
    db.commit()
    outcome = _outcome(client, company["id"], experiment["id"])
    assert outcome["classification"] == "inconclusive"
    assert "does not override" in outcome["limitations"]


def test_outcome_is_company_scoped(client):
    a = _company(client, "A")
    b = _company(client, "B")
    experiment = _experiment(client, a["id"])
    _result(client, a["id"], experiment["id"])
    response = client.post(
        f"/api/v1/companies/{b['id']}/analytics/experiments/{experiment['id']}/outcome"
    )
    assert response.status_code == 404
