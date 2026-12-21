"""Tests for merging Jina Reader full text into existing evidence (T2 / S2).

The snippet is ~150 chars, so geographic tagging and market relevance fail on
thin text. The merge re-tags geo relevance and recomputes confidence from the
full page text, keeps the snippet (the aggregator dedupes and the scorer scans
``observation``), and records provenance. It never drops or shortens evidence.
"""
from app.nodes.research.worker import (
    _connector_providers,
    _merge_reader_extract,
)

SNIPPET = ("Snippet corto de search que pasa el filtro de sesenta caracteres "
           "por lo menos.")
READER_TEXT = ("Esta guia de gastronomia explica precios y proveedores para "
               "cocineros caseros en Argentina, con listas de ingredients locales.")


def make_search_item(url="https://blog.example.com/post", title="Post",
                     body=SNIPPET, geo=None, confidence="low", score=0.4):
    return {
        "area": "gastronomia",
        "source": url,
        "url": url,
        "title": title,
        "observation": body,
        "collected_at": "2026-12-21T00:00:00+00:00",
        "confidence": confidence,
        "geo_relevance": geo,
        "source_type": "web",
        "evidence_type": "search_result",
        "search_score": score,
        "source_metadata": None,
    }


def make_reader_item(url="https://blog.example.com/post", text=READER_TEXT):
    return {
        "area": "gastronomia",
        "source": url,
        "url": url,
        "title": "Post",
        "observation": text,
        "evidence_type": "reader_extract",
        "source_type": "reader_extract",
        "source_metadata": {
            "provider": "jina_reader",
            "provenance": {
                "method": "jina_reader",
                "fetched_url": url,
                "text_chars": len(text),
            },
        },
    }


def test_reader_merge_upgrades_geo_relevance_from_full_text():
    item = make_search_item(geo=None)

    _merge_reader_extract([item], make_reader_item(),
                          geography="Argentina", market="Gastronomia",
                          target_segment="cocineros caseros")

    assert item["geo_relevance"] == "target_market"


def test_reader_merge_does_not_clear_an_existing_geo_tag():
    item = make_search_item(geo="target_market")

    _merge_reader_extract([item], make_reader_item(text="Texto sin pais alguno."),
                          geography="Argentina", market=None, target_segment=None)

    assert item["geo_relevance"] == "target_market"


def test_reader_merge_keeps_the_snippet_observation():
    item = make_search_item(body=SNIPPET)

    _merge_reader_extract([item], make_reader_item(),
                          geography="Argentina", market=None, target_segment=None)

    assert item["observation"] == SNIPPET


def test_reader_merge_raises_confidence_when_the_market_term_is_only_in_full_text():
    item = make_search_item(confidence="low", score=0.4)

    _merge_reader_extract([item], make_reader_item(),
                          geography=None, market="Gastronomia",
                          target_segment=None)

    assert item["confidence"] in ("medium", "high")


def test_reader_merge_never_lowers_community_confidence():
    # A community domain is 'high' by rule, so no text change may lower it.
    url = "https://reddit.com/r/cocineros"
    item = make_search_item(url=url, confidence="high", score=0.4)

    _merge_reader_extract([item], make_reader_item(url=url, text="Texto neutral"),
                          geography=None, market=None, target_segment=None)

    assert item["confidence"] == "high"


def test_reader_merge_never_lowers_a_high_search_score():
    item = make_search_item(confidence="high", score=1.0)

    _merge_reader_extract([item], make_reader_item(text="Texto neutral"),
                          geography=None, market=None, target_segment=None)

    assert item["confidence"] == "high"


def test_reader_merge_records_reader_text_and_provenance():
    item = make_search_item()

    _merge_reader_extract([item], make_reader_item(),
                          geography=None, market=None, target_segment=None)

    reader = item["source_metadata"]["reader"]
    assert reader["text"] == READER_TEXT
    assert reader["provenance"]["method"] == "jina_reader"
    assert reader["provenance"]["fetched_url"] == "https://blog.example.com/post"


def test_reader_merge_ignores_a_url_with_no_matching_evidence():
    item = make_search_item(url="https://other.example.com/x")
    before = dict(item)

    _merge_reader_extract([item], make_reader_item(),
                          geography="Argentina", market=None, target_segment=None)

    assert item == before


def test_reader_merge_ignores_empty_reader_text():
    item = make_search_item(geo=None)

    _merge_reader_extract([item], make_reader_item(text="   "),
                          geography="Argentina", market=None, target_segment=None)

    assert item["geo_relevance"] is None
    assert item["source_metadata"] is None


def test_connector_providers_include_jina_reader():
    names = [p.name for p in _connector_providers()]
    assert "jina_reader" in names