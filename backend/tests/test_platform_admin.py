"""UUID-based platform administrator authorization, bootstrap and revocation."""

import threading
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.exceptions import DomainValidationError, DuplicateError, NotFoundError
from app.models import Base, PlatformAdmin, PlatformAdminBootstrap, User, Workspace, utc_now
from app.repositories import platform_admin_repository as admins


def _workspace_user(db, email: str | None = None, *, active: bool = True) -> tuple[Workspace, User]:
    workspace = Workspace(name="Platform", slug=f"platform-{uuid4().hex[:10]}")
    db.add(workspace)
    db.flush()
    user = User(
        workspace_id=workspace.id,
        email=email or f"user-{uuid4().hex[:8]}@example.com",
        display_name="Platform Tester",
        auth_provider="local",
        password_hash="not-used",
        is_active=active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return workspace, user


def test_bootstrap_grants_exactly_the_supplied_uuid_once(db):
    _workspace, first = _workspace_user(db)
    _workspace, second = _workspace_user(db)

    grant = admins.bootstrap_platform_admin(db, first.id)

    assert grant.user_id == first.id
    assert admins.is_platform_admin(db, first.id) is True
    assert admins.is_platform_admin(db, second.id) is False
    assert db.get(PlatformAdminBootstrap, "initial").user_id == first.id

    with pytest.raises(DomainValidationError, match="already been completed"):
        admins.bootstrap_platform_admin(db, second.id)

    assert db.execute(select(func.count(PlatformAdmin.id))).scalar_one() == 1
    assert db.execute(select(func.count(PlatformAdminBootstrap.id))).scalar_one() == 1


@pytest.mark.parametrize("value", ["not-a-uuid", "00000000-0000-0000-0000-000000000000"])
def test_bootstrap_rejects_malformed_or_unknown_uuid_without_partial_rows(db, value):
    with pytest.raises(DomainValidationError):
        admins.bootstrap_platform_admin(db, value)
    assert db.execute(select(func.count(PlatformAdmin.id))).scalar_one() == 0
    assert db.execute(select(func.count(PlatformAdminBootstrap.id))).scalar_one() == 0


def test_bootstrap_rejects_inactive_user(db):
    _workspace, inactive = _workspace_user(db, active=False)
    with pytest.raises(DomainValidationError, match="active GrowthOS user"):
        admins.bootstrap_platform_admin(db, inactive.id)
    assert db.execute(select(func.count(PlatformAdmin.id))).scalar_one() == 0
    assert db.execute(select(func.count(PlatformAdminBootstrap.id))).scalar_one() == 0


def test_require_admin_uses_database_grant_and_auth_me_reflects_it(client, db, auth_user):
    assert client.get("/api/v1/admin/analytics?days=30").status_code == 403
    assert client.get("/api/v1/auth/me").json()["isAdmin"] is False

    admins.bootstrap_platform_admin(db, auth_user.id)
    assert client.get("/api/v1/admin/analytics?days=30").status_code == 200
    assert client.get("/api/v1/auth/me").json()["isAdmin"] is True

    _workspace, second = _workspace_user(db, email="second-admin@example.com")
    admins.grant_platform_admin(db, second.id, auth_user.id)
    admins.revoke_platform_admin(db, auth_user.id, second.id)

    assert client.get("/api/v1/admin/analytics?days=30").status_code == 403
    assert client.get("/api/v1/auth/me").json()["isAdmin"] is False


def test_grant_and_revoke_require_an_active_platform_administrator(db):
    _workspace, regular = _workspace_user(db)
    _workspace, target = _workspace_user(db)

    with pytest.raises(DomainValidationError, match="Only an active platform administrator"):
        admins.grant_platform_admin(db, target.id, regular.id)
    with pytest.raises(DomainValidationError, match="Only an active platform administrator"):
        admins.revoke_platform_admin(db, target.id, regular.id)
    assert db.execute(select(func.count(PlatformAdmin.id))).scalar_one() == 0


def test_revocation_preserves_history_and_protects_the_last_admin(db):
    _workspace, first = _workspace_user(db)
    _workspace, second = _workspace_user(db)
    admins.bootstrap_platform_admin(db, first.id)
    admins.grant_platform_admin(db, second.id, first.id)

    revoked = admins.revoke_platform_admin(db, first.id, second.id)

    assert revoked.revoked_at is not None
    assert revoked.revoked_by_user_id == second.id
    assert admins.active_admin_count(db) == 1
    with pytest.raises(DomainValidationError, match="last active platform administrator"):
        admins.revoke_platform_admin(db, second.id, second.id)

    history = admins.list_platform_admins(db, include_revoked=True)
    assert len(history) == 2
    assert len(admins.list_platform_admins(db)) == 1


def test_grant_rejects_duplicate_and_unknown_targets(db):
    _workspace, actor = _workspace_user(db)
    _workspace, target = _workspace_user(db)
    admins.bootstrap_platform_admin(db, actor.id)
    admins.grant_platform_admin(db, target.id, actor.id)

    with pytest.raises(DuplicateError):
        admins.grant_platform_admin(db, target.id, actor.id)
    with pytest.raises(DomainValidationError):
        admins.grant_platform_admin(db, str(uuid4()), actor.id)
    with pytest.raises(DomainValidationError):
        admins.revoke_platform_admin(db, str(uuid4()), actor.id)
    _workspace, no_grant = _workspace_user(db)
    with pytest.raises(NotFoundError):
        admins.revoke_platform_admin(db, no_grant.id, actor.id)


def test_email_and_client_headers_cannot_escalate_privileges(client, db, auth_user):
    auth_user.email = "admin@example.com"
    db.commit()

    response = client.get(
        "/api/v1/admin/analytics?days=30&isAdmin=true",
        headers={"X-Admin": "true", "X-Platform-Admin": "true"},
    )

    assert response.status_code == 403
    assert client.get("/api/v1/auth/me").json()["isAdmin"] is False


def test_active_grant_unique_index_blocks_duplicates(db):
    _workspace, user = _workspace_user(db)
    admins.bootstrap_platform_admin(db, user.id)
    db.add(PlatformAdmin(user_id=user.id, granted_at=utc_now(), reason="duplicate"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_concurrent_bootstrap_attempts_create_exactly_one_admin(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'platform-admins.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    LocalSession = sessionmaker(autoflush=False, autocommit=False, bind=engine)
    setup = LocalSession()
    workspace = Workspace(name="Bootstrap Race", slug=f"bootstrap-race-{uuid4().hex[:6]}")
    setup.add(workspace)
    setup.flush()
    users = [
        User(
            workspace_id=workspace.id,
            email=f"race-{index}@example.com",
            display_name=f"Race {index}",
            auth_provider="local",
            password_hash="not-used",
            is_active=True,
        )
        for index in range(2)
    ]
    setup.add_all(users)
    setup.commit()
    user_ids = [user.id for user in users]
    setup.close()

    barrier = threading.Barrier(2)
    results: list[str] = []

    def worker(user_id: str) -> None:
        session = LocalSession()
        try:
            barrier.wait(timeout=10)
            admins.bootstrap_platform_admin(session, user_id)
            results.append("granted")
        except DomainValidationError:
            session.rollback()
            results.append("refused")
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(user_id,)) for user_id in user_ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    verify = LocalSession()
    try:
        grants = verify.execute(select(func.count(PlatformAdmin.id))).scalar_one()
        markers = verify.execute(select(func.count(PlatformAdminBootstrap.id))).scalar_one()
    finally:
        verify.close()
    engine.dispose()

    assert results.count("granted") == 1
    assert results.count("refused") == 1
    assert grants == 1
    assert markers == 1
