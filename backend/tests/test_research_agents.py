"""Multi-agent research orchestration: discovery, dedupe, isolation, limits."""

from types import SimpleNamespace

from app.research.agents import AGENTS, run_research
from app.research.discovery import DiscoveryResult, SearchHit
from app.research.crawler import CrawledPage


def make_page(url: str, links: list[str] | None = None, status: str = "scanned") -> CrawledPage:
    return CrawledPage(
        url=url,
        status=status,
        status_detail=None if status == "scanned" else "Fetch failed.",
        title="Acme",
        text="Acme builds launch software for small teams. " * 10,
        word_count=90,
        duration_ms=3,
        summary="Acme builds launch software for small teams.",
        links=links or [],
    )


SITE = [
    make_page(
        "https://acme.test/",
        [
            "https://acme.test/pricing",
            "https://acme.test/news/series-a",
            "https://acme.test/industries/saas",
            "https://acme.test/reviews",
            "https://g2.com/products/acme",
        ],
    ),
    make_page(
        "https://acme.test/alternatives",
        ["https://rival.test/", "https://acme.test/pricing"],
    ),
]


class Harness:
    def __init__(self, *, robots_deny: tuple[str, ...] = (), crawler=None):
        self.fetched: list[str] = []
        self.robots_deny = robots_deny
        self.crawler = crawler or (lambda url, **kwargs: SITE)

    def fetch(self, url: str):
        self.fetched.append(url)
        return "<html><body>Acme</body></html>", url

    def robots(self, url: str):
        harness = self
        return SimpleNamespace(allows=lambda target: not any(deny in target for deny in harness.robots_deny))

    def extract(self, raw: str, url: str):
        return SimpleNamespace(
            title="Acme",
            text="Acme builds launch software for small teams. " * 10,
            summary="Acme builds launch software for small teams.",
            links=[],
        )

    def run(self, **kwargs):
        kwargs.setdefault("discover", lambda name, url: DiscoveryResult())
        return run_research(
            "https://acme.test/",
            fetcher=self.fetch,
            robots=self.robots,
            extractor=self.extract,
            crawler=self.crawler,
            **kwargs,
        )


def test_all_five_agents_run_and_share_one_pool():
    harness = Harness()
    outcome = harness.run()

    assert [agent.key for agent in outcome.agents] == [spec.key for spec in AGENTS]
    assert outcome.agents[0].status == "completed"
    website = outcome.agents[0]
    assert website.pages == len(SITE)

    # Every URL is fetched at most once even though several agents see it.
    assert len(harness.fetched) == len(set(harness.fetched))
    # The competitor agent followed the external company named on /alternatives.
    competitors = next(agent for agent in outcome.agents if agent.key == "competitors")
    assert competitors.external >= 1
    assert "https://rival.test/" in harness.fetched
    # Customer voice followed the public review site linked by the company.
    assert "https://g2.com/products/acme" in harness.fetched
    # Pages are attributed to the agent that discovered them.
    attributed = {agent for _page, agent in outcome.pages}
    assert {"website", "competitors", "customer_voice"} <= attributed


def test_failing_website_agent_does_not_abort_the_run():
    def broken_crawler(url, **kwargs):
        raise RuntimeError("crawl exploded")

    outcome = Harness(crawler=broken_crawler).run()

    website = outcome.agents[0]
    assert website.status == "failed"
    assert "crawl exploded" in (website.detail or "")
    # The other agents still report (skipped: they had no seeds to follow).
    assert len(outcome.agents) == 5
    assert all(agent.key != "website" for agent in outcome.agents[1:])


def test_robots_and_unsupported_types_are_recorded_not_fetched():
    harness = Harness(robots_deny=("g2.com",))
    outcome = harness.run()

    assert "https://g2.com/products/acme" not in harness.fetched
    blocked = [page for page, _agent in outcome.pages if page.url == "https://g2.com/products/acme"]
    # The URL was claimed but refused, so it is recorded as failed with a reason.
    assert blocked and blocked[0].status == "failed"
    assert "robots.txt" in (blocked[0].status_detail or "")


def test_page_budget_is_enforced_across_agents():
    harness = Harness()
    outcome = harness.run(max_pages=3)

    assert len(outcome.pages) <= 3
    assert len(harness.fetched) <= 2  # the crawl registers the rest


def test_pdf_sources_are_extracted_with_page_references():
    site = [make_page("https://acme.test/about", ["https://acme.test/deck.pdf"])]
    harness = Harness(crawler=lambda url, **kwargs: site)
    outcome = harness.run(
        pdf_fetcher=lambda url: (b"%PDF-1.4", url, "application/pdf"),
        pdf_extractor=lambda raw, url: SimpleNamespace(
            status="extracted", title="Deck", text="[page 1]\nAcme revenue grew 40 percent.", detail=None
        ),
    )
    pdf = [page for page, _agent in outcome.pages if page.url.endswith("deck.pdf")]
    assert pdf and pdf[0].status == "scanned"
    assert "[page 1]" in (pdf[0].text or "")


def test_scanned_pdf_is_recorded_as_failed_with_reason():
    site = [make_page("https://acme.test/about", ["https://acme.test/scan.pdf"])]
    harness = Harness(crawler=lambda url, **kwargs: site)
    outcome = harness.run(
        pdf_fetcher=lambda url: (b"%PDF-1.4", url, "application/pdf"),
        pdf_extractor=lambda raw, url: SimpleNamespace(
            status="scanned", title=None, text="", detail="No embedded text (scanned document); OCR is not available."
        ),
    )
    pdf = [page for page, _agent in outcome.pages if page.url.endswith("scan.pdf")]
    assert pdf and pdf[0].status == "failed"
    assert "OCR" in (pdf[0].status_detail or "")



def test_discovered_urls_are_followed_and_keep_provenance():
    site = [make_page("https://acme.test/")]
    hit = SearchHit(
        url="https://news.example.com/acme-series-a",
        title="Acme raises",
        provider="google-news",
        query="Acme",
        published_at="Tue, 01 Dec 2026 10:00:00 GMT",
        source="Tech News",
    )
    harness = Harness(crawler=lambda url, **kwargs: site)
    outcome = harness.run(
        company_name="Acme",
        discover=lambda name, url: DiscoveryResult(hits=[hit], providers=[]),
    )
    fetched = [page for page, _agent in outcome.pages if page.url == hit.url]
    assert fetched and fetched[0].status == "scanned"
    assert fetched[0].discovery is not None
    assert fetched[0].discovery["provider"] == "google-news"
    assert fetched[0].discovery["publishedAt"] == "Tue, 01 Dec 2026 10:00:00 GMT"
