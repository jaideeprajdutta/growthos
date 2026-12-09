"""Run Stage 3 against a company's existing Stage 1 and Stage 2 data.

This is the real-data validation harness: it never creates research, evidence
or diagnoses, so no production credits are spent repeating earlier stages. If a
company has no Stage 1/2 data in the database you point it at, it reports the
exact missing input and skips that company.

Usage (from ``backend/``):

    .venv/Scripts/python.exe scripts/validate_stage3.py --company "Agent Card" --company Allbirds
    .venv/Scripts/python.exe scripts/validate_stage3.py --company "Agent Card" --force

Requires ``DATABASE_URL`` and a configured AI provider in the environment.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sqlalchemy import func, select  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    Company,
    DiagnosticFinding,
    DiagnosticRun,
    Evidence,
    Experiment,
    GrowthStrategy,
    IntelligenceReport,
)
from app.strategies import generate_strategies  # noqa: E402


def _companies(db, names: list[str]) -> list[Company]:
    found: list[Company] = []
    for name in names:
        matches = db.execute(
            select(Company).where(func.lower(Company.name).contains(name.lower())).order_by(Company.name)
        ).scalars().all()
        if not matches:
            print(f"SKIP {name!r}: no company with that name in this database.")
            continue
        found.extend(matches)
    return found


def _stage_inputs(db, company: Company) -> tuple[int, int, int, int]:
    evidence = db.execute(
        select(func.count(Evidence.id)).where(Evidence.company_id == company.id)
    ).scalar_one()
    reports = db.execute(
        select(func.count(IntelligenceReport.id)).where(IntelligenceReport.company_id == company.id)
    ).scalar_one()
    findings = db.execute(
        select(func.count(DiagnosticFinding.id)).where(DiagnosticFinding.company_id == company.id)
    ).scalar_one()
    diagnosis_runs = db.execute(
        select(func.count(DiagnosticRun.id)).where(DiagnosticRun.company_id == company.id)
    ).scalar_one()
    return int(evidence), int(reports), int(diagnosis_runs), int(findings)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Stage 3 on existing Stage 1/2 data.")
    parser.add_argument("--company", action="append", required=True, help="Company name (repeatable, substring match).")
    parser.add_argument("--force", action="store_true", help="Regenerate existing strategies (snapshots history).")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        companies = _companies(db, args.company)
        if not companies:
            return 1
        exit_code = 0
        for company in companies:
            evidence, reports, diagnosis_runs, findings = _stage_inputs(db, company)
            print(f"\n== {company.name} ({company.id})")
            print(
                f"   Stage 1: {reports} intelligence report(s), {evidence} evidence record(s) | "
                f"Stage 2: {diagnosis_runs} diagnostic run(s), {findings} finding(s)"
            )
            if diagnosis_runs == 0 or findings == 0:
                print("   BLOCKED: no Stage 2 diagnosis in this database. Run the diagnosis first (Stage 2), not new research.")
                exit_code = 2
                continue
            try:
                outcome = generate_strategies(db, company.id, force=args.force)
            except Exception as exc:  # report honestly, keep going with other companies
                print(f"   FAILED: {type(exc).__name__}: {exc}")
                exit_code = 2
                continue
            print(
                f"   {outcome.status}: {outcome.created} created, {outcome.updated} updated, "
                f"{outcome.skipped} skipped, {outcome.experiments_created} experiment(s) created, "
                f"{outcome.experiments_updated} updated, model={outcome.model}"
            )
            for rejected in outcome.rejected:
                print(f"   rejected {rejected['kind']}: {rejected['title']} - {rejected['reason']}")
            strategies = db.execute(
                select(GrowthStrategy)
                .where(GrowthStrategy.company_id == company.id)
                .order_by(GrowthStrategy.priority_score.desc())
            ).scalars().all()
            for strategy in strategies:
                experiments = db.execute(
                    select(Experiment).where(Experiment.strategy_id == strategy.id)
                ).scalars().all()
                print(
                    f"   - [{strategy.priority_score}] {strategy.title} "
                    f"({strategy.growth_lever}, v{strategy.version}, {len(experiments)} experiment(s))"
                )
                for experiment in experiments:
                    design = experiment.design_json or {}
                    print(f"       · {experiment.name} - primary metric: {design.get('primaryMetric') or experiment.success_metric}")
        return exit_code
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
