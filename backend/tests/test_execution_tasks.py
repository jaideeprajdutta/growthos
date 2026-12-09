"""Stage 5 execution task tests: lifecycle, dependencies, sources, isolation."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import (
    ExecutionTask,
    ExecutionTaskActivity,
    User,
    Workflow,
    WorkflowAudit,
    WorkflowFinding,
    WorkflowImprovement,
    Workspace,
)


def _company(client, name="A"):
    response = client.post("/api/v1/companies", json={"name": name})
    assert response.status_code == 201
    return response.json()


def _task(client, company_id, **overrides):
    payload = {
        "title": "Ship the onboarding audit",
        "description": "Review the current onboarding steps.",
        "objective": "Reduce time to first value.",
        "expectedDeliverable": "A reviewed onboarding map.",
        "priority": 3,
        **overrides,
    }
    return client.post(f"/api/v1/companies/{company_id}/execution-tasks", json=payload)


def _status(client, company_id, task_id, status, expected_version, **extra):
    return client.post(
        f"/api/v1/companies/{company_id}/execution-tasks/{task_id}/status",
        json={"status": status, "expectedVersion": expected_version, **extra},
    )


def _move_to_in_progress(client, company_id, task_id, version):
    assert _status(client, company_id, task_id, "ready", version).status_code == 200
    response = _status(client, company_id, task_id, "in_progress", version + 1)
    assert response.status_code == 200
    return response.json()


def test_manual_task_lifecycle_with_activity_and_evidence(client, db, auth_user):
    company = _company(client)
    response = _task(
        client,
        company["id"],
        ownerUserId=auth_user.id,
        dueDate=(datetime.now(timezone.utc) + timedelta(days=5)).isoformat(),
        estimatedEffortHours=6,
    )
    assert response.status_code == 201, response.text
    task = response.json()
    assert task["status"] == "backlog"
    assert task["ownerName"] == "Test User"
    assert task["version"] == 1
    assert task["source"]["type"] == "manual"

    detail = client.get(f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}").json()
    assert [entry["kind"] for entry in detail["activity"]] == ["created"]

    updated = client.put(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}",
        json={"title": "Ship the reviewed onboarding audit", "priority": 5, "expectedVersion": 1},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    assert updated.json()["priority"] == 5

    in_progress = _move_to_in_progress(client, company["id"], task["id"], 2)
    assert in_progress["status"] == "in_progress"

    progress = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}/progress",
        json={
            "kind": "progress",
            "message": "Mapped the current onboarding flow.",
            "progressPercent": 50,
            "actualEffortHours": 2.5,
            "expectedVersion": 4,
        },
    )
    assert progress.status_code == 200
    assert progress.json()["progressPercent"] == 50
    assert progress.json()["actualEffortHours"] == 2.5

    completed = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}/complete",
        json={
            "completionNotes": "Onboarding map reviewed and handed to the product lead.",
            "actualEffortHours": 5,
            "evidence": [{"reference": "Onboarding map", "url": "https://example.com/map", "note": "Reviewed version"}],
            "expectedVersion": 5,
        },
    )
    assert completed.status_code == 200, completed.text
    body = completed.json()
    assert body["status"] == "completed"
    assert body["progressPercent"] == 100
    assert body["completedAt"] is not None
    assert body["evidence"][0]["reference"] == "Onboarding map"

    detail = client.get(f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}").json()
    kinds = [entry["kind"] for entry in detail["activity"]]
    assert "created" in kinds
    assert "updated" in kinds
    assert "status_changed" in kinds
    assert "progress" in kinds
    assert "completed" in kinds
    # Delivery is not business impact verification.
    completed_activity = next(entry for entry in detail["activity"] if entry["kind"] == "completed")
    assert completed_activity["metadata"]["impactVerified"] is False


def test_invalid_transitions_and_terminal_tasks_are_rejected(client):
    company = _company(client)
    task = _task(client, company["id"]).json()

    assert _status(client, company["id"], task["id"], "completed", 1, note="skip ahead").status_code == 422
    assert _status(client, company["id"], task["id"], "in_progress", 1).status_code == 422

    _move_to_in_progress(client, company["id"], task["id"], 1)
    completed = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}/complete",
        json={"completionNotes": "Delivered.", "expectedVersion": 3},
    )
    assert completed.status_code == 200
    edit = client.put(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}",
        json={"title": "Changed after completion", "expectedVersion": 4},
    )
    assert edit.status_code == 422
    assert _status(client, company["id"], task["id"], "in_progress", 4).status_code == 422


def test_assignment_only_to_active_workspace_members(client, db, auth_user):
    company = _company(client)
    members = client.get("/api/v1/workspace/members").json()
    assert [member["id"] for member in members] == [auth_user.id]

    other_workspace = Workspace(name="Other", slug="other-workspace")
    db.add(other_workspace)
    db.flush()
    outsider = User(workspace_id=other_workspace.id, display_name="Outsider", auth_provider="local", is_active=True)
    db.add(outsider)
    db.commit()

    response = _task(client, company["id"], ownerUserId=outsider.id)
    assert response.status_code == 422
    assert "active member" in response.json()["detail"]

    assigned = _task(client, company["id"], ownerUserId=auth_user.id)
    assert assigned.status_code == 201
    unassigned = client.put(
        f"/api/v1/companies/{company['id']}/execution-tasks/{assigned.json()['id']}",
        json={"ownerUserId": "", "expectedVersion": 1},
    )
    assert unassigned.status_code == 200
    assert unassigned.json()["ownerUserId"] is None


def test_dependencies_block_progress_and_prevent_cycles(client):
    company = _company(client)
    upstream = _task(client, company["id"], title="Upstream").json()
    downstream = _task(client, company["id"], title="Downstream").json()

    self_dependency = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{downstream['id']}/dependencies",
        json={"dependsOnTaskId": downstream["id"], "expectedVersion": 1},
    )
    assert self_dependency.status_code == 422

    linked = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{downstream['id']}/dependencies",
        json={"dependsOnTaskId": upstream["id"], "expectedVersion": 1},
    )
    assert linked.status_code == 200
    assert linked.json()["dependenciesSatisfied"] is False
    assert linked.json()["blockedBy"][0]["id"] == upstream["id"]

    cycle = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{upstream['id']}/dependencies",
        json={"dependsOnTaskId": downstream["id"], "expectedVersion": 1},
    )
    assert cycle.status_code == 422
    assert "cycle" in cycle.json()["detail"]

    blocked = _status(client, company["id"], downstream["id"], "ready", 2)
    assert blocked.status_code == 422
    assert "depends on incomplete work" in blocked.json()["detail"]

    _move_to_in_progress(client, company["id"], upstream["id"], 1)
    done = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{upstream['id']}/complete",
        json={"completionNotes": "Upstream delivered.", "expectedVersion": 3},
    )
    assert done.status_code == 200

    detail = client.get(f"/api/v1/companies/{company['id']}/execution-tasks/{downstream['id']}").json()
    assert detail["task"]["dependenciesSatisfied"] is True
    assert any(entry["kind"] == "dependency_completed" for entry in detail["activity"])
    assert _status(client, company["id"], downstream["id"], "ready", 2).status_code == 200

    # An in-progress task cannot gain a new incomplete dependency.
    third = _task(client, company["id"], title="Third").json()
    started = _status(client, company["id"], downstream["id"], "in_progress", 3)
    assert started.status_code == 200
    rejected = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{downstream['id']}/dependencies",
        json={"dependsOnTaskId": third["id"], "expectedVersion": 4},
    )
    assert rejected.status_code == 422
    assert "backlog or blocked" in rejected.json()["detail"]


def test_source_conversion_is_idempotent_and_survives_source_deletion(client, db):
    company = _company(client)
    strategy = client.post(
        f"/api/v1/companies/{company['id']}/strategies",
        json={"title": "Execution source strategy", "objective": "Make the source link real."},
    ).json()
    experiment = client.post(
        f"/api/v1/companies/{company['id']}/experiments",
        json={"name": "Execution source experiment", "hypothesis": "A specific source-linked hypothesis."},
    ).json()
    audit = WorkflowAudit(company_id=company["id"], status="completed", summary="Seed", source="ai")
    db.add(audit)
    db.flush()
    workflow = Workflow(audit_id=audit.id, company_id=company["id"], name="Seed workflow", category="sales_pipeline", status="supported")
    db.add(workflow)
    db.flush()
    finding = WorkflowFinding(
        audit_id=audit.id,
        workflow_id=workflow.id,
        company_id=company["id"],
        category="slow_handoff",
        problem="Seed workflow finding",
        priority_score=72,
    )
    db.add(finding)
    db.flush()
    improvement = WorkflowImprovement(
        finding_id=finding.id,
        company_id=company["id"],
        improvement_type="automation",
        description="Seed workflow improvement",
    )
    db.add(improvement)
    db.commit()
    db.refresh(finding)
    db.refresh(improvement)

    cases = [
        ("strategy", strategy["id"]),
        ("experiment", experiment["id"]),
        ("workflow_finding", finding.id),
        ("workflow_improvement", improvement.id),
    ]
    for source_type, source_id in cases:
        first = client.post(
            f"/api/v1/companies/{company['id']}/execution-tasks/from-source",
            json={"sourceType": source_type, "sourceId": source_id},
        )
        assert first.status_code == 200, first.text
        assert first.json()["created"] is True
        task_id = first.json()["task"]["id"]
        assert first.json()["task"]["source"]["type"] == source_type
        second = client.post(
            f"/api/v1/companies/{company['id']}/execution-tasks/from-source",
            json={"sourceType": source_type, "sourceId": source_id},
        )
        assert second.status_code == 200
        assert second.json()["created"] is False
        assert second.json()["task"]["id"] == task_id

    strategy_task = client.get(
        f"/api/v1/companies/{company['id']}/execution-tasks"
    ).json()
    linked = next(task for task in strategy_task if task["source"]["type"] == "strategy")
    assert linked["source"]["available"] is True
    strategy_detail = client.get(f"/api/v1/companies/{company['id']}/strategies/{strategy['id']}").json()
    assert strategy_detail["strategy"]["executionTaskCount"] == 1
    assert strategy_detail["strategy"]["openExecutionTaskCount"] == 1
    experiment_detail = client.get(f"/api/v1/companies/{company['id']}/experiments/{experiment['id']}").json()
    assert experiment_detail["experiment"]["executionTaskCount"] == 1
    finding_detail = client.get(
        f"/api/v1/companies/{company['id']}/workflow-audits/{audit.id}/findings/{finding.id}"
    ).json()
    assert finding_detail["executionTaskCount"] == 1
    assert client.delete(f"/api/v1/companies/{company['id']}/strategies/{strategy['id']}").status_code == 204
    after = client.get(f"/api/v1/companies/{company['id']}/execution-tasks/{linked['id']}").json()
    assert after["task"]["source"]["available"] is False
    assert after["task"]["source"]["label"]
    listed_after = client.get(f"/api/v1/companies/{company['id']}/execution-tasks").json()
    assert next(item for item in listed_after if item["id"] == linked["id"])["source"]["available"] is False


def test_source_conversion_requires_a_real_company_source(client):
    company = _company(client)
    response = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/from-source",
        json={"sourceType": "strategy", "sourceId": "does-not-exist"},
    )
    assert response.status_code == 404


def test_optimistic_concurrency_prevents_silent_overwrite(client):
    company = _company(client)
    task = _task(client, company["id"]).json()
    first = client.put(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}",
        json={"title": "First writer", "expectedVersion": 1},
    )
    assert first.status_code == 200
    second = client.put(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}",
        json={"title": "Second writer", "expectedVersion": 1},
    )
    assert second.status_code == 409
    stored = client.get(f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}").json()
    assert stored["task"]["title"] == "First writer"


def test_company_isolation_and_filters(client, db):
    a = _company(client, "A")
    b = _company(client, "B")
    overdue = _task(
        client,
        a["id"],
        title="Overdue item",
        priority=5,
        dueDate=(datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
    ).json()
    _task(client, a["id"], title="Second item", priority=2)

    assert client.get(f"/api/v1/companies/{b['id']}/execution-tasks").json() == []
    assert client.get(f"/api/v1/companies/{b['id']}/execution-tasks/{overdue['id']}").status_code == 404
    assert (
        client.put(
            f"/api/v1/companies/{b['id']}/execution-tasks/{overdue['id']}",
            json={"title": "Cross-company write"},
        ).status_code
        == 404
    )

    only_overdue = client.get(f"/api/v1/companies/{a['id']}/execution-tasks?overdue=true").json()
    assert [task["id"] for task in only_overdue] == [overdue["id"]]
    searched = client.get(f"/api/v1/companies/{a['id']}/execution-tasks?search=Second").json()
    assert [task["title"] for task in searched] == ["Second item"]
    by_priority = client.get(f"/api/v1/companies/{a['id']}/execution-tasks").json()
    assert by_priority[0]["priority"] == 5

    summary = client.get(f"/api/v1/companies/{a['id']}/execution-tasks/summary").json()
    assert summary["total"] == 2
    assert summary["overdue"] == 1
    assert summary["byStatus"]["backlog"] == 2


def test_blocker_progress_and_delete_history_rules(client, db):
    company = _company(client)
    task = _task(client, company["id"]).json()

    blocked = client.post(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}/progress",
        json={"kind": "blocker", "message": "Waiting for legal review.", "expectedVersion": 1},
    )
    assert blocked.status_code == 200
    assert blocked.json()["status"] == "blocked"
    assert blocked.json()["blockerReason"] == "Waiting for legal review."

    deletion = client.delete(f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}")
    assert deletion.status_code == 422
    assert "Cancel it" in deletion.json()["detail"]

    cancelled = _status(client, company["id"], task["id"], "cancelled", 2)
    assert cancelled.status_code == 200
    assert cancelled.json()["cancelledAt"] is not None

    simple = _task(client, company["id"], title="Mistaken entry").json()
    assert client.delete(f"/api/v1/companies/{company['id']}/execution-tasks/{simple['id']}").status_code == 204
    assert db.execute(select(ExecutionTask).where(ExecutionTask.id == simple["id"])).scalars().all() == []


def test_activity_history_is_immutable_across_updates(client, db):
    company = _company(client)
    task = _task(client, company["id"]).json()
    client.put(
        f"/api/v1/companies/{company['id']}/execution-tasks/{task['id']}",
        json={"description": "A much clearer description.", "expectedVersion": 1},
    )
    activities = db.execute(
        select(ExecutionTaskActivity).where(ExecutionTaskActivity.task_id == task["id"])
    ).scalars().all()
    assert {entry.kind for entry in activities} == {"created", "updated"}
    created = next(entry for entry in activities if entry.kind == "created")
    # The original creation entry is untouched by the later update.
    assert "Created task" in created.message
