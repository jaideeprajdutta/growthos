"""Evidence classification, excerpt selection, ranking and diversity."""

from types import SimpleNamespace

from app.models.base import utc_now
from app.research.evidence_quality import (
    classify_evidence,
    diversity_summary,
    rank_evidence,
    select_excerpt,
    source_domain,
)


def row(row_id, url, statement, excerpt="", category=None, domain=None):
    reliability = {}
    if category:
        reliability["category"] = category
    if domain:
        reliability["domain"] = domain
    return SimpleNamespace(
        id=row_id,
        source_url=url,
        source_title="",
        extracted_statement=statement,
        supporting_excerpt=excerpt,
        collected_at=utc_now(),
        reliability_json=reliability,
    )


def test_classification_prefers_url_then_body():
    assert classify_evidence("https://acme.test/pricing", "Pricing") == "pricing"
    assert classify_evidence("https://acme.test/terms", "Terms of Use") == "legal"
    assert classify_evidence("https://acme.test/x", "", "Our pricing plans include a revenue share.") == "pricing"


def test_excerpt_selection_keeps_relevant_middle_content():
    boilerplate = [f"Boilerplate paragraph {index} " * 30 for index in range(12)]
    text = "\n\n".join(boilerplate + ["Pricing starts at $25 per month with a 1% revenue share."])

    excerpt = select_excerpt(text, "pricing", max_chars=500)

    assert "revenue share" in excerpt
    assert len(excerpt) <= 500


def test_ranking_prefers_relevant_and_independent_sources():
    rows = [
        row("legal", "https://acme.test/terms", "Terms of use.", category="legal"),
        row("pricing", "https://acme.test/pricing", "Plans and pricing.", category="pricing"),
        row("news", "https://news.example.com/acme", "Acme in the news.", category="news"),
    ]

    ranked, truncated = rank_evidence(rows, "https://acme.test/", max_records=2, max_chars=10_000)

    ids = [item.id for item in ranked]
    assert "legal" not in ids
    assert {"pricing", "news"} <= set(ids)
    assert truncated is True


def test_independent_source_outranks_company_page_of_the_same_category():
    rows = [
        row("own", "https://acme.test/blog", "Same text.", category="news"),
        row("external", "https://press.example.com/acme", "Same text.", category="news"),
    ]

    ranked, _ = rank_evidence(rows, "https://acme.test/", max_records=2, max_chars=10_000)

    assert ranked[0].id == "external"


def test_ranking_deduplicates_near_identical_rows():
    shared = "Acme builds launch software for small teams. " * 4
    rows = [
        row("a", "https://acme.test/page-1", shared),
        row("b", "https://acme.test/page-2", shared),
    ]

    ranked, _ = rank_evidence(rows, "https://acme.test/")

    assert len(ranked) == 1


def test_ranking_respects_the_character_budget():
    rows = [
        row(f"row-{index}", f"https://acme.test/{index}", f"Statement {index} " + "x" * 500, "y" * 500)
        for index in range(10)
    ]

    ranked, truncated = rank_evidence(rows, "https://acme.test/", max_chars=800)

    assert len(ranked) == 1
    assert truncated is True


def test_diversity_summary_marks_single_domain_and_independence():
    self_only = [row("a", "https://acme.test/a", "x"), row("b", "https://acme.test/b", "y")]
    single = diversity_summary(self_only, "https://acme.test/")
    assert single["singleDomain"] is True
    assert single["independentDomains"] == []

    mixed = self_only + [row("c", "https://press.example.com/acme", "z")]
    summary = diversity_summary(mixed, "https://acme.test/")
    assert summary["singleDomain"] is False
    assert summary["independentDomains"] == ["press.example.com"]


def test_source_domain_normalises_www():
    assert source_domain("https://www.Acme.test/page") == "acme.test"


def test_adversarial_insertion_order_does_not_change_the_ranking():
    legal = [
        row(f"legal-{index}", f"https://acme.test/terms-{index}", f"Terms {index}.", category="legal")
        for index in range(20)
    ]
    pricing = row("pricing", "https://acme.test/pricing", "Plans and pricing.", category="pricing")

    ranked, _ = rank_evidence(legal + [pricing], "https://acme.test/", max_records=5)

    assert ranked[0].id == "pricing"


def test_oversized_document_keeps_relevant_middle_sections():
    text = "\n\n".join(
        [f"Legal boilerplate {index} " * 100 for index in range(50)]
        + ["Pricing: $25 per month plus a 1% revenue share."]
        + [f"More boilerplate {index} " * 100 for index in range(50)]
    )

    excerpt = select_excerpt(text, "pricing", max_chars=400)

    assert "revenue share" in excerpt
    assert len(excerpt) <= 400


def test_budget_selection_is_deterministic_regardless_of_input_order():
    rows = [
        row(
            f"r{index}",
            f"https://acme.test/{index}",
            f"Statement {index} " + "x" * 200,
            category=("pricing" if index % 3 == 0 else "legal"),
        )
        for index in range(15)
    ]

    first, _ = rank_evidence(rows, "https://acme.test/", max_records=6, max_chars=3000)
    second, _ = rank_evidence(list(reversed(rows)), "https://acme.test/", max_records=6, max_chars=3000)

    assert [item.id for item in first] == [item.id for item in second]


def test_ranking_preserves_the_original_row_objects():
    rows = [row("a", "https://acme.test/a", "Pricing plans.", category="pricing")]

    ranked, _ = rank_evidence(rows, "https://acme.test/")

    assert ranked[0] is rows[0]  # provenance and identity are untouched
