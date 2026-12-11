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
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field, replace
from urllib.parse import parse_qs, quote_plus, unquote, urlparse, urlunsplit

from app.research.crawler import normalize_url
from app.research.sitemap import SITEMAP_URLS, parse_sitemap
from app.research.url_safety import (
    UnsafeUrlError,
    fetch_text as _safe_fetch_text,
    is_safe_url,
    resolve_url as _safe_resolve_url,
)

TIMEOUT_SECONDS = 12.0
MAX_RESULTS_PER_PROVIDER = 5
# DNS validation is per candidate; cap how many untrusted URLs one provider
# may make us resolve.
MAX_CANDIDATE_URLS = 100


# Redirector hosts whose URLs are not the real source. They are resolved to
# the publisher before robots/content fetching.
REDIRECTOR_HOSTS = ("news.google.com",)
REFERENCE_DOMAINS = ("wikipedia.org", "wikidata.org")
COMMUNITY_DOMAINS = (
    "reddit.com",
    "news.ycombinator.com",
    "quora.com",
    "stackexchange.com",
    "stackoverflow.com",
    "producthunt.com",
    "g2.com",
    "trustpilot.com",
    "capterra.com",
    "getapp.com",
)
#: Review/community sources where a bare company-name title is expected and
#: should not be downgraded by the topical identity filter.
VOICE_DOMAINS = COMMUNITY_DOMAINS + ("gartner.com", "softwareadvice.com", "trustradius.com")
_IDENTITY_STOPWORDS = frozenset(
    "the and for with from into your their our this that company platform software website web app "
    "apps online service services business reviews review customers customer best top about more "
    "read all new".split()
)


def _identity_tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z]{4,}", (text or "").lower())
        if token not in _IDENTITY_STOPWORDS
    }


def source_domain(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def _matches(domain: str, suffixes: tuple[str, ...]) -> bool:
    return any(domain == suffix or domain.endswith("." + suffix) for suffix in suffixes)


def _is_company_domain(domain: str, company_url: str) -> bool:
    company = source_domain(company_url)
    return bool(domain and company and (domain == company or domain.endswith("." + company)))


def domain_kind(domain: str, company_url: str) -> str:
    """company | reference | community | independent editorial."""
    if _is_company_domain(domain, company_url):
        return "company"
    if _matches(domain, REFERENCE_DOMAINS):
        return "reference"
    if _matches(domain, COMMUNITY_DOMAINS):
        return "community"
    return "independent"


def hit_relevance(hit: "SearchHit", company_name: str, company_context: str = "") -> str:
    """Honest relevance hint; never used to invent coverage.

    Company-sitemap URLs are company-owned by definition. A news title naming
    the company is high; a partial name match is medium; anything else is low
    (namesake ambiguity for generic company names).

    When the site's own scanned text is available, an external hit that
    mentions the company name but shares no meaningful vocabulary with the
    company is downgraded to low. Review/community domains are exempt because
    their titles are often just "Company reviews".
    """
    if hit.provider == "company-sitemap":
        return "high"
    title = (hit.title or "").lower()
    name = (company_name or "").strip().lower()
    if not title:
        relevance = "medium" if hit.provider == "wikipedia" else "low"
    elif name and name in title:
        relevance = "high"
    else:
        tokens = [token for token in re.split(r"\W+", name) if len(token) >= 4]
        relevance = "medium" if tokens and any(token in title for token in tokens) else "low"

    if relevance != "low" and company_context:
        domain = source_domain(hit.url)
        if not _matches(domain, VOICE_DOMAINS):
            company_tokens = _identity_tokens(company_name)
            title_tokens = _identity_tokens(title) - company_tokens
            context_tokens = _identity_tokens(company_context) - company_tokens
            if title_tokens and context_tokens and not (title_tokens & context_tokens):
                return "low"
    return relevance


@dataclass(frozen=True)
class SearchHit:
    """One discovered URL with full provenance.

    ``url`` is the fetchable URL. When a redirector was resolved, the original
    discovery URL is kept in ``discovery_url``; failed resolutions keep their
    reason in ``resolution_error`` and are excluded from fetch targets.
    """

    url: str
    title: str
    provider: str
    query: str
    published_at: str | None = None
    source: str | None = None
    discovery_url: str | None = None
    resolution_error: str | None = None
    #: high | medium | low | unknown (title/company match, see hit_relevance)
    relevance: str = "unknown"

    @property
    def fetchable(self) -> bool:
        return self.resolution_error is None

    def as_metadata(self) -> dict[str, str | None]:
        return {
            "provider": self.provider,
            "query": self.query,
            "publishedAt": self.published_at,
            "source": self.source,
            "domain": source_domain(self.url),
            "discoveryUrl": self.discovery_url,
            "resolutionError": self.resolution_error,
            "relevance": self.relevance,
        }


@dataclass
class DiscoveryResult:
    hits: list[SearchHit] = field(default_factory=list)
    providers: list[dict] = field(default_factory=list)
    #: Domain/source-type coverage summary for the report and UI.
    diversity: dict = field(default_factory=dict)

    @property
    def urls(self) -> list[str]:
        return [hit.url for hit in self.hits if hit.fetchable]

    def urls_for(self, *providers: str) -> list[str]:
        """Fetchable URLs from specific providers, in discovery order."""
        allowed = set(providers)
        return [hit.url for hit in self.hits if hit.fetchable and hit.provider in allowed]


def resolve_hit(hit: SearchHit, *, resolve=_safe_resolve_url) -> SearchHit:
    """Resolve redirector URLs to the publisher, preserving the original.

    Every redirect hop is validated by ``resolve_url`` (SSRF-safe); robots and
    content checks later apply to the resolved publisher domain.
    """
    if source_domain(hit.url) not in REDIRECTOR_HOSTS:
        return hit
    try:
        final_url, status = resolve(hit.url)
    except Exception as exc:  # blocked hop, timeout, redirect loop
        return replace(hit, resolution_error=str(exc)[:200] or "Redirect resolution failed.")
    if status >= 400:
        return replace(hit, resolution_error=f"Publisher resolution returned HTTP {status}.")
    if source_domain(final_url) in REDIRECTOR_HOSTS or final_url == hit.url:
        return replace(hit, resolution_error="The redirector did not expose a publisher URL.")
    return replace(hit, url=normalize_url(final_url), discovery_url=hit.url)


_RETRYABLE_RESOLUTION_RE = re.compile(
    r"\b(?:429|500|502|503|504)\b|timed?\s*out|timeout|temporar", re.IGNORECASE
)


def is_retryable_resolution(error: str | None) -> bool:
    """Whether a publisher-resolution failure is worth one bounded retry."""
    return bool(error and _RETRYABLE_RESOLUTION_RE.search(error))


def source_diversity(hits: list[SearchHit], company_url: str) -> dict:
    """Domain and source-kind summary; proportional, never a quota."""
    fetchable = [hit for hit in hits if hit.fetchable]
    domains = Counter(source_domain(hit.url) for hit in fetchable)
    domains.pop("", None)
    by_kind: dict[str, list[str]] = {"company": [], "independent": [], "reference": [], "community": []}
    for domain in sorted(domains):
        by_kind[domain_kind(domain, company_url)].append(domain)
    return {
        "domains": dict(domains),
        "companyDomains": by_kind["company"],
        "independentDomains": by_kind["independent"],
        "referenceDomains": by_kind["reference"],
        "communityDomains": by_kind["community"],
        "companyUrls": sum(domains[domain] for domain in by_kind["company"]),
        "independentUrls": sum(domains[domain] for domain in by_kind["independent"]),
        "referenceUrls": sum(domains[domain] for domain in by_kind["reference"]),
        "communityUrls": sum(domains[domain] for domain in by_kind["community"]),
        "lowRelevanceUrls": sum(1 for hit in fetchable if hit.relevance == "low"),
        "totalUrls": sum(domains.values()),
        "singleDomain": len(domains) == 1,
    }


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
    query: str | None = None,
    provider: str = "google-news",
    fetch=fetch_text,
    validator=is_safe_url,
    limit: int = MAX_RESULTS_PER_PROVIDER,
) -> list[SearchHit]:
    """Credible news coverage via Google News RSS (free, no key).

    ``query`` lets the same free provider investigate competitors or customer
    sentiment without adding a search dependency.
    """
    search = query or f'"{company}"'
    url = f"https://news.google.com/rss/search?q={quote_plus(search)}&hl=en-US&gl=US&ceid=US:en"
    text = fetch(url)
    return _parse_rss(text, provider=provider, query=company, validator=validator, limit=limit)


def _bing_publisher_url(link: str) -> str | None:
    """Bing News links carry the publisher URL as a query parameter."""
    parsed = urlparse(link or "")
    if not parsed.hostname or "bing.com" not in parsed.hostname:
        return link or None
    target = parse_qs(parsed.query).get("url", [None])[0]
    return unquote(target) if target else None


def bing_news_hits(
    company: str,
    *,
    query: str | None = None,
    provider: str = "bing-news",
    fetch=fetch_text,
    validator=is_safe_url,
    limit: int = MAX_RESULTS_PER_PROVIDER,
) -> list[SearchHit]:
    """Independent news coverage via Bing News RSS (free, no key).

    Unlike Google News, Bing's item links expose the publisher URL as a query
    parameter, so no redirect decoding or JavaScript execution is required.
    """
    search = query or f'"{company}"'
    url = f"https://www.bing.com/news/search?q={quote_plus(search)}&format=RSS"
    text = fetch(url)
    upper = text[:200_000].upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    hits: list[SearchHit] = []
    for examined, item in enumerate(root.iter("item")):
        if examined >= MAX_CANDIDATE_URLS or len(hits) >= limit:
            break
        link = (item.findtext("link") or "").strip()
        publisher = _bing_publisher_url(link)
        if not publisher:
            continue
        hit = _validated_hit(
            publisher,
            title=(item.findtext("title") or "").strip(),
            provider=provider,
            query=company,
            published_at=(item.findtext("pubDate") or "").strip() or None,
            source="Bing News",
            validator=validator,
        )
        if hit is not None:
            hits.append(replace(hit, discovery_url=link))
    return hits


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
    resolver=resolve_hit,
    company_context: str = "",
    resolve_retries: int = 1,
    sleep=time.sleep,
) -> DiscoveryResult:
    """Run every provider independently, dedupe URLs and report each outcome.

    One failing or slow provider never discards the others' hits. Redirector
    URLs are resolved to publishers afterwards (SSRF-safe), and the result
    carries a domain/independence summary.
    """
    result = DiscoveryResult()
    seen: set[str] = set()
    providers = (
        ("company-sitemap", "primary", lambda: website_hits(source_url, fetch=fetch, validator=validator, limit=limit)),
        ("google-news", "primary", lambda: news_rss_hits(company_name, fetch=fetch, validator=validator, limit=limit)),
        (
            "google-news-competitors",
            "independent",
            lambda: news_rss_hits(
                company_name,
                query=f'"{company_name}" competitors OR alternatives',
                provider="google-news-competitors",
                fetch=fetch,
                validator=validator,
                limit=limit,
            ),
        ),
        (
            "google-news-reviews",
            "independent",
            lambda: news_rss_hits(
                company_name,
                query=f'"{company_name}" reviews OR complaints',
                provider="google-news-reviews",
                fetch=fetch,
                validator=validator,
                limit=limit,
            ),
        ),
        ("bing-news", "independent", lambda: bing_news_hits(company_name, fetch=fetch, validator=validator, limit=limit)),
        (
            "bing-news-competitors",
            "independent",
            lambda: bing_news_hits(
                company_name,
                query=f'"{company_name}" competitors OR alternatives',
                provider="bing-news-competitors",
                fetch=fetch,
                validator=validator,
                limit=limit,
            ),
        ),
        (
            "bing-news-reviews",
            "independent",
            lambda: bing_news_hits(
                company_name,
                query=f'"{company_name}" reviews OR complaints',
                provider="bing-news-reviews",
                fetch=fetch,
                validator=validator,
                limit=limit,
            ),
        ),
        (
            "google-news-voice",
            "independent",
            lambda: news_rss_hits(
                company_name,
                query=f'"{company_name}" reviews OR complaints OR reddit OR G2 OR Trustpilot OR Capterra',
                provider="google-news-voice",
                fetch=fetch,
                validator=validator,
                limit=limit,
            ),
        ),
        (
            "bing-news-voice",
            "independent",
            lambda: bing_news_hits(
                company_name,
                query=f'"{company_name}" reviews OR complaints OR reddit OR G2 OR Trustpilot OR Capterra',
                provider="bing-news-voice",
                fetch=fetch,
                validator=validator,
                limit=limit,
            ),
        ),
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

    # Redirectors (Google News) must become publisher URLs before robots or
    # content fetching. Re-dedupe afterwards: two redirects can share a target.
    resolved_hits = [
        replace(resolver(hit), relevance=hit_relevance(hit, company_name, company_context))
        for hit in result.hits
    ]
    # A 429/5xx/timeout from the redirector is transient. Retry the failed set
    # once after a single shared pause instead of hammering each URL.
    for attempt in range(max(0, resolve_retries)):
        retryable = [
            index
            for index, hit in enumerate(resolved_hits)
            if not hit.fetchable and is_retryable_resolution(hit.resolution_error)
        ]
        if not retryable:
            break
        sleep(0.5 * (attempt + 1))
        for index in retryable:
            original = result.hits[index]
            resolved_hits[index] = replace(
                resolver(original),
                relevance=hit_relevance(original, company_name, company_context),
            )

    resolved: list[SearchHit] = []
    seen_resolved: set[str] = set()
    seen_titles: set[tuple[str, str]] = set()
    for resolved_hit in resolved_hits:
        key = resolved_hit.url if resolved_hit.fetchable else (resolved_hit.discovery_url or resolved_hit.url)
        if key in seen_resolved:
            continue
        seen_resolved.add(key)
        # The same article can arrive from several providers with different
        # redirector URLs; the title+domain pair collapses those.
        title_key = (
            source_domain(resolved_hit.url),
            re.sub(r"\W+", " ", (resolved_hit.title or "").lower()).strip(),
        )
        if title_key[1] and title_key in seen_titles:
            continue
        seen_titles.add(title_key)
        resolved.append(resolved_hit)
    result.hits = resolved
    result.diversity = source_diversity(result.hits, source_url)

    unresolved = [hit for hit in result.hits if not hit.fetchable]
    if unresolved:
        reason = unresolved[0].resolution_error
        for entry in result.providers:
            if entry["provider"].startswith("google-news"):
                entry["status"] = "partial" if entry["status"] == "completed" else entry["status"]
                entry["detail"] = f"{len(unresolved)} URL(s) could not be resolved to a publisher: {reason}"
    return result
