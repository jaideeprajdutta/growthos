"""Stage 6 metric and observation tests."""

from datetime import datetime, timezone

import pytest

from app.core.exceptions import DomainValidationError
from app.models import MetricObservation, User, Workspace
from app.repositories import metric_repository
from app.schemas.metrics import ObservationCreate


def _company(client, name="A"):
    response = client.post("/api/v1/companies", json={"name": name})
    assert response.status_code == 201
    return response.json()


def _metric(client, company_id, **overrides):
    payload = {
        "name": "Weekly active teams",
        "description": "Teams with at least one active member in the week.",
        "category": "retention",
        "unit": "teams",
        "direction": "increase",
        "definition": "Distinct teams with an active member during the reporting week.",
        "frequency": "weekly",
        "targetValue": 120,
        **overrides,
    }
    return client.post(f"/api/v1/companies/{company_id}/metrics", json=payload)


def _observation(client, company_id, metric_id, **overrides):
    payload = {
        "periodStart": "2026-01-01T00:00:00Z",
        "periodEnd": "2026-01-07T23:59:59Z",
        "value": 80,
        "valueType": "actual",
        "source": "Product database",
        "evidenceRef": "dashboard-export-2026-01-08",
        **overrides,
    }
    return client.post(f"/api/v1/companies/{company_id}/metrics/{metric_id}/observations", json=payload)


def test_metric_crud_and_archive(client, auth_user):
    company = _company(client)
    created = _metric(client, company["id"])
    assert created.status_code == 201, created.text
    metric = created.json()
    assert metric["ownerUserId"] == auth_user.id
    assert metric["version"] == 1
    assert metric["currentValue"] is None
    assert metric["observationCount"] == 0

    listed = client.get(f"/api/v1/companies/{company['id']}/metrics").json()
    assert [item["id"] for item in listed] == [metric["id"]]

    updated = client.put(
        f"/api/v1/companies/{company['id']}/metrics/{metric['id']}",
        json={"name": "Weekly active teams (adjusted)", "targetValue": 150, "expectedVersion": 1},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    assert updated.json()["targetValue"] == 150

    cleared = client.put(
        f"/api/v1/companies/{company['id']}/metrics/{metric['id']}",
        json={"targetValue": None, "expectedVersion": 2},
    )
    assert cleared.status_code == 200
    assert cleared.json()["targetValue"] is None
    assert cleared.json()["version"] == 3

    conflict = client.put(
        f"/api/v1/companies/{company['id']}/metrics/{metric['id']}",
        json={"name": "Stale writer", "expectedVersion": 1},
    )
    assert conflict.status_code == 409

    archived = client.post(f"/api/v1/companies/{company['id']}/metrics/{metric['id']}/archive?expectedVersion=3")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    blocked = _observation(client, company["id"], metric["id"])
    assert blocked.status_code == 422
    assert "archived" in blocked.json()["detail"]


def test_observation_validation_and_duplicate_period(client):
    company = _company(client)
    metric = _metric(client, company["id"]).json()

    first = _observation(client, company["id"], metric["id"])
    assert first.status_code == 201, first.text
    assert first.json()["revision"] == 1
    assert first.json()["isCurrent"] is True

    duplicate = _observation(client, company["id"], metric["id"], value=81)
    assert duplicate.status_code == 409
    assert "already exists" in duplicate.json()["detail"]

    backwards = _observation(
        client,
        company["id"],
        metric["id"],
        periodStart="2026-02-10T00:00:00Z",
        periodEnd="2026-02-01T00:00:00Z",
    )
    assert backwards.status_code == 422

    future = _observation(
        client,
        company["id"],
        metric["id"],
        periodStart="2099-01-01T00:00:00Z",
        periodEnd="2099-01-07T00:00:00Z",
    )
    assert future.status_code == 422
    assert "future" in future.json()["detail"]

    out_of_range = _observation(
        client,
        company["id"],
        metric["id"],
        periodStart="2026-03-01T00:00:00Z",
        periodEnd="2026-03-07T00:00:00Z",
        value=10**13,
    )
    assert out_of_range.status_code == 422


def test_non_finite_observation_is_rejected_at_the_repository(client, db, auth_user):
    company = _company(client)
    metric = _metric(client, company["id"]).json()
    with pytest.raises(DomainValidationError):
        metric_repository.create_observation(
            db,
            metric["id"],
            company["id"],
            ObservationCreate(
                periodStart=datetime(2026, 4, 1, tzinfo=timezone.utc),
                periodEnd=datetime(2026, 4, 7, tzinfo=timezone.utc),
                value=float("nan"),
            ),
            auth_user,
        )


def test_correction_history_is_auditable_and_never_overwrites(client, db):
    company = _company(client)
    metric = _metric(client, company["id"]).json()
    original = _observation(client, company["id"], metric["id"]).json()

    corrected = client.post(
        f"/api/v1/companies/{company['id']}/metrics/{metric['id']}/observations/{original['id']}/corrections",
        json={"value": 84, "notes": "Late-arriving event reprocessed."},
    )
    assert corrected.status_code == 201, corrected.text
    revision = corrected.json()
    assert revision["revision"] == 2
    assert revision["supersedesId"] == original["id"]
    assert revision["value"] == 84

    current = client.get(
        f"/api/v1/companies/{company['id']}/metrics/{metric['id']}/observations"
    ).json()
    assert [item["id"] for item in current] == [revision["id"]]

    history = client.get(
        f"/api/v1/companies/{company['id']}/metrics/{metric['id']}/observations?includeHistory=true"
    ).json()
    assert [item["revision"] for item in history] == [1, 2]
    stored_original = db.get(MetricObservation, original["id"])
    assert stored_original.superseded_by_id == revision["id"]
    assert stored_original.value == 80  # history is preserved, not overwritten

    stale_correction = client.post(
        f"/api/v1/companies/{company['id']}/metrics/{metric['id']}/observations/{original['id']}/corrections",
        json={"value": 90},
    )
    assert stale_correction.status_code == 409


def test_observation_date_range_filtering(client):
    company = _company(client)
    metric = _metric(client, company["id"]).json()
    for month, value in ((1, 10), (2, 20), (3, 30)):
        response = _observation(
            client,
            company["id"],
            metric["id"],
            periodStart=f"2026-0{month}-01T00:00:00Z",
            periodEnd=f"2026-0{month}-28T23:59:59Z",
            value=value,
        )
        assert response.status_code == 201, response.text

    february = client.get(
        f"/api/v1/companies/{company['id']}/metrics/{metric['id']}/observations?from=2026-02-01T00:00:00Z&to=2026-02-28T23:59:59Z"
    ).json()
    assert [item["value"] for item in february] == [20]
    everything = client.get(f"/api/v1/companies/{company['id']}/metrics/{metric['id']}/observations").json()
    assert [item["value"] for item in everything] == [10, 20, 30]


def test_metric_links_and_ownership_are_company_scoped(client, db, auth_user):
    a = _company(client, "A")
    b = _company(client, "B")
    other_experiment = client.post(
        f"/api/v1/companies/{b['id']}/experiments",
        json={"hypothesis": "A company B hypothesis."},
    ).json()

    wrong_experiment = _metric(client, a["id"], experimentId=other_experiment["id"])
    assert wrong_experiment.status_code == 422

    other_workspace = Workspace(name="Other", slug="metric-other")
    db.add(other_workspace)
    db.flush()
    outsider = User(workspace_id=other_workspace.id, display_name="Outsider", auth_provider="local", is_active=True)
    db.add(outsider)
    db.commit()
    wrong_owner = _metric(client, a["id"], ownerUserId=outsider.id)
    assert wrong_owner.status_code == 422

    own_metric = _metric(client, a["id"], ownerUserId=auth_user.id)
    assert own_metric.status_code == 201


def test_metric_detail_reports_current_value_and_count(client):
    company = _company(client)
    metric = _metric(client, company["id"]).json()
    _observation(client, company["id"], metric["id"], value=80)
    _observation(
        client,
        company["id"],
        metric["id"],
        periodStart="2026-01-08T00:00:00Z",
        periodEnd="2026-01-14T23:59:59Z",
        value=95,
    )
    detail = client.get(f"/api/v1/companies/{company['id']}/metrics/{metric['id']}").json()
    assert detail["metric"]["currentValue"] == 95
    assert detail["metric"]["observationCount"] == 2
    assert detail["currentObservation"]["value"] == 95
    assert len(detail["observations"]) == 2
