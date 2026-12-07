"""Modular external-source discovery for company research.

The company's own website and sitemap are the primary sources. Credible news
RSS feeds add recent external coverage. Wikipedia is supplementary only and is
never treated as a primary company-research source.

Discovery only *finds* URLs: fetching and extraction stay in the existing
research pool, which already enforces robots.txt, SSRF protection and page/time
budgets. Every hit keeps its provider, query, publication date and source name
so evidence can record where it came from.
"""

import json
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from urllib.parse import quote_plus, urlparse, urlunsplit

from app.research.crawler import normalize_url
from app.research.sitemap import SITEMAP_URLS, parse_sitemap
from app.research.url_safety import UnsafeUrlError, fetch_text as _safe_fetch_text, is_safe_url

TIMEOUT_SECONDS = 12.0
MAX_RESULTS_PER_PROVIDER = 5
# DNS validation is per candidate; cap how many untrusted URLs one provider
# may make us resolve.
MAX_CANDIDATE_URLS = 100


@dataclass(frozen=True)
class SearchHit:
    """One discovered URL with full provenance."""

    url: str
    title: str
    provider: str
    query: str
    published_at: str | None = None
    source: str | None = None

    def as_metadata(self) -> dict[str, str | None]:
        return {
            "provider": self.provider,
            "query": self.query,
            "publishedAt": self.published_at,
            "source": self.source,
        }


@dataclass
class DiscoveryResult:
    hits: list[SearchHit] = field(default_factory=list)
    providers: list[dict] = field(default_factory=list)

    @property
    def urls(self) -> list[str]:
        return [hit.url for hit in self.hits]


def fetch_text(url: str, timeout: float = TIMEOUT_SECONDS) -> str:
    """Default fetcher: same SSRF/redirect checks and byte cap as research.

    Tests inject their own fetcher, so this only runs in production.
    """
    text, _final_url = _safe_fetch_text(url, timeout=timeout)
    return text


def _validated_hit(
    url: str,
    *,
    title: str,
    provider: str,
    query: str,
    published_at: str | None,
    source: str | None,
    validator,
) -> SearchHit | None:
    """Reject malformed, non-HTTP and SSRF-unsafe URLs before they are fetched."""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    try:
        validator(url)
    except (UnsafeUrlError, ValueError, OSError):
        return None
    return SearchHit(
        url=normalize_url(url),
        title=title.strip(),
        provider=provider,
        query=query,
        published_at=published_at or None,
        source=source or None,
    )


def website_hits(
    source_url: str,
    *,
    fetch=fetch_text,
    validator=is_safe_url,
    limit: int = MAX_RESULTS_PER_PROVIDER,
) -> list[SearchHit]:
    """Primary source: the company's own sitemap."""
    parsed = urlparse(source_url)
    base = urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
    for path in SITEMAP_URLS:
        try:
            text = fetch(base + path)
        except Exception:
            continue
        hits = []
        for examined, loc in enumerate(parse_sitemap(text, base)):
            if examined >= MAX_CANDIDATE_URLS:
                break
            hit = _validated_hit(
                loc,
                title="",
                provider="company-sitemap",
                query=source_url,
                published_at=None,
                source=parsed.netloc,
                validator=validator,
            )
            if hit is not None:
                hits.append(hit)
            if len(hits) >= limit:
                break
        if hits:
            return hits
    return []


def _parse_rss(text: str, *, provider: str, query: str, validator, limit: int) -> list[SearchHit]:
    upper = text[:200_000].upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    hits: list[SearchHit] = []
    for examined, item in enumerate(root.iter("item")):
        if examined >= MAX_CANDIDATE_URLS:
            break
        link = (item.findtext("link") or "").strip()
        title = (item.findtext("title") or "").strip()
        published = (item.findtext("pubDate") or "").strip() or None
        source_el = item.find("source")
        source = (source_el.text or "").strip() if source_el is not None else None
        hit = _validated_hit(
            link,
            title=title,
            provider=provider,
            query=query,
            published_at=published,
            source=source,
            validator=validator,
        )
        if hit is not None:
            hits.append(hit)
        if len(hits) >= limit:
            break
    return hits


def news_rss_hits(
    company: str,
    *,
    fetch=fetch_text,
    validator=is_safe_url,
    limit: int = MAX_RESULTS_PER_PROVIDER,
) -> list[SearchHit]:
    """Credible news coverage via Google News RSS (free, no key)."""
    query = f'"{company}"'
    url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"
    text = fetch(url)
    return _parse_rss(text, provider="google-news", query=company, validator=validator, limit=limit)


def wikipedia_hits(
    company: str,
    *,
    fetch=fetch_text,
    validator=is_safe_url,
    limit: int = 2,
) -> list[SearchHit]:
    """Supplementary context only - never a primary company source."""
    url = (
        "https://en.wikipedia.org/w/api.php?action=opensearch&format=json"
        f"&limit={limit}&search={quote_plus(company)}"
    )
    payload = json.loads(fetch(url) or "[]")
    titles = payload[1] if len(payload) > 1 and isinstance(payload[1], list) else []
    urls = payload[3] if len(payload) > 3 and isinstance(payload[3], list) else []
    hits: list[SearchHit] = []
    for title, link in zip(titles, urls):
        hit = _validated_hit(
            str(link),
            title=str(title),
            provider="wikipedia",
            query=company,
            published_at=None,
            source="Wikipedia",
            validator=validator,
        )
        if hit is not None:
            hits.append(hit)
    return hits


def discover_sources(
    company_name: str,
    source_url: str,
    *,
    fetch=fetch_text,
    validator=is_safe_url,
    limit: int = MAX_RESULTS_PER_PROVIDER,
) -> DiscoveryResult:
    """Run every provider independently, dedupe URLs and report each outcome.

    One failing or slow provider never discards the others' hits.
    """
    result = DiscoveryResult()
    seen: set[str] = set()
    providers = (
        ("company-sitemap", "primary", lambda: website_hits(source_url, fetch=fetch, validator=validator, limit=limit)),
        ("google-news", "primary", lambda: news_rss_hits(company_name, fetch=fetch, validator=validator, limit=limit)),
        ("wikipedia", "supplementary", lambda: wikipedia_hits(company_name, fetch=fetch, validator=validator)),
    )
    for name, role, run in providers:
        started = time.monotonic()
        try:
            hits = run()
        except Exception as exc:  # provider timeout, HTTP error, malformed body
            result.providers.append(
                {
                    "provider": name,
                    "role": role,
                    "status": "failed",
                    "hits": 0,
                    "detail": str(exc)[:200] or "Provider failed.",
                    "durationMs": int((time.monotonic() - started) * 1000),
                }
            )
            continue
        fresh = []
        for hit in hits:
            if hit.url in seen:
                continue
            seen.add(hit.url)
            fresh.append(hit)
        result.hits.extend(fresh)
        result.providers.append(
            {
                "provider": name,
                "role": role,
                "status": "completed" if fresh else "empty",
                "hits": len(fresh),
                "detail": None,
                "durationMs": int((time.monotonic() - started) * 1000),
            }
        )
    return result
