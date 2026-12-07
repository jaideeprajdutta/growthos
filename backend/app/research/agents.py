"""Specialised research agents behind one bounded orchestrator.

Five agents share a single discovery/extraction pool:

- ``website``: the company's own pages.
- ``news``: press, blog and announcement pages (on the site or linked from it).
- ``market``: industry, customer and solution context the company publishes or links to.
- ``competitors``: comparison/alternatives pages and the companies they name.
- ``customer_voice``: testimonials plus public review/discussion sites the company links to.

Agents are deterministic collectors: they only record sources that were
actually fetched. All URLs pass the same robots.txt and SSRF checks as the
crawler, and the pool fetches each URL once no matter how many agents find it.
The AI layer can summarise this evidence later; it never invents findings.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from urllib.parse import urlparse

from app.research.crawler import CrawledPage, crawl_site, normalize_url
from app.research.extractor import extract_page_content
from app.research.extractors import extract_pdf, is_pdf
from app.research.robots import fetch_robots_policy
from app.research.url_safety import fetch_bytes, fetch_text

MAX_EXTERNAL_PER_AGENT = 4
DEFAULT_MAX_PAGES = 40
DEFAULT_TIME_BUDGET = 90.0

NEWS_HINTS = ("news", "press", "blog", "update", "announcement", "media", "release")
MARKET_HINTS = ("about", "customer", "industry", "solution", "use-case", "case-stud", "sector")
COMPETITOR_HINTS = ("alternative", "compare", "competitor", "/vs", "migrate")
VOICE_HINTS = ("review", "testimonial", "customer", "success", "community", "wall-of-love")
REVIEW_DOMAINS = (
    "g2.com",
    "capterra",
    "trustpilot",
    "reddit.com",
    "producthunt.com",
    "getapp.com",
    "softwareadvice",
    "quora.com",
    "gartner.com",
)
UNSUPPORTED_EXTENSIONS = (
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


@dataclass(frozen=True)
class AgentSpec:
    key: str
    label: str
    source_type: str
    goal: str


AGENTS: tuple[AgentSpec, ...] = (
    AgentSpec(
        "website",
        "Company website",
        "website",
        "Overview, products, pricing, positioning and segments from the company's own pages.",
    ),
    AgentSpec(
        "news",
        "News & developments",
        "news",
        "Funding, launches, partnerships, leadership and expansion announcements.",
    ),
    AgentSpec(
        "market",
        "Market & industry",
        "market",
        "Industry context, target segments and market developments.",
    ),
    AgentSpec(
        "competitors",
        "Competitors",
        "competitor",
        "Alternatives the company compares itself with, and why.",
    ),
    AgentSpec(
        "customer_voice",
        "Customer voice",
        "customer_voice",
        "Public reviews, complaints and unmet customer needs.",
    ),
)

AGENT_BY_KEY = {agent.key: agent for agent in AGENTS}

_HINTS = {
    "news": NEWS_HINTS,
    "market": MARKET_HINTS,
    "competitors": COMPETITOR_HINTS,
    "customer_voice": VOICE_HINTS,
}


@dataclass
class AgentOutcome:
    key: str
    label: str
    status: str  # completed | partial | failed | skipped
    pages: int = 0
    external: int = 0
    detail: str | None = None
    duration_ms: int = 0

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "pages": self.pages,
            "external": self.external,
            "detail": self.detail,
            "durationMs": self.duration_ms,
        }


@dataclass
class ResearchOutcome:
    pages: list[tuple[CrawledPage, str]] = field(default_factory=list)  # page + discovering agent
    agents: list[AgentOutcome] = field(default_factory=list)

    @property
    def scanned(self) -> int:
        return sum(1 for page, _agent in self.pages if page.status == "scanned")


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


class _Pool:
    """Shared, deduplicated fetch pool with a per-run page and time budget."""

    def __init__(
        self,
        source_url: str,
        *,
        max_pages: int,
        time_budget_seconds: float,
        fetcher,
        robots,
        extractor,
        pdf_fetcher=fetch_bytes,
        pdf_extractor=extract_pdf,
        clock=time.monotonic,
    ) -> None:
        self.source_url = normalize_url(source_url)
        self.host = _host(self.source_url)
        self.max_pages = max_pages
        self._clock = clock
        self._deadline = clock() + time_budget_seconds
        self._fetcher = fetcher
        self._robots = robots
        self._extractor = extractor
        self._pdf_fetcher = pdf_fetcher
        self._pdf_extractor = pdf_extractor
        self._lock = threading.Lock()
        self._seen: set[str] = set()
        self._policies: dict[str, object] = {}
        self.pages: list[tuple[CrawledPage, str]] = []

    def is_company_host(self, url: str) -> bool:
        return _host(url) == self.host

    def remaining_seconds(self) -> float:
        return max(0.0, self._deadline - self._clock())

    def has_budget(self) -> bool:
        return len(self.pages) < self.max_pages and self.remaining_seconds() > 0

    def register(self, page: CrawledPage, agent: str) -> None:
        with self._lock:
            self._seen.add(normalize_url(page.url))
            self.pages.append((page, agent))

    def claim(self, url: str) -> bool:
        with self._lock:
            key = normalize_url(url)
            if key in self._seen or len(self._seen) >= self.max_pages:
                return False
            self._seen.add(key)
            return True

    def snapshot(self) -> list[CrawledPage]:
        with self._lock:
            return [page for page, _agent in self.pages]

    def fetch(self, url: str, agent: str) -> CrawledPage | None:
        """Fetch one URL unless another agent already claimed it."""
        normalized = normalize_url(url)
        if not self.claim(normalized):
            return None
        path = (urlparse(normalized).path or "/").lower().rstrip("/")
        started = time.perf_counter()
        status = "failed"
        detail: str | None = None
        title = text = summary = None
        words = 0
        try:
            if path.endswith(UNSUPPORTED_EXTENSIONS):
                raise ValueError("Unsupported content type.")
            policy = self._policy(normalized)
            if not policy.allows(normalized):
                raise ValueError("Disallowed by robots.txt.")
            if is_pdf(normalized):
                # PDFs are binary: fetch bytes and extract text, metadata and
                # page references instead of decoding them as UTF-8.
                raw, final_url, _content_type = self._pdf_fetcher(normalized)
                document = self._pdf_extractor(raw, final_url)
                if document.status != "extracted":
                    raise ValueError(document.detail or "PDF could not be extracted.")
                status = "scanned"
                title = document.title or None
                text = document.text[:20_000] or None
                summary = next((line.strip() for line in document.text.splitlines() if len(line.strip()) > 40), None)
                words = len(document.text.split())
            else:
                raw, final_url = self._fetcher(normalized)
                extracted = self._extractor(raw, final_url)
                status = "scanned"
                title = extracted.title or None
                text = extracted.text[:20_000] or None
                summary = extracted.summary or None
                words = len(extracted.text.split())
        except Exception as exc:  # one bad source never aborts an agent
            detail = str(exc)[:300] or "Fetch failed."
        page = CrawledPage(
            url=normalized,
            status=status,
            status_detail=detail,
            title=title,
            text=text,
            summary=summary,
            word_count=words,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        with self._lock:
            self.pages.append((page, agent))
        return page

    def _policy(self, url: str):
        key = urlparse(url).netloc.lower()
        with self._lock:
            cached = self._policies.get(key)
        if cached is None:
            cached = self._robots(url)
            with self._lock:
                self._policies[key] = cached
        return cached


def _links_from(pages: list[CrawledPage], hints: tuple[str, ...], accept, limit: int) -> list[str]:
    """Collect candidate links for one agent, deduplicated and bounded.

    Two passes: links whose own path names the concern (``/news/…``,
    ``/compare/…``, ``/reviews/…``), then everything linked from a page about
    the concern (a comparison page links out to the companies it compares).
    """
    found: list[str] = []

    def add(link: str) -> None:
        if len(found) >= limit or link in found or not accept(link):
            return
        if any(link.lower().split("?")[0].endswith(ext) for ext in UNSUPPORTED_EXTENSIONS):
            return
        found.append(link)

    scanned = [page for page in pages if page.status == "scanned"]
    for page in scanned:
        for link in page.links:
            if any(hint in link.lower() for hint in hints):
                add(link)
    for page in scanned:
        if not any(hint in page.url.lower() for hint in hints):
            continue
        for link in page.links:
            add(link)
    return found


def _run_agent(spec: AgentSpec, pool: _Pool, crawler) -> AgentOutcome:
    started = time.perf_counter()
    fetched = 0
    external = 0
    detail: str | None = None
    try:
        if spec.key == "website":
            site_pages = crawler(
                pool.source_url,
                max_pages=min(25, pool.max_pages),
                time_budget_seconds=max(5.0, pool.remaining_seconds()),
            )
            for page in site_pages:
                pool.register(page, spec.key)
                fetched += 1
        else:
            hints = _HINTS[spec.key] + (REVIEW_DOMAINS if spec.key == "customer_voice" else ())
            if spec.key == "competitors":
                accept = lambda link: not pool.is_company_host(link)
            elif spec.key == "customer_voice":
                accept = lambda link: pool.is_company_host(link) or any(domain in link for domain in REVIEW_DOMAINS)
            else:
                accept = lambda link: True
            targets = _links_from(pool.snapshot(), hints, accept, MAX_EXTERNAL_PER_AGENT)
            for target in targets:
                if not pool.has_budget():
                    detail = "Time or page budget exhausted."
                    break
                page = pool.fetch(target, spec.key)
                if page is None:
                    continue
                if page.status == "scanned":
                    fetched += 1
                if not pool.is_company_host(target):
                    external += 1
    except Exception as exc:  # isolated: other agents keep their results
        return AgentOutcome(
            spec.key,
            spec.label,
            "failed",
            fetched,
            external,
            str(exc)[:300],
            int((time.perf_counter() - started) * 1000),
        )

    if fetched == 0:
        status = "skipped"
    elif detail is not None:
        status = "partial"
    else:
        status = "completed"
    return AgentOutcome(
        spec.key,
        spec.label,
        status,
        fetched,
        external,
        detail,
        int((time.perf_counter() - started) * 1000),
    )


def run_research(
    source_url: str,
    *,
    max_pages: int = DEFAULT_MAX_PAGES,
    time_budget_seconds: float = DEFAULT_TIME_BUDGET,
    max_workers: int = 3,
    fetcher=fetch_text,
    robots=fetch_robots_policy,
    extractor=extract_page_content,
    crawler=crawl_site,
    pdf_fetcher=fetch_bytes,
    pdf_extractor=extract_pdf,
) -> ResearchOutcome:
    """Run the five agents: crawl the site first, then discover in parallel.

    The website crawl seeds the discovery agents, so it runs before them; the
    four discovery agents are independent and share bounded worker threads.
    """
    pool = _Pool(
        source_url,
        max_pages=max_pages,
        time_budget_seconds=time_budget_seconds,
        fetcher=fetcher,
        robots=robots,
        extractor=extractor,
        pdf_fetcher=pdf_fetcher,
        pdf_extractor=pdf_extractor,
    )
    outcomes = [_run_agent(AGENTS[0], pool, crawler)]
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="research-agent") as executor:
        futures = [executor.submit(_run_agent, spec, pool, crawler) for spec in AGENTS[1:]]
        for future in as_completed(futures):
            outcomes.append(future.result())
    order = {agent.key: index for index, agent in enumerate(AGENTS)}
    outcomes.sort(key=lambda outcome: order[outcome.key])
    return ResearchOutcome(pages=list(pool.pages), agents=outcomes)
