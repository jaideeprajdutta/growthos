"""Phase 5 product analytics, feedback and admin-authorization tests."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Feedback, PlatformAdmin, ProductEvent, utc_now


def _grant_platform_admin(db: Session, user_id: str) -> None:
    db.add(PlatformAdmin(user_id=user_id, granted_at=utc_now(), reason="test"))
    db.commit()


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register(client: TestClient, email: str, name: str = "Pilot User") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "PilotPassword123!", "displayName": name},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_company(client: TestClient, token: str, name: str = "Pilot Co") -> dict:
    response = client.post(
        "/api/v1/companies",
        headers=auth_header(token),
        json={"name": name, "website": "https://example.com", "isActive": True},
    )
    assert response.status_code == 201, response.text
    return response.json()


def post_event(
    client: TestClient,
    token: str,
    event_type: str,
    event_id: str | None = None,
    metadata: dict | None = None,
):
    return client.post(
        "/api/v1/product-events",
        headers=auth_header(token),
        json={
            "eventType": event_type,
            "eventId": event_id or uuid4().hex,
            "metadata": metadata or {},
        },
    )


def test_product_events_persist_deduplicate_and_stay_in_workspace(auth_client: TestClient, db: Session):
    first = register(auth_client, "events-a@example.com", "Events A")
    second = register(auth_client, "events-b@example.com", "Events B")
    company = create_company(auth_client, first["token"])

    event_id = uuid4().hex
    payload = {"companyId": company["id"], "step": "review evidence"}
    response = post_event(auth_client, first["token"], "evidence_viewed", event_id, payload)
    assert response.status_code == 201, response.text
    assert response.json() == {"eventId": event_id, "status": "recorded"}

    duplicate = post_event(auth_client, first["token"], "evidence_viewed", event_id, payload)
    assert duplicate.status_code == 201
    assert duplicate.json()["status"] == "duplicate"

    # The same client event id from another account is a different, private event.
    separate = post_event(auth_client, second["token"], "evidence_viewed", event_id, payload)
    assert separate.status_code == 201
    assert separate.json()["status"] == "recorded"

    stored = db.execute(
        select(ProductEvent).where(ProductEvent.event_type == "evidence_viewed")
    ).scalars().all()
    assert len(stored) == 2
    by_user = {event.user_id: event for event in stored}
    assert set(by_user) == {first["user"]["id"], second["user"]["id"]}
    assert by_user[first["user"]["id"]].workspace_id == first["user"]["workspaceId"]
    assert by_user[first["user"]["id"]].company_id == company["id"]
    assert by_user[first["user"]["id"]].metadata_json["step"] == "review evidence"
    assert "email" not in str(by_user[first["user"]["id"]].metadata_json).lower()


def test_product_event_input_is_validated(auth_client: TestClient):
    user = register(auth_client, "events-validation@example.com")
    token = user["token"]

    unknown_type = post_event(auth_client, token, "user_deleted_everything")
    assert unknown_type.status_code == 422

    sensitive = post_event(
        auth_client,
        token,
        "company_created",
        metadata={"email": "private@example.com"},
    )
    assert sensitive.status_code == 422

    oversized = post_event(auth_client, token, "evidence_viewed", metadata={"step": "x" * 121})
    assert oversized.status_code == 422


def test_feedback_is_workspace_scoped_and_validated(auth_client: TestClient, db: Session):
    first = register(auth_client, "feedback-a@example.com", "Feedback A")
    second = register(auth_client, "feedback-b@example.com", "Feedback B")

    response = auth_client.post(
        "/api/v1/feedback",
        headers=auth_header(first["token"]),
        json={
            "category": "bug",
            "message": "The research page stalled while loading results.",
            "context": "I was trying to review evidence before running diagnosis.",
            "rating": 3,
        },
    )
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["status"] == "new"
    assert created["category"] == "bug"
    assert created["rating"] == 3

    own = auth_client.get("/api/v1/feedback", headers=auth_header(first["token"]))
    assert own.status_code == 200
    assert [item["id"] for item in own.json()] == [created["id"]]

    other = auth_client.get("/api/v1/feedback", headers=auth_header(second["token"]))
    assert other.status_code == 200
    assert other.json() == []

    invalid_rating = auth_client.post(
        "/api/v1/feedback",
        headers=auth_header(first["token"]),
        json={"category": "general", "message": "This is a valid length message.", "rating": 6},
    )
    assert invalid_rating.status_code == 422

    short_message = auth_client.post(
        "/api/v1/feedback",
        headers=auth_header(first["token"]),
        json={"category": "feature", "message": "Too short"},
    )
    assert short_message.status_code == 422

    control_character = auth_client.post(
        "/api/v1/feedback",
        headers=auth_header(first["token"]),
        json={"category": "general", "message": "Contains\x00a null byte in text."},
    )
    assert control_character.status_code == 422

    stored = db.execute(select(Feedback)).scalar_one()
    assert stored.workspace_id == first["user"]["workspaceId"]
    assert stored.user_id == first["user"]["id"]


def test_admin_views_require_server_side_platform_admin(
    auth_client: TestClient,
    db: Session,
):
    regular = register(auth_client, "regular@example.com")
    headers = auth_header(regular["token"])
    assert regular["user"]["isAdmin"] is False
    assert auth_client.get("/api/v1/admin/analytics", headers=headers).status_code == 403
    assert auth_client.get("/api/v1/admin/feedback", headers=headers).status_code == 403
    assert auth_client.patch(
        "/api/v1/admin/feedback/not-a-real-id/status",
        headers=headers,
        json={"status": "resolved"},
    ).status_code == 403

    owner = register(auth_client, "owner@example.com", "Product Owner")
    _grant_platform_admin(db, owner["user"]["id"])
    owner_headers = auth_header(owner["token"])
    assert auth_client.get("/api/v1/auth/me", headers=owner_headers).json()["isAdmin"] is True
    assert auth_client.get("/api/v1/admin/analytics", headers=owner_headers).status_code == 200
    assert auth_client.get("/api/v1/admin/feedback", headers=owner_headers).status_code == 200

    # An unknown feedback id is only discoverable after authorization succeeds.
    missing = auth_client.patch(
        "/api/v1/admin/feedback/not-a-real-id/status",
        headers=owner_headers,
        json={"status": "resolved"},
    )
    assert missing.status_code == 404


def test_admin_analytics_counts_only_recorded_events(auth_client: TestClient, db: Session):
    owner = register(auth_client, "analytics-owner@example.com", "Analytics Owner")
    _grant_platform_admin(db, owner["user"]["id"])
    member = register(auth_client, "analytics-member@example.com", "Analytics Member")
    company = create_company(auth_client, owner["token"])

    assert post_event(
        auth_client,
        owner["token"],
        "onboarding_completed",
        metadata={"companyId": company["id"], "step": "first company created"},
    ).status_code == 201
    assert post_event(
        auth_client,
        owner["token"],
        "research_started",
        metadata={"companyId": company["id"], "researchRunId": "run-12345678"},
    ).status_code == 201
    assert post_event(
        auth_client,
        owner["token"],
        "research_completed",
        metadata={"companyId": company["id"], "researchRunId": "run-12345678", "status": "completed"},
    ).status_code == 201
    assert post_event(auth_client, owner["token"], "user_returned").status_code == 201

    response = auth_client.get(
        "/api/v1/admin/analytics?days=30",
        headers=auth_header(owner["token"]),
    )
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["rangeDays"] == 30
    assert data["totals"]["registeredUsers"] == 2
    assert data["totals"]["companiesCreated"] == 1
    assert data["totals"]["onboardingCompletedUsers"] == 1
    assert data["totals"]["researchStartedUsers"] == 1
    assert data["totals"]["researchCompletedUsers"] == 1
    assert data["totals"]["returningUsers"] == 1

    by_key = {step["key"]: step for step in data["funnel"]}
    assert by_key["registered_to_company"]["fromCount"] == 2
    assert by_key["registered_to_company"]["convertedUsers"] == 1
    assert by_key["research_started_to_completed"]["conversionPct"] == 100.0
    assert by_key["research_to_evidence"]["conversionPct"] == 0.0
    assert "no historical activity is inferred" in data["notes"][0]

    # The member account never created a company; it still counts as registered.
    assert member["user"]["id"] != owner["user"]["id"]
    assert sum(point["events"] for point in data["daily"]) > 0


def test_admin_feedback_filters_and_status_updates(auth_client: TestClient, db: Session):
    owner = register(auth_client, "feedback-owner@example.com", "Feedback Owner")
    _grant_platform_admin(db, owner["user"]["id"])
    member = register(auth_client, "feedback-member@example.com", "Feedback Member")
    owner_headers = auth_header(owner["token"])
    member_headers = auth_header(member["token"])

    for category, message in (
        ("bug", "Research stalled on a large website during the first run."),
        ("feature", "Please add a way to export the opportunity shortlist."),
    ):
        created = auth_client.post(
            "/api/v1/feedback",
            headers=member_headers,
            json={"category": category, "message": message, "rating": 4},
        )
        assert created.status_code == 201, created.text

    all_items = auth_client.get("/api/v1/admin/feedback", headers=owner_headers)
    assert all_items.status_code == 200
    assert len(all_items.json()) == 2
    assert all_items.json()[0]["userEmail"] == "feedback-member@example.com"
    assert all_items.json()[0]["workspaceId"] == member["user"]["workspaceId"]

    bugs = auth_client.get("/api/v1/admin/feedback?category=bug", headers=owner_headers)
    assert [item["category"] for item in bugs.json()] == ["bug"]

    feedback_id = bugs.json()[0]["id"]
    updated = auth_client.patch(
        f"/api/v1/admin/feedback/{feedback_id}/status",
        headers=owner_headers,
        json={"status": "resolved"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "resolved"

    resolved = auth_client.get("/api/v1/admin/feedback?status=resolved", headers=owner_headers)
    assert [item["id"] for item in resolved.json()] == [feedback_id]
    new_items = auth_client.get("/api/v1/admin/feedback?status=new", headers=owner_headers)
    assert len(new_items.json()) == 1
