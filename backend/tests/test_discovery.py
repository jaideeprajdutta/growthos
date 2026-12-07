"""External discovery: providers, dedupe, failures, SSRF, caps and provenance."""

from app.research.discovery import SearchHit, discover_sources, news_rss_hits
from app.research.url_safety import is_safe_url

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
