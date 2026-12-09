"""Stage 6 analytics dashboard, strategy/execution and insight tests."""

from datetime import datetime, timedelta, timezone

from app.models import ExecutionTask, Workflow, WorkflowAudit, WorkflowFinding, WorkflowImprovement


def _company(client, name="A"):
    response = client.post("/api/v1/companies", json={"name": name})
    assert response.status_code == 201
    return response.json()


def _metric(client, company_id, **overrides):
    payload = {
        "name": "Weekly active teams",
        "category": "retention",
        "unit": "teams",
        "direction": "increase",
        "frequency": "weekly",
        "targetValue": 18,
        **overrides,
    }
    response = client.post(f"/api/v1/companies/{company_id}/metrics", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _observation(client, company_id, metric_id, start, end, value, **overrides):
    response = client.post(
        f"/api/v1/companies/{company_id}/metrics/{metric_id}/observations",
        json={
            "periodStart": start,
            "periodEnd": end,
            "value": value,
            "valueType": "actual",
            "source": "Product database",
            **overrides,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _experiment(client, company_id, **overrides):
    payload = {
        "name": "Activation test",
        "hypothesis": "Simpler onboarding raises activation.",
        "successMetric": "Activation rate",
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
        **overrides,
    }
    response = client.post(
        f"/api/v1/companies/{company_id}/experiments/{experiment_id}/results", json=payload
    )
    assert response.status_code == 201, response.text
    return response.json()


def _dashboard(client, company_id, query=""):
    response = client.get(f"/api/v1/companies/{company_id}/analytics/dashboard{query}")
    assert response.status_code == 200, response.text
    return response.json()


def _full_range():
    return "?from=2026-01-01T00:00:00Z&to=2026-12-10T23:59:59Z"


def _improvement_metric_setup(client, db, company_id):
    audit = WorkflowAudit(company_id=company_id, status="completed", summary="Seed", source="ai")
    db.add(audit)
    db.flush()
    workflow = Workflow(audit_id=audit.id, company_id=company_id, name="Inbound", category="sales_pipeline", status="supported")
    db.add(workflow)
    db.flush()
    finding = WorkflowFinding(
        audit_id=audit.id,
        workflow_id=workflow.id,
        company_id=company_id,
        category="slow_handoff",
        problem="Inbound replies are slow.",
        status="accepted",
        priority_score=70,
    )
    db.add(finding)
    db.flush()
    improvement = WorkflowImprovement(
        finding_id=finding.id,
        company_id=company_id,
        improvement_type="ownership_handoff",
        description="Assign a queue owner.",
        expected_benefit="Faster replies.",
        benefit_basis="hypothesis",
    )
    db.add(improvement)
    db.commit()
    db.refresh(improvement)
    # A past change date makes before/after observations possible.
    improvement.created_at = datetime(2026, 6, 1, tzinfo=timezone.utc)
    db.commit()
    metric = _metric(
        client,
        company_id,
        name="Reply time",
        unit="hours",
        direction="decrease",
        targetValue=2,
        workflowImprovementId=improvement.id,
    )
    _observation(client, company_id, metric["id"], "2026-05-01T00:00:00Z", "2026-05-31T00:00:00Z", 10)
    _observation(client, company_id, metric["id"], "2026-07-01T00:00:00Z", "2026-07-31T00:00:00Z", 6)
    return improvement


def _completed_execution_task(db, company_id, strategy_id):
    now = datetime(2026, 10, 1, tzinfo=timezone.utc)
    task = ExecutionTask(
        company_id=company_id,
        title="Deliver strategy work",
        status="completed",
        priority=4,
        source_type="strategy",
        source_id=strategy_id,
        created_at=now - timedelta(days=10),
        completed_at=now,
        due_date=now,
        estimated_effort_hours=8,
        actual_effort_hours=10,
    )
    db.add(task)
    db.commit()
    return task


def test_dashboard_connects_all_stages_without_confusing_progress_with_impact(client, db):
    company = _company(client)
    metric = _metric(client, company["id"])
    _observation(client, company["id"], metric["id"], "2026-01-01T00:00:00Z", "2026-01-31T00:00:00Z", 10)
    _observation(client, company["id"], metric["id"], "2026-02-01T00:00:00Z", "2026-02-28T00:00:00Z", 20)

    strategy = client.post(
        f"/api/v1/companies/{company['id']}/strategies",
        json={"title": "Faster activation", "objective": "Improve activation."},
    ).json()
    experiment = _experiment(client, company["id"], strategyId=strategy["id"])
    _result(client, company["id"], experiment["id"])
    _completed_execution_task(db, company["id"], strategy["id"])
    _improvement_metric_setup(client, db, company["id"])

    data = _dashboard(client, company["id"], _full_range())

    assert len(data["metricOverview"]) == 2
    primary = next(item for item in data["metricOverview"] if item["id"] == metric["id"])
    assert primary["currentValue"] == 20
    assert primary["changeInRange"] == 10
    assert primary["targetStatus"] == "met"
    trend = next(item for item in data["metricTrends"] if item["metricId"] == metric["id"])
    assert len(trend["points"]) == 2

    outcome = next(item for item in data["experiments"] if item["experimentId"] == experiment["id"])
    assert outcome["classification"] == "success"
    assert outcome["strategyId"] == strategy["id"]

    performance = next(item for item in data["strategies"] if item["strategyId"] == strategy["id"])
    assert performance["experimentCount"] == 1
    assert performance["successCount"] == 1
    assert performance["executionCompleted"] == 1
    assert performance["hasOutcomeEvidence"] is True

    assert data["execution"]["total"] == 1
    assert data["execution"]["completed"] == 1
    assert data["execution"]["averageDaysToComplete"] == 10
    assert data["execution"]["effortVarianceHours"] == 2

    improvement = data["workflowImprovements"][0]
    assert improvement["overallClassification"] == "improved"
    assert improvement["metrics"][0]["classification"] == "improved"
    assert improvement["metrics"][0]["baselineValue"] == 10
    assert improvement["metrics"][0]["latestValue"] == 6
    assert improvement["attributionConfidence"] in ("low", "medium")

    kinds = {insight["kind"] for insight in data["insights"]}
    assert "metric_improved" in kinds
    assert "experiment_success" in kinds
    assert "workflow_improvement_evidence" in kinds


def test_dashboard_is_company_scoped(client):
    a = _company(client, "A")
    b = _company(client, "B")
    metric = _metric(client, a["id"])
    _observation(client, a["id"], metric["id"], "2026-01-01T00:00:00Z", "2026-01-31T00:00:00Z", 10)

    data_a = _dashboard(client, a["id"], _full_range())
    data_b = _dashboard(client, b["id"], _full_range())
    assert len(data_a["metricOverview"]) == 1
    assert data_b["metricOverview"] == []
    assert data_b["metricTrends"] == []
    assert data_b["execution"]["total"] == 0


def test_date_range_filters_observations_and_trends(client):
    company = _company(client)
    metric = _metric(client, company["id"])
    for month, value in ((1, 10), (2, 20), (3, 30)):
        _observation(
            client,
            company["id"],
            metric["id"],
            f"2026-0{month}-01T00:00:00Z",
            f"2026-0{month}-28T00:00:00Z",
            value,
        )
    data = _dashboard(client, company["id"], "?from=2026-02-01T00:00:00Z&to=2026-02-28T23:59:59Z")
    trend = data["metricTrends"][0]
    assert [point["value"] for point in trend["points"]] == [20]
    overview = data["metricOverview"][0]
    assert overview["changeInRange"] is None
    assert overview["currentValue"] == 30  # current is all-time, not range-limited


def test_missing_measurement_data_is_reported_honestly(client):
    company = _company(client)
    _metric(client, company["id"])  # no observations
    _experiment(client, company["id"])  # no measurement
    client.post(
        f"/api/v1/companies/{company['id']}/growth-objectives",
        json={"objectiveType": "retention", "isPrimary": True},
    )

    data = _dashboard(client, company["id"], _full_range())
    kinds = {item["kind"] for item in data["missingData"]}
    assert "metric_without_observations" in kinds
    assert "experiment_without_measurement" in kinds
    assert "objective_without_metric" in kinds
    assert any(insight["kind"] == "measurement_gap" for insight in data["insights"])


def test_execution_delay_insight_is_operational_not_impact(client, db):
    company = _company(client)
    experiment = _experiment(client, company["id"])
    task = ExecutionTask(
        company_id=company["id"],
        title="Blocked delivery",
        status="blocked",
        priority=4,
        due_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    db.add(task)
    db.commit()

    data = _dashboard(client, company["id"], _full_range())
    delay = next(insight for insight in data["insights"] if insight["kind"] == "execution_delayed")
    assert delay["evidenceType"] == "operational"
    assert "not a business-impact measurement" in delay["limitations"]
    outcome = next(item for item in data["experiments"] if item["experimentId"] == experiment["id"])
    assert outcome["classification"] == "inconclusive"


def test_dashboard_calculations_are_deterministic(client):
    company = _company(client)
    metric = _metric(client, company["id"])
    _observation(client, company["id"], metric["id"], "2026-01-01T00:00:00Z", "2026-01-31T00:00:00Z", 10)
    _observation(client, company["id"], metric["id"], "2026-02-01T00:00:00Z", "2026-02-28T00:00:00Z", 20)
    first = _dashboard(client, company["id"], _full_range())
    second = _dashboard(client, company["id"], _full_range())
    first.pop("generatedAt")
    second.pop("generatedAt")
    assert first == second


def test_workflow_improvement_change_date_override(client, db):
    company = _company(client)
    _improvement_metric_setup(client, db, company["id"])
    response = client.get(
        f"/api/v1/companies/{company['id']}/analytics/workflow-improvements?changeDate=2026-06-01T00:00:00Z"
    )
    assert response.status_code == 200
    item = response.json()[0]
    assert item["overallClassification"] == "improved"
