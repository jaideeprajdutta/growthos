"""Deterministic seeding and job-control helpers for the GrowthOS Playwright E2E suite.

Runs against the isolated E2E database (``backend/e2e.db``) while the E2E
backend serves it on port 8301. Only rows created for this run's companies are
touched — the development and production databases are never modified.

Usage:
    python frontend/tests/e2e/seed.py run --company-id <id> [--status completed] [--pages 2] [--url https://e2e.example/]
    python frontend/tests/e2e/seed.py complete-run <run_id>
    python frontend/tests/e2e/seed.py finding --company-id <id> --dimension conversion [--severity 4] [--problem "Checkout drops off"]
    python frontend/tests/e2e/seed.py evidence --company-id <id> --url https://e2e.example/proof --statement "Acme ships fast."

The ``run`` command prints the created run id (or existing one).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3] / "backend"
os.environ["DATABASE_URL"] = f"sqlite:///{BACKEND / 'e2e.db'}"
sys.path.insert(0, str(BACKEND))

from sqlalchemy import delete, func, select  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    IntelligenceFinding,
    IntelligenceReport,
    PlatformAdmin,
    ResearchPage,
    ResearchRun,
    Workflow,
    WorkflowAudit,
    WorkflowFinding,
    WorkflowImprovement,
    WorkflowStep,
)
from app.models.base import utc_now  # noqa: E402
from app.workflows.scoring import explain_finding  # noqa: E402

RUN_STATUSES = ("pending", "running", "paused", "completed", "partially_completed", "failed")


def _get_run(db, company_id: str) -> ResearchRun:
    run = db.execute(select(ResearchRun).where(ResearchRun.company_id == company_id)).scalars().first()
    if run is None:
        run = ResearchRun(company_id=company_id, source_url="https://e2e.example/", status="pending", pages_scanned=0)
        db.add(run)
        db.flush()
    return run


def cmd_run(args) -> None:
    db = SessionLocal()
    try:
        run = _get_run(db, args.company_id)
        run.status = args.status
        run.pages_scanned = args.pages
        run.error_message = args.error
        if args.config_json:
            run.config_json = json.loads(args.config_json)
        for index in range(args.pages):
            page_url = f"{run.source_url.rstrip('/')}/page-{index + 1}"
            exists = db.execute(
                select(ResearchPage).where(ResearchPage.run_id == run.id, ResearchPage.url == page_url)
            ).scalar_one_or_none()
            if exists is None:
                db.add(
                    ResearchPage(
                        run_id=run.id,
                        url=page_url,
                        status="scanned",
                        title=f"E2E page {index + 1}",
                        extracted_text=f"E2E page {index + 1} — a deterministic stub page.",
                        word_count=120,
                    )
                )
        db.commit()
        print(run.id)
    finally:
        db.close()


def cmd_complete_run(args) -> None:
    db = SessionLocal()
    try:
        run = db.get(ResearchRun, args.run_id)
        if run is None:
            raise SystemExit(f"no research run with id {args.run_id}")
        run.status = "completed"
        run.error_message = None
        run.pages_scanned = db.execute(
            select(func.count()).select_from(ResearchPage).where(ResearchPage.run_id == run.id)
        ).scalar_one()
        db.commit()
    finally:
        db.close()


def cmd_finding(args) -> None:
    db = SessionLocal()
    try:
        # A diagnostic finding belongs to a DiagnosticRun, not a ResearchRun.
        run = db.execute(
            select(DiagnosticRun).where(DiagnosticRun.company_id == args.company_id)
        ).scalars().first()
        if run is None:
            # Backdate the run: a diagnosis from this session would be reused by
            # the 120s idempotency window instead of exercising generation.
            run = DiagnosticRun(
                company_id=args.company_id,
                summary="E2E diagnosis",
                run_at=utc_now() - timedelta(days=1),
            )
            db.add(run)
            db.flush()
        db.add(
            DiagnosticFinding(
                run_id=run.id,
                company_id=args.company_id,
                dimension=args.dimension,
                problem_statement=args.problem,
                description=args.problem,
                category=args.category,
                severity=args.severity,
            )
        )
        db.commit()
    finally:
        db.close()


def cmd_report(args) -> None:
    """Upsert one run report and its findings from a JSON payload."""
    db = SessionLocal()
    try:
        run = db.get(ResearchRun, args.run_id)
        if run is None:
            raise SystemExit(f"no research run with id {args.run_id}")
        payload = json.loads(args.json)
        findings = payload.get("findings") or []
        values = {
            "company_id": run.company_id,
            "run_id": run.id,
            "version": int(payload.get("version") or 1),
            "generated_at": utc_now(),
            "executive_summary": payload.get("executiveSummary"),
            "sections": payload.get("sections") or {},
            "findings_count": len(findings),
            "ai_usage_json": payload.get("aiUsage"),
            "model": payload.get("model") or "e2e-model",
        }
        report = db.execute(
            select(IntelligenceReport).where(IntelligenceReport.run_id == run.id)
        ).scalar_one_or_none()
        if report is None:
            report = IntelligenceReport(**values)
            db.add(report)
            db.flush()
        else:
            for key, value in values.items():
                setattr(report, key, value)
            db.execute(delete(IntelligenceFinding).where(IntelligenceFinding.report_id == report.id))
        for finding in findings:
            db.add(
                IntelligenceFinding(
                    company_id=run.company_id,
                    report_id=report.id,
                    run_id=run.id,
                    dimension=finding.get("dimension", "research"),
                    title=finding["title"],
                    category=finding.get("category", "fact"),
                    description=finding.get("description"),
                    confidence=finding.get("confidence", 0.5),
                    evidence_ids=finding.get("evidenceIds") or [],
                    status="active",
                )
            )
        db.commit()
        print(report.id)
    finally:
        db.close()


def cmd_evidence(args) -> None:
    db = SessionLocal()
    try:
        run = _get_run(db, args.company_id)
        reliability = {"source": "website", "directness": "high", "relevance": "medium"}
        if args.reliability_json:
            reliability.update(json.loads(args.reliability_json))
        evidence = Evidence(
            run_id=run.id,
            company_id=args.company_id,
            source_url=args.url,
            source_type="website",
            source_title=args.title or None,
            dimension="website",
            extracted_statement=args.statement,
            supporting_excerpt=args.excerpt or args.statement,
            observation_date=utc_now().strftime("%Y-%m-%d"),
            classification="observed",
            verification_status="unverified",
            collected_at=utc_now(),
            reliability_json=reliability,
        )
        db.add(evidence)
        db.commit()
        db.refresh(evidence)
        print(evidence.id)
    finally:
        db.close()


def cmd_audit(args) -> None:
    """Seed one completed workflow audit with a mapped workflow and finding."""
    db = SessionLocal()
    try:
        audit = WorkflowAudit(
            company_id=args.company_id,
            status="completed",
            summary="Seeded workflow audit for UI verification.",
            model="seed",
            source="seed",
            ai_usage_json={"rejected": []},
        )
        db.add(audit)
        db.flush()
        workflow = Workflow(
            audit_id=audit.id,
            company_id=args.company_id,
            name="Seeded inbound qualification",
            category="lead_capture_qualification",
            objective="Turn inbound interest into a qualified conversation.",
            trigger="A prospect submits the contact form.",
            expected_outcome="A qualified prospect is contacted.",
            status="supported",
            confidence=0.6,
            rationale="Seeded from the contact page description.",
            evidence_ids=[],
        )
        db.add(workflow)
        db.flush()
        first_step = WorkflowStep(
            workflow_id=workflow.id,
            company_id=args.company_id,
            sequence=1,
            name="Receive inbound request",
            description="The founder reads the submitted form.",
            owner_role="Founder",
            tools=["Email"],
            inputs=["Submitted form"],
            outputs=["Qualified lead"],
            handoff_to="Sales",
            automation_level="manual",
            approval_point=False,
            bottleneck_notes="The queue waits for one person.",
            evidence_ids=[],
            is_inferred=False,
        )
        second_step = WorkflowStep(
            workflow_id=workflow.id,
            company_id=args.company_id,
            sequence=2,
            name="Book a call",
            description="The team schedules a call with the prospect.",
            owner_role="Sales",
            tools=["Calendar"],
            inputs=["Qualified lead"],
            outputs=["Booked call"],
            handoff_to="Prospect",
            automation_level="semi_automated",
            approval_point=True,
            bottleneck_notes="",
            evidence_ids=[],
            is_inferred=True,
        )
        db.add_all([first_step, second_step])
        db.flush()
        breakdown = explain_finding(
            impact=4,
            confidence=0.45,
            urgency=4,
            frequency_scale=2,
            effort=2,
            time_to_validate_days=14,
            dependency_count=1,
        )
        finding = WorkflowFinding(
            audit_id=audit.id,
            workflow_id=workflow.id,
            step_id=first_step.id,
            company_id=args.company_id,
            category="slow_handoff",
            problem="Inbound requests wait for one person before anyone replies.",
            business_impact="Prospects wait and may choose a competitor.",
            affected_stakeholders=["Founder", "Prospect"],
            root_cause_hypothesis="The inbound queue has no named owner.",
            confidence=0.45,
            confidence_basis="Seeded low-confidence finding.",
            evidence_limitations="Only public website evidence was collected.",
            validation_method="Compare submission-to-reply time before and after assigning an owner.",
            dependencies=["Shared inbox"],
            impact=4,
            urgency=4,
            frequency_scale=2,
            effort=2,
            time_to_validate_days=14,
            priority_score=breakdown["score"],
            priority_breakdown=breakdown,
            status="proposed",
            evidence_ids=[],
            metadata_json={"stepName": first_step.name},
        )
        db.add(finding)
        db.flush()
        db.add(
            WorkflowImprovement(
                finding_id=finding.id,
                company_id=args.company_id,
                improvement_type="ownership_handoff",
                description="Give the inbound queue a named owner and a daily review slot.",
                expected_benefit="Shorter reply time.",
                benefit_basis="hypothesis",
                required_tools=["Shared inbox"],
                dependencies=[],
                risks=["Owner capacity could become the next bottleneck."],
                effort=2,
                requires_approval=False,
                automation_opportunity=False,
                success_measure="Median submission-to-reply time.",
            )
        )
        db.add(
            Workflow(
                audit_id=audit.id,
                company_id=args.company_id,
                name="Marketing operations",
                category="marketing_operations",
                status="not_applicable",
                confidence=0.5,
                rationale="No marketing workflow evidence was recorded.",
            )
        )
        db.commit()
        print(audit.id)
    finally:
        db.close()


def cmd_intelligence_report(args) -> None:
    """Upsert one company-level intelligence report with sections and metadata."""
    db = SessionLocal()
    try:
        payload = json.loads(args.json)
        version = int(payload.get("version") or 1)
        findings = payload.get("findings") or []
        values = {
            "company_id": args.company_id,
            "run_id": None,
            "version": version,
            "generated_at": utc_now() - timedelta(minutes=10) + timedelta(minutes=version),
            "executive_summary": payload.get("executiveSummary"),
            "sections": payload.get("sections") or {},
            "findings_count": len(findings),
            "research_gaps": payload.get("researchGaps"),
            "ai_usage_json": payload.get("aiUsage"),
            "model": payload.get("model") or "e2e-model",
        }
        report = db.execute(
            select(IntelligenceReport).where(
                IntelligenceReport.company_id == args.company_id,
                IntelligenceReport.run_id.is_(None),
                IntelligenceReport.version == version,
            )
        ).scalar_one_or_none()
        if report is None:
            report = IntelligenceReport(**values)
            db.add(report)
            db.flush()
        else:
            for key, value in values.items():
                setattr(report, key, value)
            db.execute(delete(IntelligenceFinding).where(IntelligenceFinding.report_id == report.id))
        for finding in findings:
            db.add(
                IntelligenceFinding(
                    company_id=args.company_id,
                    report_id=report.id,
                    run_id=None,
                    dimension=finding.get("dimension", "positioning"),
                    title=finding["title"],
                    category=finding.get("category", "strength"),
                    description=finding.get("description"),
                    confidence=finding.get("confidence", 0.5),
                    severity=finding.get("severity"),
                    evidence_ids=finding.get("evidenceIds") or [],
                    root_cause_hypothesis=finding.get("rootCauseHypothesis"),
                    validation_method=finding.get("validationMethod"),
                    suggested_next_step=finding.get("suggestedNextStep"),
                    metadata_json=finding.get("metadata"),
                    status="active",
                )
            )
        db.commit()
        print(report.id)
    finally:
        db.close()


def cmd_platform_admin(args) -> None:
    """Grant platform-admin access to one E2E user (idempotent)."""
    db = SessionLocal()
    try:
        existing = db.execute(
            select(PlatformAdmin).where(
                PlatformAdmin.user_id == args.user_id,
                PlatformAdmin.revoked_at.is_(None),
            )
        ).scalar_one_or_none()
        if existing is not None:
            print(existing.id)
            return
        grant = PlatformAdmin(user_id=args.user_id, granted_at=utc_now(), reason="E2E platform admin")
        db.add(grant)
        db.commit()
        print(grant.id)
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="Upsert a research run and its pages")
    run_parser.add_argument("--company-id", required=True)
    run_parser.add_argument("--status", default="completed", choices=RUN_STATUSES)
    run_parser.add_argument("--pages", type=int, default=2)
    run_parser.add_argument("--error", default=None)
    run_parser.add_argument("--config-json", default=None, help="Run config (agents/discovery/report)")

    complete_parser = sub.add_parser("complete-run", help="Mark a research run completed")
    complete_parser.add_argument("run_id")

    finding_parser = sub.add_parser("finding", help="Seed a diagnostic finding")
    finding_parser.add_argument("--company-id", required=True)
    finding_parser.add_argument("--dimension", required=True)
    finding_parser.add_argument("--problem", required=True)
    finding_parser.add_argument("--severity", type=int, default=4)
    finding_parser.add_argument("--category", default="confirmed_issue")

    evidence_parser = sub.add_parser("evidence", help="Seed a research evidence row")
    evidence_parser.add_argument("--company-id", required=True)
    evidence_parser.add_argument("--url", required=True)
    evidence_parser.add_argument("--statement", required=True)
    evidence_parser.add_argument("--title", default=None)
    evidence_parser.add_argument("--excerpt", default=None)
    evidence_parser.add_argument("--reliability-json", default=None)

    report_parser = sub.add_parser("report", help="Upsert a run's intelligence report and findings")
    report_parser.add_argument("--run-id", required=True)
    report_parser.add_argument("--json", required=True)

    audit_parser = sub.add_parser("audit", help="Seed a completed workflow audit")
    audit_parser.add_argument("--company-id", required=True)

    intelligence_parser = sub.add_parser("intelligence-report", help="Seed a company-level intelligence report")
    intelligence_parser.add_argument("--company-id", required=True)
    intelligence_parser.add_argument("--json", required=True)

    platform_admin_parser = sub.add_parser("platform-admin", help="Grant platform-admin access to a user")
    platform_admin_parser.add_argument("--user-id", required=True)

    args = parser.parse_args()
    {
        "run": cmd_run,
        "complete-run": cmd_complete_run,
        "finding": cmd_finding,
        "evidence": cmd_evidence,
        "report": cmd_report,
        "audit": cmd_audit,
        "intelligence-report": cmd_intelligence_report,
        "platform-admin": cmd_platform_admin,
    }[args.command](args)


if __name__ == "__main__":
    main()
