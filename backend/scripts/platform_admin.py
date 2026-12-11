"""Operator CLI for UUID-based platform administrators.

Run from ``backend/`` with the production ``DATABASE_URL`` configured:

    python scripts/platform_admin.py bootstrap --user-id <UUID>
    python scripts/platform_admin.py grant --user-id <UUID> --actor-user-id <UUID>
    python scripts/platform_admin.py revoke --user-id <UUID> --actor-user-id <UUID>
    python scripts/platform_admin.py list

The bootstrap is one-time. It never runs at application startup and is not an
HTTP endpoint. The CLI prints identifiers only - never tokens, passwords or the
database URL.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.exceptions import DomainValidationError, DuplicateError, NotFoundError  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.repositories import platform_admin_repository as admins  # noqa: E402


def _bootstrap(args) -> int:
    db = SessionLocal()
    try:
        grant = admins.bootstrap_platform_admin(db, args.user_id)
        print(f"Platform administrator bootstrapped: {grant.user_id}")
        return 0
    finally:
        db.close()


def _grant(args) -> int:
    db = SessionLocal()
    try:
        grant = admins.grant_platform_admin(db, args.user_id, args.actor_user_id, args.reason)
        print(f"Platform administrator granted: {grant.user_id} (by {grant.granted_by_user_id})")
        return 0
    finally:
        db.close()


def _revoke(args) -> int:
    db = SessionLocal()
    try:
        grant = admins.revoke_platform_admin(db, args.user_id, args.actor_user_id)
        print(f"Platform administrator revoked: {grant.user_id} (by {grant.revoked_by_user_id})")
        return 0
    finally:
        db.close()


def _list(args) -> int:
    db = SessionLocal()
    try:
        for grant in admins.list_platform_admins(db, include_revoked=args.all):
            state = "revoked" if grant.revoked_at else "active"
            print(f"{grant.user_id}\t{state}\tgranted={grant.granted_at.isoformat()}")
        return 0
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage UUID-based GrowthOS platform administrators.")
    sub = parser.add_subparsers(dest="command", required=True)

    bootstrap = sub.add_parser("bootstrap", help="Grant the first platform administrator exactly once")
    bootstrap.add_argument("--user-id", required=True)
    bootstrap.set_defaults(handler=_bootstrap)

    grant = sub.add_parser("grant", help="Grant admin to an explicit user UUID")
    grant.add_argument("--user-id", required=True)
    grant.add_argument("--actor-user-id", required=True)
    grant.add_argument("--reason", default="")
    grant.set_defaults(handler=_grant)

    revoke = sub.add_parser("revoke", help="Revoke one active grant, preserving history")
    revoke.add_argument("--user-id", required=True)
    revoke.add_argument("--actor-user-id", required=True)
    revoke.set_defaults(handler=_revoke)

    listing = sub.add_parser("list", help="List active grants (or all with --all)")
    listing.add_argument("--all", action="store_true")
    listing.set_defaults(handler=_list)

    args = parser.parse_args()
    try:
        return args.handler(args)
    except (DomainValidationError, DuplicateError, NotFoundError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
