"""Alembic migration tests against real SQLite databases.

These run the actual migration chain in a subprocess (never the development or
production database) and verify both the forward schema and the safe handling
of pre-existing duplicate report rows.
"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
HEAD = "20261216_platform_admins"
OWNERSHIP = "20261207_research_run_ownership"
PRIOR = "20261204_fix_report_links"
STAGE6 = "20261214_intelligence_quality"


def run_alembic(db_path: Path, *args: str) -> str:
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
        "ENVIRONMENT": "test",
    }
    executable = Path(sys.executable).with_name("alembic.exe" if os.name == "nt" else "alembic")
    command = [str(executable)] if executable.exists() else [sys.executable, "-c", "from alembic.config import main; main()"]
    result = subprocess.run(
        [*command, *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, f"alembic {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}"
    return result.stdout


def _indexes(conn: sqlite3.Connection, table: str) -> dict[str, int]:
    return {row[1]: row[2] for row in conn.execute(f"PRAGMA index_list('{table}')")}


def test_upgrade_head_creates_usage_table_and_unique_report_index(tmp_path):
    db_path = tmp_path / "migrated.db"

    run_alembic(db_path, "upgrade", "head")

    conn = sqlite3.connect(db_path)
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "usage_records" in tables
        run_columns = {row[1] for row in conn.execute("PRAGMA table_info('research_runs')")}
        assert {"worker_id", "lease_expires_at"} <= run_columns
        diagnostic_run_columns = {row[1] for row in conn.execute("PRAGMA table_info('diagnostic_runs')")}
        diagnostic_finding_columns = {row[1] for row in conn.execute("PRAGMA table_info('diagnostic_findings')")}
        assert "summary" in diagnostic_run_columns
        assert "metadata_json" in diagnostic_finding_columns
        assert "research_gaps" in {row[1] for row in conn.execute("PRAGMA table_info('intelligence_reports')")}
        assert "metadata_json" in {row[1] for row in conn.execute("PRAGMA table_info('intelligence_findings')")}
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"growth_strategies", "strategy_versions"} <= tables
        experiment_columns = {row[1] for row in conn.execute("PRAGMA table_info('experiments')")}
        assert {"strategy_id", "design_json", "source", "generation_key", "priority_score"} <= experiment_columns
        assert {"workflow_audits", "workflows", "workflow_steps", "workflow_findings", "workflow_improvements"} <= tables
        assert {"execution_tasks", "execution_task_dependencies", "execution_task_activities"} <= tables
        assert {"metrics", "metric_observations", "experiment_outcomes"} <= tables
        assert {"platform_admins", "platform_admin_bootstrap"} <= tables
        assert _indexes(conn, "platform_admins").get("uq_platform_admins_active_user") == 1
        research_page_columns = {row[1] for row in conn.execute("PRAGMA table_info('research_pages')")}
        assert {"agent_key", "links_json"} <= research_page_columns
        assert _indexes(conn, "research_pages").get("uq_research_pages_run_url") == 1  # unique
        indexes = _indexes(conn, "intelligence_reports")
        assert indexes.get("uq_intelligence_reports_run_id") == 1  # unique
        assert "ix_intelligence_reports_run_id" not in indexes
        version = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert version == HEAD
    finally:
        conn.close()


def test_upgrade_detaches_duplicate_run_reports_without_deleting(tmp_path):
    db_path = tmp_path / "legacy.db"
    run_alembic(db_path, "upgrade", PRIOR)

    conn = sqlite3.connect(db_path)
    try:
        now = "2026-12-07 00:00:00"
        rows = [
            ("r-old", "run-1", 1),
            ("r-new", "run-1", 3),
            ("r-mid", "run-1", 2),
            ("r-legacy", None, 1),
        ]
        for report_id, run_id, version in rows:
            conn.execute(
                "INSERT INTO intelligence_reports "
                "(id, company_id, run_id, version, generated_at, sections, findings_count, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (report_id, "company-1", run_id, version, now, "{}", 0, now, now),
            )
        conn.commit()
    finally:
        conn.close()

    run_alembic(db_path, "upgrade", "head")

    conn = sqlite3.connect(db_path)
    try:
        stored = dict(conn.execute("SELECT id, run_id FROM intelligence_reports").fetchall())
        assert len(stored) == 4  # nothing deleted
        assert stored["r-new"] == "run-1"  # newest version keeps the link
        assert stored["r-old"] is None
        assert stored["r-mid"] is None
        assert stored["r-legacy"] is None
    finally:
        conn.close()


def _insert_evidence(conn: sqlite3.Connection, rows: list[tuple]) -> None:
    """rows: (id, run_id, source_url, excerpt, collected_at, reliability_json)."""
    conn.executemany(
        "INSERT INTO evidence "
        "(id, run_id, company_id, source_url, source_type, supporting_excerpt, collected_at, "
        " dimension, classification, verification_status, reliability_json, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                evidence_id,
                run_id,
                "company-1",
                url,
                "website",
                excerpt,
                collected,
                "website",
                "observed",
                "unverified",
                reliability,
                collected,
                collected,
            )
            for evidence_id, run_id, url, excerpt, collected, reliability in rows
        ],
    )
    conn.commit()


def test_upgrade_preserves_and_readdresses_duplicate_evidence(tmp_path):
    db_path = tmp_path / "evidence.db"
    run_alembic(db_path, "upgrade", OWNERSHIP)

    conn = sqlite3.connect(db_path)
    try:
        now = "2026-12-07 00:00:00"
        _insert_evidence(
            conn,
            [
                ("e1", "run-1", "https://acme.test/page", None, now, "{}"),
                ("e2", "run-1", "https://acme.test/page", "rich excerpt", now, "{}"),
                ("e3", "run-1", "https://acme.test/page", None, now, "{}"),
                ("e4", "run-2", "https://acme.test/page", None, now, "{}"),
            ],
        )
    finally:
        conn.close()

    run_alembic(db_path, "upgrade", "head")

    conn = sqlite3.connect(db_path)
    try:
        stored = {
            row[0]: (row[1], row[2], row[3])
            for row in conn.execute("SELECT id, run_id, source_url, reliability_json FROM evidence")
        }
        assert len(stored) == 4  # nothing destroyed
        assert stored["e2"][1] == "https://acme.test/page"  # richest row keeps the URL
        assert stored["e1"][1].startswith("https://acme.test/page#legacy-e1")
        assert stored["e3"][1].startswith("https://acme.test/page#legacy-e3")
        assert stored["e4"][1] == "https://acme.test/page"  # other run untouched
        assert "https://acme.test/page" in stored["e1"][2]
        assert '"duplicateOf": "e2"' in stored["e1"][2] or '"duplicateOf":"e2"' in stored["e1"][2]
        assert _indexes(conn, "evidence").get("uq_evidence_run_source") == 1
    finally:
        conn.close()


def test_research_page_dedupe_merges_richest_before_unique_index(tmp_path):
    db_path = tmp_path / "research-pages.db"
    run_alembic(db_path, "upgrade", STAGE6)

    conn = sqlite3.connect(db_path)
    try:
        now = "2026-12-10 00:00:00"
        conn.executemany(
            "INSERT INTO research_pages "
            "(id, run_id, url, status, status_detail, title, extracted_text, word_count, "
            " extracted_at, duration_ms, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("p-thin", "run-1", "https://acme.test/page", "scanned", "old detail", "Old", "short", 5, "2026-01-01 00:00:00", 10, now, now),
                ("p-rich", "run-1", "https://acme.test/page", "scanned", None, "Rich", "rich extracted text", 40, "2026-02-01 00:00:00", 20, now, now),
                ("p-failed", "run-1", "https://acme.test/page", "failed", "boom", None, None, 0, None, 5, now, now),
                ("p-other", "run-2", "https://acme.test/page", "scanned", None, "Other", "other", 3, "2026-01-01 00:00:00", 1, now, now),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    run_alembic(db_path, "upgrade", "head")

    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT id, status, title, extracted_text, word_count, extracted_at, duration_ms "
            "FROM research_pages WHERE run_id = 'run-1'"
        ).fetchall()
        assert len(rows) == 1
        keeper = rows[0]
        assert keeper[0] == "p-rich"
        assert keeper[1] == "scanned"
        assert keeper[2] == "Rich"
        assert keeper[3] == "rich extracted text"
        assert keeper[4] == 40
        assert keeper[5] == "2026-02-01 00:00:00"
        assert keeper[6] == 20
        # A different run with the same URL is untouched.
        assert conn.execute("SELECT count(*) FROM research_pages WHERE run_id = 'run-2'").fetchone()[0] == 1
    finally:
        conn.close()


def test_canonical_selection_is_richest_then_newest(tmp_path):
    db_path = tmp_path / "canonical.db"
    run_alembic(db_path, "upgrade", OWNERSHIP)

    conn = sqlite3.connect(db_path)
    try:
        _insert_evidence(
            conn,
            [
                # Rich but old, thin but new, rich and newest: the last wins.
                ("old-rich", "run-1", "https://acme.test/page", "rich", "2026-01-01 00:00:00", '{"source": "website"}'),
                ("new-thin", "run-1", "https://acme.test/page", None, "2026-12-01 00:00:00", "{}"),
                ("new-rich", "run-1", "https://acme.test/page", "richer", "2026-11-01 00:00:00", "{}"),
                # Both thin: the newest wins.
                ("thin-older", "run-2", "https://acme.test/other", None, "2026-12-01 00:00:00", "{}"),
                ("thin-newest", "run-2", "https://acme.test/other", None, "2026-12-02 00:00:00", "{}"),
            ],
        )
    finally:
        conn.close()

    run_alembic(db_path, "upgrade", "head")

    conn = sqlite3.connect(db_path)
    try:
        stored = {row[0]: (row[1], row[2]) for row in conn.execute("SELECT id, source_url, reliability_json FROM evidence")}
        assert stored["new-rich"][0] == "https://acme.test/page"
        assert stored["old-rich"][0].startswith("https://acme.test/page#legacy-old-rich")
        assert stored["new-thin"][0].startswith("https://acme.test/page#legacy-new-thin")
        assert stored["thin-newest"][0] == "https://acme.test/other"
        assert stored["thin-older"][0].startswith("https://acme.test/other#legacy-thin-older")
        # The canonical row keeps its original provenance untouched.
        assert stored["new-rich"][1] == "{}"
    finally:
        conn.close()


def test_evidence_dedupe_migration_is_retryable_after_downgrade(tmp_path):
    db_path = tmp_path / "retry.db"
    run_alembic(db_path, "upgrade", OWNERSHIP)

    conn = sqlite3.connect(db_path)
    try:
        now = "2026-12-07 00:00:00"
        _insert_evidence(
            conn,
            [
                ("d1", "run-1", "https://acme.test/page", None, now, "{}"),
                ("d2", "run-1", "https://acme.test/page", "rich", now, "{}"),
                ("d3", "run-1", "https://acme.test/page", None, now, "{}"),
            ],
        )
    finally:
        conn.close()

    run_alembic(db_path, "upgrade", "head")
    conn = sqlite3.connect(db_path)
    try:
        first = dict(conn.execute("SELECT id, source_url FROM evidence").fetchall())
    finally:
        conn.close()

    run_alembic(db_path, "downgrade", OWNERSHIP)
    conn = sqlite3.connect(db_path)
    try:
        assert "uq_evidence_run_source" not in _indexes(conn, "evidence")
        assert len(dict(conn.execute("SELECT id, source_url FROM evidence").fetchall())) == 3
    finally:
        conn.close()

    # Re-running the upgrade must succeed and be a no-op for already
    # re-addressed rows.
    run_alembic(db_path, "upgrade", "head")
    conn = sqlite3.connect(db_path)
    try:
        second = dict(conn.execute("SELECT id, source_url FROM evidence").fetchall())
        assert second == first
        assert _indexes(conn, "evidence").get("uq_evidence_run_source") == 1
    finally:
        conn.close()


def test_large_evidence_table_is_processed_in_bounded_batches(tmp_path):
    db_path = tmp_path / "large.db"
    run_alembic(db_path, "upgrade", OWNERSHIP)

    now = "2026-12-07 00:00:00"
    rows: list[tuple] = []
    for index in range(2000):
        rows.append((f"unique-{index}", f"run-{index % 10}", f"https://acme.test/unique-{index}", None, now, "{}"))
    for group in range(200):
        for position in range(3):
            rows.append(
                (
                    f"dup-{group}-{position}",
                    f"run-{group % 10}",
                    f"https://acme.test/group-{group}",
                    "rich" if position == 0 else None,
                    f"2026-12-0{position + 1} 00:00:00",
                    '{"source": "website"}',
                )
            )

    conn = sqlite3.connect(db_path)
    try:
        _insert_evidence(conn, rows)
    finally:
        conn.close()

    run_alembic(db_path, "upgrade", "head")

    conn = sqlite3.connect(db_path)
    try:
        total = conn.execute("SELECT count(*) FROM evidence").fetchone()[0]
        assert total == len(rows)  # nothing destroyed
        assert _indexes(conn, "evidence").get("uq_evidence_run_source") == 1
        for group in (0, 199):
            group_rows = conn.execute(
                "SELECT id, source_url, reliability_json FROM evidence WHERE source_url LIKE ? OR id LIKE ?",
                (f"https://acme.test/group-{group}%", f"dup-{group}-%"),
            ).fetchall()
            canonical = [row for row in group_rows if row[1] == f"https://acme.test/group-{group}"]
            suffixed = [row for row in group_rows if "#legacy-" in row[1]]
            assert len(canonical) == 1
            assert canonical[0][0] == f"dup-{group}-0"  # richest keeps the URL
            assert len(suffixed) == 2
            for row in suffixed:
                assert '"deduplicatedFrom"' in row[2]
                assert f'"duplicateOf": "dup-{group}-0"' in row[2]
    finally:
        conn.close()


def test_downgrade_restores_the_previous_schema(tmp_path):
    db_path = tmp_path / "downgraded.db"
    run_alembic(db_path, "upgrade", "head")

    run_alembic(db_path, "downgrade", PRIOR)

    conn = sqlite3.connect(db_path)
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "usage_records" not in tables
        indexes = _indexes(conn, "intelligence_reports")
        assert "uq_intelligence_reports_run_id" not in indexes
        assert indexes.get("ix_intelligence_reports_run_id") == 0  # non-unique again
    finally:
        conn.close()
