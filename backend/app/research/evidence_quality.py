"""Transparent evidence classification, excerpt selection and ranking.

The report prompt has a hard character budget, so *which* evidence reaches the
model matters more than how much was collected. Ranking is deterministic and
explainable: category relevance, independence from the company's own domain,
completeness and recency. Legal boilerplate and giant changelogs no longer
outrank a concise pricing or announcement page.
"""

import re
from datetime import datetime, timezone
from urllib.parse import urlparse

CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("pricing", ("pricing", "plans", "billing", "monetisation", "monetization")),
    ("funding", ("raise", "raised", "funding", "investor", "seed", "series-a", "valuation")),
    ("competitors", ("competitor", "alternative", "compare", "versus", "/vs", "substitute")),
    ("customers", ("customer", "case-stud", "case stud", "testimonial", "stories", "review")),
    ("market", ("market", "industry", "trend", "survey", "report")),
    ("product", ("product", "feature", "vault", "issuing", "opencommerce", "voice", "mcp", "docs", "api")),
    ("team", ("about", "team", "career", "founder", "company")),
    ("news", ("blog", "news", "update", "changelog", "release", "announcement")),
    ("legal", ("terms", "privacy", "policy", "legal", "compliance", "authorized")),
)

CATEGORY_WEIGHTS: dict[str, float] = {
    "pricing": 1.0,
    "funding": 1.0,
    "competitors": 0.95,
    "customers": 0.9,
    "product": 0.9,
    "market": 0.85,
    "team": 0.75,
    "news": 0.7,
    "other": 0.5,
    "legal": 0.25,
}


def source_domain(url: str) -> str:
    return (urlparse(url or "").hostname or "").lower().removeprefix("www.")


def is_company_domain(domain: str, company_url: str | None) -> bool:
    company = source_domain(company_url or "")
    return bool(domain and company and (domain == company or domain.endswith("." + company)))


def classify_evidence(url: str, title: str = "", text: str = "") -> str:
    """Best-effort category from URL/title first, then body keywords."""
    head = f"{url} {title}".lower()
    for category, needles in CATEGORY_RULES:
        if any(needle in head for needle in needles):
            return category
    body = (text or "")[:5000].lower()
    best_category, best_score = "other", 0
    for category, needles in CATEGORY_RULES:
        score = sum(1 for needle in needles if needle in body)
        if score > best_score:
            best_category, best_score = category, score
    return best_category


def select_excerpt(text: str, category: str, max_chars: int = 4000) -> str:
    """Section-aware excerpt: keep the lead plus the most relevant passages.

    Paragraphs are scored by category keywords and length, selected within the
    budget, then restored to document order. Useful content from the middle of
    a long changelog or policy survives instead of blind head truncation.
    """
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    paragraphs = [part.strip() for part in re.split(r"\n{2,}", text) if part.strip()]
    if not paragraphs:
        return text[:max_chars]
    needles = dict(CATEGORY_RULES).get(category, ())
    scored = []
    for index, paragraph in enumerate(paragraphs):
        hits = sum(1 for needle in needles if needle in paragraph.lower())
        # Relevance dominates length: a short pricing sentence must beat a
        # long block of boilerplate, while the lead paragraph gets a nudge.
        score = hits * 10_000 + min(len(paragraph), 400) + (50 if index == 0 else 0)
        scored.append((score, index, paragraph))
    chosen: list[tuple[int, str]] = []
    used = 0
    for _score, index, paragraph in sorted(scored, reverse=True):
        separator = 2 if chosen else 0  # "\n\n" between kept paragraphs
        room = max_chars - used - separator
        if room <= 0:
            break
        piece = paragraph[:room]
        chosen.append((index, piece))
        used += len(piece) + separator
    chosen.sort()
    return "\n\n".join(piece for _index, piece in chosen)[:max_chars]


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def evidence_score(evidence, company_url: str | None) -> tuple[float, str, str, bool]:
    """Return (score, category, domain, independent) for one evidence row."""
    reliability = evidence.reliability_json or {}
    category = reliability.get("category") or classify_evidence(
        evidence.source_url or "", evidence.source_title or "", evidence.extracted_statement or ""
    )
    domain = reliability.get("domain") or source_domain(evidence.source_url or "")
    independent = not is_company_domain(domain, company_url)
    score = CATEGORY_WEIGHTS.get(category, 0.5) * 100
    if independent:
        score += 40  # independent corroboration beats more self-published pages
    if evidence.extracted_statement:
        score += 10
    if evidence.supporting_excerpt:
        score += 10
    collected = _as_utc(evidence.collected_at)
    if collected is not None:
        age_days = max(0.0, (datetime.now(timezone.utc) - collected).total_seconds() / 86400)
        score += max(0.0, 15.0 - min(age_days, 15.0))
    # Rounded so wall-clock noise cannot reorder ties between calls; the id is
    # the deterministic tie-breaker in rank_evidence.
    return round(score, 6), category, domain, independent


def rank_evidence(
    rows: list,
    company_url: str | None,
    *,
    max_records: int = 40,
    max_chars: int = 20_000,
) -> tuple[list, bool]:
    """Deduplicate, rank and budget evidence for the AI prompt.

    Returns ``(selected_rows, truncated)``. Rows keep their original identity
    and provenance; only selection changes.
    """
    scored = []
    for row in rows:
        score, category, domain, independent = evidence_score(row, company_url)
        scored.append((score, row, category, domain, independent))

    # Drop near-duplicates from the same domain, keeping the best-scored row.
    seen: set[tuple[str, str]] = set()
    unique = []
    for score, row, category, domain, independent in sorted(scored, key=lambda item: (-item[0], item[1].id)):
        fingerprint = (
            domain,
            ((row.extracted_statement or row.supporting_excerpt or "")[:160]).strip().lower(),
        )
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        unique.append((score, row))

    selected = []
    used = 0
    truncated = False
    for _score, row in unique:
        cost = (
            len(row.extracted_statement or "")
            + min(len(row.supporting_excerpt or ""), 800)
            + len(row.source_url or "")
            + 120
        )
        if len(selected) >= max_records or (selected and used + cost > max_chars):
            truncated = True
            break
        selected.append(row)
        used += cost
    return selected, truncated


def diversity_summary(rows: list, company_url: str | None) -> dict:
    """Domain/independence summary for prompt calibration and report metadata."""
    domains: dict[str, int] = {}
    for row in rows:
        domain = source_domain(row.source_url or "")
        if domain:
            domains[domain] = domains.get(domain, 0) + 1
    independent = sorted(domain for domain in domains if not is_company_domain(domain, company_url))
    return {
        "domains": domains,
        "independentDomains": independent,
        "singleDomain": len(domains) == 1,
        "totalRecords": len(rows),
    }
