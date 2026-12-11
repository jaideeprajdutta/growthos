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

import inspect
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from urllib.parse import urlparse

from app.ai.client import ImageInput
from app.research.crawler import CrawledPage, crawl_site, normalize_url
from app.research.discovery import DiscoveryResult, SearchHit, discover_sources
from app.research.errors import user_safe_detail
from app.research.extractor import extract_page_content
from app.research.extractors import extract_pdf, is_pdf
from app.research.robots import fetch_robots_policy
from app.research.url_safety import fetch_bytes, fetch_text

MAX_EXTERNAL_PER_AGENT = 4
DEFAULT_MAX_PAGES = 40
DEFAULT_TIME_BUDGET = 90.0
# Vision is optional and costly: a handful of images per document is enough
# for evidence, and it is skipped when the run is nearly out of time.
MAX_VISION_IMAGES_PER_DOCUMENT = 3
MIN_VISION_SECONDS = 5.0

logger = logging.getLogger("growthos.research.agents")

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
    last_url: str | None = None
    #: Embedded images read by vision for this agent's sources.
    images: int = 0
    #: Honest vision note (partial reads, failures, time-budget skips).
    vision_detail: str | None = None

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "pages": self.pages,
            "external": self.external,
            "detail": self.detail,
            "durationMs": self.duration_ms,
            "cursor": {"pageCount": self.pages, "lastUrl": self.last_url},
            "images": self.images,
            "visionDetail": self.vision_detail,
        }


@dataclass
class ResearchOutcome:
    pages: list[tuple[CrawledPage, str]] = field(default_factory=list)  # page + discovering agent
    agents: list[AgentOutcome] = field(default_factory=list)
    discovery: DiscoveryResult | None = None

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
        discover=discover_sources,
        company_name: str | None = None,
        clock=time.monotonic,
        known_urls: set[str] | None = None,
        vision_analyzer=None,
        max_vision_images: int = MAX_VISION_IMAGES_PER_DOCUMENT,
        should_stop=None,
        prior_pages: list[tuple[CrawledPage, str]] | None = None,
    ) -> None:
        self.source_url = normalize_url(source_url)
        self.host = _host(self.source_url)
        self.company_name = company_name or self.host
        self._discover = discover
        self._discovery: DiscoveryResult | None = None
        self._discovery_meta: dict[str, dict] = {}
        self.max_pages = max_pages
        self._clock = clock
        self._deadline = clock() + time_budget_seconds
        self._should_stop = should_stop or (lambda: False)
        self._fetcher = fetcher
        self._robots = robots
        self._extractor = extractor
        self._pdf_fetcher = pdf_fetcher
        self._pdf_extractor = pdf_extractor
        self._vision_analyzer = vision_analyzer
        self._max_vision_images = max(0, max_vision_images)
        self._lock = threading.Lock()
        # URLs already collected by a previous execution of this run are
        # treated as seen, so a resume never re-fetches or re-records them.
        self._seen: set[str] = {normalize_url(url) for url in (known_urls or set())}
        self._policies: dict[str, object] = {}
        self.pages: list[tuple[CrawledPage, str]] = []
        # Pages another agent already fetched, attributed to this agent without
        # a second fetch. Kept apart from ``pages`` so reuse never consumes the
        # shared page budget.
        self.reused: list[tuple[CrawledPage, str]] = []
        # Rehydrated pages carry their persisted text and links, so downstream
        # agents keep the dependency graph after a process restart.
        for page, agent in prior_pages or []:
            key = normalize_url(page.url)
            self._seen.add(key)
            if len(self.pages) < self.max_pages:
                self.pages.append((page, agent))

    def is_company_host(self, url: str) -> bool:
        return _host(url) == self.host

    def remaining_seconds(self) -> float:
        return max(0.0, self._deadline - self._clock())

    def has_budget(self) -> bool:
        return (
            not self._should_stop()
            and len(self.pages) < self.max_pages
            and self.remaining_seconds() > 0
        )

    def stopped(self) -> bool:
        return self._should_stop()

    def register(self, page: CrawledPage, agent: str) -> None:
        with self._lock:
            key = normalize_url(page.url)
            if key in self._seen:
                return
            self._seen.add(key)
            # A resumed crawl may revisit known pages; never grow past the cap.
            if len(self.pages) < self.max_pages:
                self.pages.append((page, agent))

    def claim(self, url: str) -> bool:
        if self._should_stop():
            return False
        with self._lock:
            key = normalize_url(url)
            if key in self._seen or len(self._seen) >= self.max_pages:
                return False
            self._seen.add(key)
            return True

    def snapshot(self) -> list[CrawledPage]:
        with self._lock:
            return [page for page, _agent in self.pages]

    def adopt(self, url: str, agent: str) -> CrawledPage | None:
        """Attribute an already-fetched page to another agent, without fetching.

        Cross-agent dedupe must never starve an agent of evidence another agent
        already collected: the page was fetched once under the same robots and
        budget rules, so reusing its text costs nothing and preserves the URL
        provenance. Returns ``None`` when the URL was not fetched yet.
        """
        key = normalize_url(url)
        with self._lock:
            found = next(
                ((page, owner) for page, owner in self.pages if normalize_url(page.url) == key),
                None,
            )
            if found is None:
                return None
            page, owner = found
            if owner == agent or any(
                reuse.url == page.url and reuse_agent == agent for reuse, reuse_agent in self.reused
            ):
                return None
            self.reused.append((page, agent))
            return page

    def pages_for(self, agent: str) -> list[CrawledPage]:
        with self._lock:
            owned = [page for page, owner in self.pages if owner == agent]
            reused = [page for page, owner in self.reused if owner == agent]
            return owned + reused

    def run_discovery(self) -> list[str]:
        """Discover external sources once; every agent shares the outcome."""
        if self._should_stop():
            return []
        kwargs = {}
        try:
            if "company_context" in inspect.signature(self._discover).parameters:
                kwargs["company_context"] = self.company_context()
        except (TypeError, ValueError):
            pass
        try:
            result = self._discover(self.company_name, self.source_url, **kwargs)
        except Exception:  # discovery is best effort, never fatal
            result = DiscoveryResult()
        self._discovery = result
        self._discovery_meta = {hit.url: hit.as_metadata() for hit in result.hits}
        return result.urls

    def company_context(self) -> str:
        """Text from the scanned site used for company-identity filtering."""
        with self._lock:
            pages = [page for page, _agent in self.pages if page.status == "scanned"]
        parts = []
        for page in pages[:8]:
            parts.append(
                " ".join(
                    part
                    for part in ((page.title or ""), (page.summary or ""), (page.text or "")[:400])
                    if part
                )
            )
        return " ".join(parts)[:4000]

    def relevance(self, url: str) -> str:
        meta = self._discovery_meta.get(normalize_url(url), {})
        return str(meta.get("relevance") or "unknown")

    @property
    def discovery(self) -> DiscoveryResult | None:
        return self._discovery

    def _analyze_images(self, document) -> tuple[list[dict], str | None]:
        """Read embedded images through the optional vision analyzer.

        Never raises: when vision is unavailable, times out or returns an
        invalid reading, the text research result continues unchanged. The
        returned records are attributed interpretations, not textual facts.
        """
        images = list(getattr(document, "images", []) or [])
        if not images or self._vision_analyzer is None:
            return [], None
        if self.remaining_seconds() < MIN_VISION_SECONDS:
            return [], "Vision skipped: the research time budget was exhausted."

        page_text = {page.number: page.text for page in getattr(document, "pages", []) or []}
        analyses: list[dict] = []
        failures: list[str] = []
        attempted = images[: self._max_vision_images]
        time_skipped = 0
        for position, image in enumerate(attempted):
            if self.remaining_seconds() < MIN_VISION_SECONDS:
                time_skipped = len(attempted) - position
                break
            context = "\n".join(
                part
                for part in ((document.title or ""), page_text.get(image.page, "")[:800])
                if part
            ).strip()
            try:
                analysis = self._vision_analyzer(
                    ImageInput(
                        data=image.data,
                        mime_type=image.mime_type,
                        page=image.page,
                        index=image.index,
                        label=image.name,
                    ),
                    context or None,
                )
            except Exception as exc:  # one unreadable image never aborts the page
                failures.append(str(exc)[:200])
                continue
            if analysis is None:
                continue
            if hasattr(analysis, "as_dict"):
                analyses.append(analysis.as_dict())
            elif isinstance(analysis, dict):
                analyses.append(dict(analysis))

        detail: str | None = None
        if failures:
            detail = f"Vision failed for {len(failures)} of {len(attempted)} images: {failures[0]}"
        elif time_skipped:
            detail = f"Vision stopped early: the time budget ran out ({time_skipped} images skipped)."
        elif analyses:
            detail = (
                f"Vision analysed {len(analyses)} of {len(images)} embedded images; "
                "interpretations are unverified."
            )
        return analyses, detail

    def fetch(self, url: str, agent: str) -> CrawledPage | None:
        """Fetch one URL unless another agent already claimed it."""
        if self._should_stop():
            return None
        normalized = normalize_url(url)
        if not self.claim(normalized):
            return None
        path = (urlparse(normalized).path or "/").lower().rstrip("/")
        started = time.perf_counter()
        status = "failed"
        detail: str | None = None
        vision_detail: str | None = None
        image_analyses: list[dict] = []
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
                image_analyses, vision_detail = self._analyze_images(document)
                if document.status != "extracted" and not image_analyses:
                    raise ValueError(document.detail or "PDF could not be extracted.")
                status = "scanned"
                title = document.title or None
                text = document.text[:20_000] or None
                summary = next((line.strip() for line in document.text.splitlines() if len(line.strip()) > 40), None)
                words = len(document.text.split())
                if document.status != "extracted":
                    # No embedded text, but vision read the images: keep the
                    # honest reason visible instead of pretending OCR ran.
                    detail = document.detail
            else:
                raw, final_url = self._fetcher(normalized)
                extracted = self._extractor(raw, final_url)
                status = "scanned"
                title = extracted.title or None
                text = extracted.text[:20_000] or None
                summary = extracted.summary or None
                words = len(extracted.text.split())
        except Exception as exc:  # one bad source never aborts an agent
            logger.warning("Fetch failed for %s (%s): %s", normalized, type(exc).__name__, str(exc)[:300])
            detail = user_safe_detail(exc, "The source could not be fetched.")
        page = CrawledPage(
            url=normalized,
            status=status,
            status_detail=detail,
            title=title,
            text=text,
            summary=summary,
            word_count=words,
            duration_ms=int((time.perf_counter() - started) * 1000),
            discovery=self._discovery_meta.get(normalized),
            image_analyses=image_analyses,
            vision_detail=vision_detail,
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
        if not link.lower().startswith(("http://", "https://")):
            # mailto:, javascript:, tel: and fragment links are not sources.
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


def _vision_summary(pool: _Pool, agent: str) -> tuple[int, str | None]:
    """Images actually analysed for one agent and an honest note about them."""
    pages = pool.pages_for(agent)
    images = sum(len(page.image_analyses) for page in pages)
    notes = [page.vision_detail for page in pages if page.vision_detail]
    return images, ("; ".join(notes)[:500] or None)


def _run_agent(spec: AgentSpec, pool: _Pool, crawler) -> AgentOutcome:
    started = time.perf_counter()
    fetched = 0
    fresh = 0
    reused = 0
    external = 0
    detail: str | None = None
    last_url: str | None = None
    targets: list[str] = []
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
                fresh += 1
        else:
            hints = _HINTS[spec.key] + (REVIEW_DOMAINS if spec.key == "customer_voice" else ())
            if spec.key == "competitors":
                accept = lambda link: not pool.is_company_host(link)
            elif spec.key == "customer_voice":
                accept = lambda link: pool.is_company_host(link) or any(domain in link for domain in REVIEW_DOMAINS)
            else:
                accept = lambda link: True
            targets = _links_from(pool.snapshot(), hints, accept, MAX_EXTERNAL_PER_AGENT)
            # Seed each agent from the discovery providers that answer its
            # question; the pool dedupes so each URL is fetched once.
            provider_sources = {
                "news": ("company-sitemap", "google-news", "bing-news"),
                "market": ("company-sitemap", "google-news", "bing-news", "wikipedia"),
                "competitors": ("google-news-competitors", "bing-news-competitors"),
                "customer_voice": (
                    "google-news-reviews",
                    "bing-news-reviews",
                    "google-news-voice",
                    "bing-news-voice",
                ),
            }.get(spec.key, ())
            if pool.discovery is not None and provider_sources:
                targets = pool.discovery.urls_for(*provider_sources) + targets
            if spec.key == "competitors" and not targets and pool.discovery is not None:
                # Last resort: any external discovery source beats no research,
                # but never steal review/community sources from Customer Voice.
                targets = [
                    url
                    for url in pool.discovery.urls
                    if not any(domain in url for domain in REVIEW_DOMAINS)
                ][:MAX_EXTERNAL_PER_AGENT]
                if not targets:
                    detail = "No competitor sources were discoverable from the site or external discovery."
            # Deduplicate and apply company-identity relevance before fetching.
            targets = list(dict.fromkeys(targets))
            targets = [
                target
                for target in targets
                if pool.is_company_host(target) or pool.relevance(target) != "low"
            ]
            for target in targets:
                # Reuse is free: attribute an already-fetched page before the
                # budget check so a full pool cannot starve this agent.
                page = pool.adopt(target, spec.key)
                if page is not None:
                    reused += 1
                    last_url = target
                    if page.status == "scanned":
                        fetched += 1
                    if not pool.is_company_host(target):
                        external += 1
                    continue
                if not pool.has_budget():
                    detail = "Time or page budget exhausted."
                    break
                page = pool.fetch(target, spec.key)
                if page is None:
                    continue
                last_url = target
                if page.status == "scanned":
                    fetched += 1
                    fresh += 1
                if not pool.is_company_host(target):
                    external += 1
    except Exception as exc:  # isolated: other agents keep their results
        images, vision_detail = _vision_summary(pool, spec.key)
        return AgentOutcome(
            spec.key,
            spec.label,
            "failed",
            fetched,
            external,
            str(exc)[:300],
            int((time.perf_counter() - started) * 1000),
            last_url=last_url,
            images=images,
            vision_detail=vision_detail,
        )

    agent_pages = pool.pages_for(spec.key)
    attempted = len(agent_pages)
    scanned_pages = [page for page in agent_pages if page.status == "scanned"]
    failed_pages = [page for page in agent_pages if page.status == "failed"]
    first_failure = (failed_pages[0].status_detail if failed_pages else None) or "unknown failure"

    if fresh == 0:
        if attempted == 0:
            status = "skipped"
            if detail is None:
                if targets:
                    detail = "All candidate sources were already collected by other agents."
                elif spec.key == "customer_voice":
                    detail = (
                        "No credible customer-voice sources (reviews, testimonials or community "
                        "discussions) were discovered."
                    )
                else:
                    detail = "No credible sources were discovered for this agent."
        elif scanned_pages:
            status = "partial"
            detail = (
                f"No new source was scanned; {reused} already-collected page(s) were reused "
                "without a second fetch."
            )
            if spec.key == "customer_voice":
                detail += " Company-published customer stories are not independent reviews."
        else:
            status = "partial"
            detail = f"{attempted} source(s) attempted, none could be scanned. First failure: {first_failure}"
    elif failed_pages:
        status = "partial"
        detail = detail or f"{len(failed_pages)} of {attempted} source(s) could not be scanned: {first_failure}"
    elif detail is not None:
        status = "partial"
    else:
        status = "completed"

    images, vision_detail = _vision_summary(pool, spec.key)
    return AgentOutcome(
        spec.key,
        spec.label,
        status,
        fetched,
        external,
        detail,
        int((time.perf_counter() - started) * 1000),
        last_url=last_url,
        images=images,
        vision_detail=vision_detail,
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
    discover=discover_sources,
    company_name: str | None = None,
    completed_agents: set[str] | frozenset[str] = frozenset(),
    known_urls: set[str] | None = None,
    on_agent_done=None,
    on_agent_started=None,
    vision_analyzer=None,
    max_vision_images: int = MAX_VISION_IMAGES_PER_DOCUMENT,
    should_stop=None,
    prior_pages: list[tuple[CrawledPage, str]] | None = None,
) -> ResearchOutcome:
    """Run the five agents: crawl the site first, then discover in parallel.

    ``completed_agents`` and ``known_urls`` make the call resumable: finished
    agents are skipped and already-collected URLs are never fetched again.
    ``on_agent_done`` receives ``(outcome, pages_for_that_agent)`` as each agent
    finishes so callers can persist durable output before recording completion.
    ``vision_analyzer`` is optional: when omitted (or when it fails) embedded
    images are simply not interpreted and text research continues.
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
        discover=discover,
        company_name=company_name,
        known_urls=known_urls,
        vision_analyzer=vision_analyzer,
        max_vision_images=max_vision_images,
        should_stop=should_stop,
        prior_pages=prior_pages,
    )
    outcomes: list[AgentOutcome] = []

    def record(outcome: AgentOutcome) -> None:
        outcomes.append(outcome)
        if on_agent_done is not None:
            # The agent's own pages are handed over so the caller can persist
            # them durably before marking the agent completed.
            on_agent_done(outcome, pool.pages_for(outcome.key))

    def start(spec: AgentSpec) -> None:
        if on_agent_started is not None:
            on_agent_started(spec)

    def run_pending(spec: AgentSpec) -> AgentOutcome:
        start(spec)
        try:
            return _run_agent(spec, pool, crawler)
        except Exception as exc:  # one agent bug must not abort the whole run
            return AgentOutcome(
                key=spec.key,
                label=spec.label,
                status="failed",
                detail=str(exc)[:300] or "Agent failed unexpectedly.",
            )

    if "website" not in completed_agents:
        start(AGENTS[0])
        record(_run_agent(AGENTS[0], pool, crawler))
    # Discover external sources once, before the parallel discovery agents.
    if not pool.stopped():
        pool.run_discovery()
    pending = [spec for spec in AGENTS[1:] if spec.key not in completed_agents and not pool.stopped()]
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="research-agent") as executor:
        futures = [executor.submit(run_pending, spec) for spec in pending]
        for future in as_completed(futures):
            try:
                record(future.result())
            except Exception as exc:  # defensive: never leave a run without an outcome
                record(
                    AgentOutcome(
                        key="unknown",
                        label="Research agent",
                        status="failed",
                        detail=str(exc)[:300] or "Agent failed unexpectedly.",
                    )
                )
    order = {agent.key: index for index, agent in enumerate(AGENTS)}
    outcomes.sort(key=lambda outcome: order[outcome.key])
    return ResearchOutcome(
        pages=list(pool.pages) + list(pool.reused), agents=outcomes, discovery=pool.discovery
    )
