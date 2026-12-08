"""Evidence repository — traceable, company-scoped evidence records."""

import re

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import DomainValidationError
from app.models import Evidence, ResearchPage
from app.models.base import utc_now
from app.research import evidence_quality

MIN_STATEMENT_CHARS = 40
MAX_STATEMENT_CHARS = 500


def list_evidence(
    db: Session,
    company_id: str,
    run_id: str | None = None,
    dimension: str | None = None,
    limit: int = 200,
) -> list[Evidence]:
    query = select(Evidence).where(Evidence.company_id == company_id)
    if run_id:
        query = query.where(Evidence.run_id == run_id)
    if dimension:
        query = query.where(Evidence.dimension == dimension)
    return db.execute(query.order_by(Evidence.collected_at.desc(), Evidence.id.desc()).limit(limit)).scalars().all()


def get_evidence(db: Session, evidence_id: str, company_id: str) -> Evidence | None:
    return db.execute(
        select(Evidence).where(Evidence.id == evidence_id, Evidence.company_id == company_id)
    ).scalar_one_or_none()


def validate_evidence_ids(db: Session, company_id: str, evidence_ids: list[str] | None) -> None:
    """Reject evidence IDs that do not exist in this company."""
    if not evidence_ids:
        return
    unique_ids = set(evidence_ids)
    valid_ids = set(
        db.execute(
            select(Evidence.id).where(Evidence.company_id == company_id, Evidence.id.in_(unique_ids))
        ).scalars().all()
    )
    invalid = sorted(unique_ids - valid_ids)
    if invalid:
        raise DomainValidationError(f"Evidence not found for this company: {', '.join(invalid)}.")


def _statement_from_text(text: str) -> str:
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        cleaned = sentence.strip()
        if len(cleaned) >= MIN_STATEMENT_CHARS:
            return cleaned[:MAX_STATEMENT_CHARS]
    return text[:MAX_STATEMENT_CHARS].strip()


def delete_page_evidence(db: Session, run_id: str, source_url: str) -> None:
    """Remove evidence for a page before re-creating it after a retry."""
    db.execute(delete(Evidence).where(Evidence.run_id == run_id, Evidence.source_url == source_url))


def _image_excerpt(image_analyses: list[dict], excerpt_chars: int) -> str | None:
    """Render image readings as an explicitly labelled, unverified excerpt."""
    lines: list[str] = []
    for item in image_analyses:
        description = str(item.get("description") or "").strip()
        if not description:
            continue
        page = item.get("page")
        index = item.get("imageIndex")
        location = f"[page {page} image {index}]" if page is not None else "[image]"
        lines.append(f"{location} IMAGE-DERIVED (unverified): {description}")
    return "\n".join(lines)[:excerpt_chars] or None


def create_page_evidence(
    db: Session,
    run,
    page: ResearchPage,
    excerpt_chars: int = 4000,
    statement: str | None = None,
    source_type: str = "website",
    agent: str | None = None,
    extraction: str = "html",
    discovery: dict | None = None,
    image_analyses: list[dict] | None = None,
    image_analysis_detail: str | None = None,
    classification: str = "observed",
) -> Evidence:
    """Create or refresh the evidence record for a scanned research page.

    The statement prefers the page summary (meta description or first
    meaningful sentence), then the title, then the extracted text. The excerpt
    is the cleaned page content, so it supports the statement rather than
    starting with navigation chrome.

    ``source_type``/``agent`` let the multi-agent research pipeline record which
    research responsibility discovered a source; defaults keep the original
    single-crawler behaviour.

    ``image_analyses`` are attributed, unverified readings of embedded images.
    They are stored under ``reliability["imageAnalysis"]`` with the provider,
    model, page, image index, confidence and limitations, and the evidence is
    never presented as a verified textual fact. Pages with no text but image
    readings use ``classification="interpreted"``.
    """
    text = page.extracted_text or ""
    resolved_statement = (statement or "").strip()
    if len(resolved_statement) < MIN_STATEMENT_CHARS:
        if text:
            resolved_statement = _statement_from_text(text)
        elif image_analyses:
            resolved_statement = "Image-derived interpretation of embedded visuals; unverified."
        else:
            resolved_statement = (page.title or "").strip()

    category = evidence_quality.classify_evidence(page.url, page.title or "", text)
    domain = evidence_quality.source_domain(page.url)
    independent = not evidence_quality.is_company_domain(domain, run.source_url)
    reliability: dict = {
        "source": source_type,
        "agent": agent,
        "extraction": extraction,
        "directness": "high" if agent in (None, "website") else "medium",
        "relevance": "medium",
        "recency": page.extracted_at.isoformat() if page.extracted_at else None,
        # Evidence quality metadata used by deterministic ranking and by the
        # report's confidence calibration (self-published pages are not
        # independent confirmations).
        "category": category,
        "domain": domain,
        "selfPublished": not independent,
        "sourceClass": "independent" if independent else "company",
    }
    if discovery:
        # Provider, query, publication date and source attribution survive
        # into evidence so a finding can be traced back to how it was found.
        reliability["discovery"] = {key: value for key, value in discovery.items() if value is not None}
    if image_analyses:
        reliability["imageAnalysis"] = image_analyses
        reliability["imageAnalysisCaveat"] = (
            "Image-derived interpretations are unverified model readings, not textual facts."
        )
        if image_analysis_detail:
            reliability["imageAnalysisDetail"] = image_analysis_detail

    values = {
        "source_title": page.title or None,
        "source_type": source_type,
        "extracted_statement": resolved_statement[:MAX_STATEMENT_CHARS] or None,
        "supporting_excerpt": (
            evidence_quality.select_excerpt(text, category, excerpt_chars)
            if text
            else _image_excerpt(image_analyses or [], excerpt_chars)
        ),
        "observation_date": page.extracted_at.strftime("%Y-%m-%d") if page.extracted_at else None,
        "collected_at": utc_now(),
        "dimension": agent or source_type,
        "classification": classification,
        "reliability_json": reliability,
        "verification_status": "unverified",
    }

    def apply(target: Evidence) -> Evidence:
        for field, value in values.items():
            setattr(target, field, value)
        return target

    existing = db.execute(
        select(Evidence).where(Evidence.run_id == run.id, Evidence.source_url == page.url)
    ).scalar_one_or_none()
    if existing is not None:
        return apply(existing)

    evidence = Evidence(
        run_id=run.id,
        company_id=run.company_id,
        source_url=page.url,
        **values,
    )
    try:
        # A savepoint keeps the caller's page transaction intact if another
        # worker inserted the same (run, source URL) first.
        with db.begin_nested():
            db.add(evidence)
            db.flush()
    except IntegrityError:
        existing = db.execute(
            select(Evidence).where(Evidence.run_id == run.id, Evidence.source_url == page.url)
        ).scalar_one_or_none()
        if existing is None:
            raise
        return apply(existing)
    return evidence
