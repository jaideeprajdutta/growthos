"""Evidence uniqueness: DB guarantee, concurrency, idempotency and isolation."""

import threading

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models import Base, Evidence, ResearchPage, ResearchRun
from app.repositories import evidence_repository
from tests.helpers import make_company


def _run(db, company) -> ResearchRun:
    run = ResearchRun(company_id=company.id, source_url="https://acme.test/", status="completed")
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _page(db, run, url: str = "https://acme.test/page") -> ResearchPage:
    page = ResearchPage(
        run_id=run.id,
        url=url,
        status="scanned",
        title="Page",
        extracted_text="Acme builds launch software for small teams. " * 4,
        word_count=32,
    )
    db.add(page)
    db.commit()
    db.refresh(page)
    return page


def test_database_rejects_a_duplicate_run_source(db):
    company = make_company(db)
    run = _run(db, company)
    db.add(
        Evidence(run_id=run.id, company_id=company.id, source_url="https://acme.test/x", source_type="website", dimension="website")
    )
    db.commit()
    db.add(
        Evidence(run_id=run.id, company_id=company.id, source_url="https://acme.test/x", source_type="website", dimension="website")
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_create_page_evidence_is_idempotent(db):
    company = make_company(db)
    run = _run(db, company)
    page = _page(db, run)

    first = evidence_repository.create_page_evidence(db, run=run, page=page)
    db.commit()
    second = evidence_repository.create_page_evidence(db, run=run, page=page)
    db.commit()

    assert first.id == second.id
    assert db.execute(select(func.count(Evidence.id))).scalar_one() == 1


def test_same_source_url_is_allowed_in_another_run_and_workspace(db):
    company = make_company(db)
    other = make_company(db, name="Other Co", website="https://other.test")
    run_a = _run(db, company)
    run_b = _run(db, company)
    run_other = _run(db, other)
    for run in (run_a, run_b, run_other):
        evidence_repository.create_page_evidence(db, run=run, page=_page(db, run))
        db.commit()

    # Uniqueness is per run, never global: separate runs and workspaces keep
    # their own evidence for the same URL.
    assert db.execute(select(func.count(Evidence.id))).scalar_one() == 3


def test_concurrent_evidence_inserts_keep_one_row(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'evidence.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(autoflush=False, autocommit=False, bind=engine)
    setup = factory()
    company = make_company(setup)
    run = _run(setup, company)
    page = _page(setup, run)
    run_id, page_id = run.id, page.id
    setup.close()

    ids: list[str] = []
    errors: list[Exception] = []
    barrier = threading.Barrier(2)

    def worker() -> None:
        session = factory()
        try:
            barrier.wait(timeout=10)
            page_row = session.get(ResearchPage, page_id)
            run_row = session.get(ResearchRun, run_id)
            evidence = evidence_repository.create_page_evidence(session, run=run_row, page=page_row)
            session.commit()
            ids.append(evidence.id)
        except Exception as exc:  # pragma: no cover - surfaced by the assertion
            errors.append(exc)
            session.rollback()
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert errors == []
    assert len(set(ids)) == 1
    verify = factory()
    try:
        assert verify.execute(select(func.count(Evidence.id))).scalar_one() == 1
    finally:
        verify.close()
        engine.dispose()
