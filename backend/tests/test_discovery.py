"""External discovery: providers, dedupe, failures, SSRF, caps and provenance."""

from dataclasses import replace
from urllib.parse import quote

from app.research.discovery import (
    DiscoveryResult,
    SearchHit,
    bing_news_hits,
    discover_sources,
    hit_relevance,
    news_rss_hits,
    resolve_hit,
    source_diversity,
)
from app.research.url_safety import UnsafeUrlError, is_safe_url

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://acme.test/pricing</loc></url>
  <url><loc>https://acme.test/about</loc></url>
</urlset>"""


def rss(items: list[tuple[str, str, str]]) -> str:
    entries = "".join(
        f"<item><title>{title}</title><link>{link}</link>"
        f"<pubDate>{published}</pubDate><source>Tech News</source></item>"
        for title, link, published in items
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{entries}</channel></rss>'


WIKI = '["Acme", ["Acme Corporation"], [""], ["https://en.wikipedia.org/wiki/Acme_Corporation"]]'


def make_fetch(routes: dict[str, object]):
    def fetch(url: str) -> str:
        for fragment, value in routes.items():
            if fragment in url:
                if isinstance(value, Exception):
                    raise value
                return str(value)
        raise TimeoutError("timed out")

    return fetch


def allow(_url: str) -> None:
    return None


def test_successful_discovery_with_provenance():
    fetch = make_fetch(
        {
            "acme.test/sitemap.xml": SITEMAP,
            "news.google.com": rss([("Acme raises Series A", "https://news.example.com/acme-a", "Tue, 01 Dec 2026 10:00:00 GMT")]),
            "wikipedia.org": WIKI,
        }
    )

    result = discover_sources("Acme", "https://acme.test/", fetch=fetch, validator=allow)

    urls = result.urls
    assert "https://acme.test/pricing" in urls
    assert "https://news.example.com/acme-a" in urls
    news = next(hit for hit in result.hits if hit.provider == "google-news")
    assert news.published_at == "Tue, 01 Dec 2026 10:00:00 GMT"
    assert news.source == "Tech News"
    assert news.query == "Acme"
    roles = {entry["provider"]: entry["role"] for entry in result.providers}
    assert roles["wikipedia"] == "supplementary"
    assert roles["company-sitemap"] == "primary"


def test_bing_news_exposes_the_publisher_without_redirects():
    link = (
        "https://www.bing.com/news/apiclick.aspx?ref=FexRss&tid=abc"
        "&url=https%3A%2F%2Fpublisher.example%2Fstory&c=xyz"
    )
    feed = (
        '<?xml version="1.0"?><rss><channel><item><title>Acme raises</title>'
        f"<link>{link.replace('&', '&amp;')}</link>"
        "<pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"
    )

    hits = bing_news_hits("Acme", fetch=lambda url: feed, validator=allow)

    assert hits[0].url == "https://publisher.example/story"
    assert hits[0].discovery_url.startswith("https://www.bing.com/")
    assert hits[0].published_at == "Tue, 01 Dec 2026 10:00:00 GMT"


def test_bing_news_rejects_an_unsafe_publisher():
    link = "https://www.bing.com/news/apiclick.aspx?url=http%3A%2F%2F169.254.169.254%2Fmetadata"
    feed = f'<?xml version="1.0"?><rss><channel><item><title>x</title><link>{link.replace("&", "&amp;")}</link></item></channel></rss>'

    def is_safe_url(url):
        raise UnsafeUrlError("blocked private address")

    assert bing_news_hits("Acme", fetch=lambda url: feed, validator=is_safe_url) == []


def test_redirector_hits_are_resolved_and_keep_the_original():
    hit = SearchHit(
        url="https://news.google.com/rss/articles/abc?oc=5",
        title="Acme raises",
        provider="google-news",
        query="Acme",
    )

    resolved = resolve_hit(hit, resolve=lambda url: ("https://publisher.example/story", 200))

    assert resolved.url == "https://publisher.example/story"
    assert resolved.discovery_url == hit.url
    assert resolved.fetchable is True
    assert resolved.as_metadata()["domain"] == "publisher.example"


def test_resolution_failure_is_recorded_and_excluded_from_targets():
    hit = SearchHit(
        url="https://news.google.com/rss/articles/abc?oc=5",
        title="Acme raises",
        provider="google-news",
        query="Acme",
    )

    def blocked(url):
        raise UnsafeUrlError("Host resolves to blocked address.")

    resolved = resolve_hit(hit, resolve=blocked)

    assert resolved.fetchable is False
    assert "blocked" in (resolved.resolution_error or "")
    assert DiscoveryResult(hits=[resolved]).urls == []


def test_discover_sources_resolves_before_fetching_and_reports_failures():
    fetch = make_fetch(
        {
            "acme.test/sitemap.xml": SITEMAP,
            "news.google.com": rss(
                [("Acme in the press", "https://news.google.com/rss/articles/x", "Tue, 01 Dec 2026 10:00:00 GMT")]
            ),
        }
    )

    def resolver(hit):
        if "news.google.com" in hit.url:
            return replace(hit, resolution_error="Publisher resolution returned HTTP 403.")
        return hit

    result = discover_sources("Acme", "https://acme.test/", fetch=fetch, validator=allow, resolver=resolver)

    assert all("news.google.com" not in url for url in result.urls)
    news_entry = next(entry for entry in result.providers if entry["provider"] == "google-news")
    assert news_entry["status"] == "partial"
    assert "could not be resolved" in (news_entry["detail"] or "")


def test_resolve_hit_rejects_a_redirector_that_stays_on_its_own_host():
    """Production evidence: Google News serves a JS page instead of redirecting."""
    hit = SearchHit("https://news.google.com/rss/articles/x", "Acme in the press", "google-news", "Acme")

    resolved = resolve_hit(hit, resolve=lambda url: (url, 200))

    assert resolved.fetchable is False
    assert "did not expose a publisher URL" in (resolved.resolution_error or "")


def test_relevance_uses_site_context_to_reject_namesakes():
    context = (
        "Sherpa is an AI website builder for marketing teams. "
        "Build and manage websites with AI agents and custom code."
    )
    mountaineering = SearchHit(
        "https://gear.example/sherpa-review", "Sherpa expedition backpack review", "google-news", "Sherpa"
    )
    review_site = SearchHit(
        "https://www.trustpilot.com/review/withsherpa.ai", "Sherpa Reviews", "google-news-voice", "Sherpa"
    )
    relevant = SearchHit(
        "https://tech.example/sherpa-ai", "Sherpa launches an AI website builder", "google-news", "Sherpa"
    )

    assert hit_relevance(mountaineering, "Sherpa", context) == "low"
    # Review domains are exempt from the title-based identity filter.
    assert hit_relevance(review_site, "Sherpa", context) != "low"
    assert hit_relevance(relevant, "Sherpa", context) == "high"


def test_transient_publisher_resolution_is_retried_once():
    fetch = make_fetch(
        {
            "acme.test/sitemap.xml": SITEMAP,
            "news.google.com": rss(
                [("Acme in the press", "https://news.google.com/rss/articles/x", "Tue, 01 Dec 2026 10:00:00 GMT")]
            ),
        }
    )
    calls = {"count": 0}

    def resolver(hit):
        if "news.google.com" in hit.url:
            calls["count"] += 1
            if calls["count"] == 1:
                return replace(hit, resolution_error="Publisher resolution returned HTTP 429.")
            return replace(hit, url="https://publisher.example/story", discovery_url=hit.url)
        return hit

    result = discover_sources(
        "Acme",
        "https://acme.test/",
        fetch=fetch,
        validator=allow,
        resolver=resolver,
        resolve_retries=1,
        sleep=lambda _seconds: None,
    )

    assert "https://publisher.example/story" in result.urls
    assert calls["count"] == 2


def test_source_diversity_separates_company_and_independent_domains():
    hits = [
        SearchHit("https://acme.test/a", "A", "company-sitemap", "Acme"),
        SearchHit("https://acme.test/b", "B", "company-sitemap", "Acme"),
        SearchHit("https://press.example.com/acme", "C", "google-news", "Acme"),
        SearchHit("https://en.wikipedia.org/wiki/Acme", "D", "wikipedia", "Acme"),
    ]

    summary = source_diversity(hits, "https://acme.test/")

    assert summary["companyDomains"] == ["acme.test"]
    assert summary["independentDomains"] == ["press.example.com"]
    assert summary["referenceDomains"] == ["en.wikipedia.org"]
    assert summary["independentUrls"] == 1
    assert summary["singleDomain"] is False


def test_source_diversity_classifies_community_sources():
    hits = [
        SearchHit("https://www.reddit.com/r/acme", "Discussion", "google-news-reviews", "Acme"),
        SearchHit("https://acme.test/", "Acme", "company-sitemap", "Acme"),
    ]

    summary = source_diversity(hits, "https://acme.test/")

    assert summary["communityDomains"] == ["reddit.com"]
    assert summary["companyDomains"] == ["acme.test"]


def test_relevance_flags_namesake_titles():
    namesake = SearchHit("https://press.example.com/x", "Lenovo launches a monitor", "bing-news", "Linear")
    relevant = SearchHit("https://press.example.com/y", "Linear raises a new round", "bing-news", "Linear")
    company = SearchHit("https://linear.app/pricing", "", "company-sitemap", "Linear")

    assert hit_relevance(namesake, "Linear") == "low"
    assert hit_relevance(relevant, "Linear") == "high"
    assert hit_relevance(company, "Linear") == "high"


def test_same_article_from_two_providers_is_deduplicated():
    article = "https://publisher.example/story"
    google_feed = rss([("Acme raises", article, "Tue, 01 Dec 2026 10:00:00 GMT")])
    bing_link = f"https://www.bing.com/news/apiclick.aspx?url={quote(article, safe='')}"
    bing_feed = (
        '<?xml version="1.0"?><rss><channel><item><title>Acme raises</title>'
        f"<link>{bing_link.replace('&', '&amp;')}</link></item></channel></rss>"
    )

    def fetch(url: str) -> str:
        if "news.google.com" in url:
            return google_feed
        if "bing.com" in url:
            return bing_feed
        if "acme.test/sitemap" in url:
            return SITEMAP
        if "wikipedia.org" in url:
            return WIKI
        raise TimeoutError("timed out")

    result = discover_sources("Acme", "https://acme.test/", fetch=fetch, validator=allow)

    assert result.urls.count(article) == 1


def test_rss_entity_declarations_are_refused():
    fetch = make_fetch(
        {
            "news.google.com": (
                '<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY lol "lol">]>'
                "<rss><channel><item><title>&lol;</title><link>https://news.example.com/x</link></item></channel></rss>"
            ),
        }
    )

    assert news_rss_hits("Acme", fetch=fetch, validator=allow) == []


def test_urls_are_deduplicated_across_providers():
    fetch = make_fetch(
        {
            "acme.test/sitemap.xml": SITEMAP,
            "news.google.com": rss([("Pricing page", "https://acme.test/pricing", "Mon, 01 Dec 2026 09:00:00 GMT")]),
            "wikipedia.org": WIKI,
        }
    )

    result = discover_sources("Acme", "https://acme.test/", fetch=fetch, validator=allow)

    assert result.urls.count("https://acme.test/pricing") == 1


def test_provider_failures_do_not_discard_other_hits():
    fetch = make_fetch(
        {
            "acme.test/sitemap.xml": SITEMAP,
            "news.google.com": TimeoutError("news timed out"),
            "wikipedia.org": RuntimeError("wiki exploded"),
        }
    )

    result = discover_sources("Acme", "https://acme.test/", fetch=fetch, validator=allow)

    assert any(url.startswith("https://acme.test/") for url in result.urls)
    statuses = {entry["provider"]: entry["status"] for entry in result.providers}
    assert statuses["google-news"] == "failed"
    assert statuses["wikipedia"] == "failed"
    assert statuses["company-sitemap"] == "completed"


def test_empty_results_are_reported_as_empty():
    fetch = make_fetch(
        {
            "acme.test/sitemap.xml": '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>',
            "news.google.com": rss([]),
            "bing.com": rss([]),
            "wikipedia.org": '["Acme", [], [""], []]',
        }
    )

    result = discover_sources("Acme", "https://acme.test/", fetch=fetch, validator=allow)

    assert result.hits == []
    assert {entry["status"] for entry in result.providers} == {"empty"}


def test_malformed_urls_are_dropped():
    fetch = make_fetch(
        {
            "acme.test/sitemap.xml": SITEMAP,
            "news.google.com": rss(
                [
                    ("Not a url", "not-a-url", ""),
                    ("Script", "javascript:alert(1)", ""),
                    ("Empty", "", ""),
                    ("Good", "https://news.example.com/good", ""),
                ]
            ),
            "wikipedia.org": WIKI,
        }
    )

    result = discover_sources("Acme", "https://acme.test/", fetch=fetch, validator=allow)

    news = [hit.url for hit in result.hits if hit.provider == "google-news"]
    assert news == ["https://news.example.com/good"]


def test_ssrf_unsafe_urls_are_rejected_by_the_real_validator():
    fetch = make_fetch(
        {
            "news.google.com": rss(
                [
                    ("Metadata", "http://169.254.169.254/latest/meta-data/", ""),
                    ("Loopback", "http://127.0.0.1/admin", ""),
                    ("Public", "https://news.example.com/story", ""),
                ]
            )
        }
    )

    hits = news_rss_hits("Acme", fetch=fetch, validator=is_safe_url, limit=5)

    urls = [hit.url for hit in hits]
    assert all("169.254.169.254" not in url for url in urls)
    assert all("127.0.0.1" not in url for url in urls)


def test_result_cap_and_provider_attribution():
    items = [(f"Story {index}", f"https://news.example.com/{index}", "") for index in range(10)]
    fetch = make_fetch({"news.google.com": rss(items)})

    hits = news_rss_hits("Acme", fetch=fetch, validator=allow, limit=3)

    assert len(hits) == 3
    assert all(isinstance(hit, SearchHit) and hit.provider == "google-news" for hit in hits)
    assert hits[0].as_metadata()["query"] == "Acme"
