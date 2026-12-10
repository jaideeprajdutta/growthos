"""Site crawler: BFS over a website's public pages, resilient to failures."""

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse, urlunsplit

from app.research.errors import user_safe_detail
from app.research.extractor import extract_page_content
from app.research.robots import RobotsPolicy, fetch_robots_policy
from app.research.sitemap import parse_sitemap
from app.research.url_safety import fetch_text

DEFAULT_MAX_PAGES = 30
DEFAULT_MAX_DEPTH = 3
MAX_TEXT_CHARS = 20_000

logger = logging.getLogger("growthos.research.crawler")

# Paths that rarely carry useful company evidence (auth walls, carts).
LOW_VALUE_PATHS = (
    "/login",
    "/signin",
    "/sign-in",
    "/signup",
    "/sign-up",
    "/register",
    "/logout",
    "/cart",
    "/checkout",
    "/account",
    "/password",
)
LOW_VALUE_EXTENSIONS = (
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".svg",
    ".webp",
    ".zip",
    ".gz",
    ".mp4",
    ".mp3",
    ".css",
    ".js",
)


@dataclass
class CrawledPage:
    url: str
    status: str
    status_detail: str | None
    title: str | None
    text: str | None
    word_count: int
    duration_ms: int | None
    summary: str | None = None
    # Absolute links found on the page (internal and external), so research
    # agents can discover related sources without re-fetching the page.
    links: list[str] = field(default_factory=list)
    # Provenance when the URL came from external discovery (provider, query...).
    discovery: dict | None = None
    # Attributed, unverified readings of embedded document images (see
    # ``app.ai.vision``). Empty when vision is unavailable or found nothing.
    image_analyses: list[dict] = field(default_factory=list)
    # Why image analysis was skipped or partially failed, for honest reporting.
    vision_detail: str | None = None


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", parsed.query, ""))


def _host_key(url: str) -> str:
    """Treat ``example.com`` and ``www.example.com`` as the same site."""
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _same_host(url_a: str, url_b: str) -> bool:
    return _host_key(url_a) == _host_key(url_b)


def _is_crawlable(url: str) -> bool:
    """Skip auth/cart paths and non-HTML assets discovered in links or sitemaps."""
    path = urlparse(url).path.lower().rstrip("/") or "/"
    if path.endswith(LOW_VALUE_EXTENSIONS):
        return False
    return not any(path == prefix or path.startswith(prefix + "/") for prefix in LOW_VALUE_PATHS)


def crawl_site(
    source_url: str,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_depth: int = DEFAULT_MAX_DEPTH,
    time_budget_seconds: float = 60.0,
) -> list[CrawledPage]:
    """Crawl the site rooted at ``source_url``.

    Fetches robots.txt once, respects it, dedupes URLs, limits depth/pages/time,
    and records per-page outcomes so individual failures don't abort the run.
    """
    pages: list[CrawledPage] = []
    visited: set[str] = set()
    queue: deque[tuple[str, int]] = deque()
    start = normalize_url(source_url)
    queue.append((start, 0))

    base = urlunsplit((urlparse(start).scheme, urlparse(start).netloc, "", "", ""))
    policy: RobotsPolicy = fetch_robots_policy(start)

    for sitemap_path in ("/sitemap.xml", "/sitemap_index.xml"):
        try:
            sitemap_text, _ = fetch_text(base + sitemap_path, timeout=15.0)
            for loc in parse_sitemap(sitemap_text, base):
                normalized_loc = normalize_url(loc)
                # A company sitemap may list third-party URLs; only this site's
                # pages are crawled under this site's robots policy.
                if (
                    _same_host(normalized_loc, start)
                    and normalized_loc not in visited
                    and _is_crawlable(normalized_loc)
                ):
                    queue.append((normalized_loc, 1))
            break
        except Exception:
            continue

    deadline = time.monotonic() + time_budget_seconds
    while queue and len(pages) < max_pages and time.monotonic() < deadline:
        url, depth = queue.popleft()
        normalized = normalize_url(url)
        if normalized in visited:
            continue
        visited.add(normalized)

        status = "failed"
        status_detail: str | None = None
        title: str | None = None
        text: str | None = None
        summary: str | None = None
        word_count = 0
        duration_ms: int | None = None
        internal_links: list[str] = []
        page_links: list[str] = []

        if not policy.allows(normalized):
            status_detail = "Disallowed by robots.txt."
        else:
            started = time.perf_counter()
            try:
                raw_text, final_url = fetch_text(normalized)
                extracted = extract_page_content(raw_text, final_url)
                duration_ms = int((time.perf_counter() - started) * 1000)
                status = "scanned"
                title = extracted.title or None
                text = extracted.text[:MAX_TEXT_CHARS] or None
                summary = extracted.summary or None
                word_count = len(extracted.text.split())
                if depth < max_depth:
                    queued = {item[0] for item in queue}
                    for link in extracted.links:
                        absolute = urljoin(final_url, link)
                        page_links.append(absolute)
                        if not _same_host(normalized, absolute):
                            continue
                        normalized_link = normalize_url(absolute)
                        if not _is_crawlable(normalized_link):
                            continue
                        if normalized_link not in visited and normalized_link not in queued:
                            internal_links.append(normalized_link)
            except Exception as exc:
                duration_ms = int((time.perf_counter() - started) * 1000)
                logger.warning("Crawl failed for %s (%s): %s", normalized, type(exc).__name__, str(exc)[:300])
                status_detail = user_safe_detail(exc, "The page could not be fetched.")

        pages.append(
            CrawledPage(
                url=normalized,
                status=status,
                status_detail=status_detail,
                title=title,
                text=text,
                summary=summary,
                word_count=word_count,
                duration_ms=duration_ms,
                links=page_links,
            )
        )
        for link in internal_links:
            if len(queue) < max_pages * 2:
                queue.append((link, depth + 1))

    return pages
