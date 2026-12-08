"""Agent orchestration: terminal-state consistency, isolation and competitor fallback."""

from types import SimpleNamespace

from app.models import ResearchRun
from app.research import agents
from app.research.agents import run_research
from app.research.crawler import CrawledPage
from app.research.discovery import DiscoveryResult, SearchHit
from app.schemas.research import research_run_out
from tests.helpers import make_company


def page(url: str, links: list[str] | None = None) -> CrawledPage:
    return CrawledPage(
        url=url,
        status="scanned",
        status_detail=None,
        title="Acme",
        text="Acme builds launch software for small teams. " * 10,
        word_count=90,
        duration_ms=3,
        summary="Acme builds launch software for small teams.",
        links=links or [],
    )


def harness(**overrides):
    fetched: list[str] = []

    def fetch(url):
        fetched.append(url)
        return "<html><body>Acme</body></html>", url

    def robots(url):
        return SimpleNamespace(allows=lambda target: True)

    def extractor(raw, url):
        return SimpleNamespace(
            title="Acme",
            text="Acme builds launch software for small teams. " * 10,
            summary="Acme builds launch software.",
            links=[],
        )

    kwargs = dict(
        fetcher=fetch,
        robots=robots,
        extractor=extractor,
        crawler=lambda url, **options: [page("https://acme.test/")],
        discover=lambda name, url: DiscoveryResult(),
    )
    kwargs.update(overrides)
    return fetched, kwargs


def test_terminal_run_never_exposes_a_running_agent(db):
    company = make_company(db)
    run = ResearchRun(
        company_id=company.id,
        source_url="https://acme.test/",
        status="completed",
        config_json={"agents": [{"key": "competitors", "label": "Competitors", "status": "running"}]},
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    out = research_run_out(run)

    competitor = next(agent for agent in out.agents if agent.key == "competitors")
    assert competitor.status == "failed"
    assert "worker ended" in (competitor.detail or "")


def test_competitor_agent_uses_competitor_discovery_sources():
    hit = SearchHit(
        url="https://press.example.com/acme-competitors",
        title="Acme vs rivals",
        provider="google-news-competitors",
        query="Acme",
    )
    fetched, kwargs = harness(discover=lambda name, url: DiscoveryResult(hits=[hit]))

    outcome = run_research("https://acme.test/", **kwargs)

    assert hit.url in fetched
    competitors = next(agent for agent in outcome.agents if agent.key == "competitors")
    assert competitors.pages == 1


def test_one_agent_exception_does_not_abort_the_run(monkeypatch):
    original = agents._run_agent

    def flaky(spec, pool, crawler):
        if spec.key == "competitors":
            raise RuntimeError("competitor boom")
        return original(spec, pool, crawler)

    monkeypatch.setattr(agents, "_run_agent", flaky)
    _fetched, kwargs = harness()

    outcome = run_research("https://acme.test/", **kwargs)

    assert len(outcome.agents) == 5
    competitors = next(agent for agent in outcome.agents if agent.key == "competitors")
    assert competitors.status == "failed"
    assert "competitor boom" in (competitors.detail or "")


def test_competitor_agent_reports_a_structured_limitation():
    _fetched, kwargs = harness()

    outcome = run_research("https://acme.test/", **kwargs)

    competitors = next(agent for agent in outcome.agents if agent.key == "competitors")
    assert competitors.status == "skipped"
    assert "No competitor sources" in (competitors.detail or "")
