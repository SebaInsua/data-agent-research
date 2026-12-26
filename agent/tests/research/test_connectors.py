"""Deterministic tests for real-data connectors (T1-T4 / S1, S3, S4).

All HTTP/pytrends access is mocked via module-level seams so tests never hit
the network. Rules covered:
- providers never raise into the research run (degraded note on failure),
- degraded notes clearly mark unavailability (no invented numbers),
- real numbers only when actually returned (mocked responses),
- page enrichment extracts from the FULL page, not the snippet,
- worker merges connector evidence additively (existing behavior intact).
"""
import asyncio

import requests

from app.services.research.connectors.base import EvidenceProvider


class FakeResponse:
    """Minimal requests.Response stand-in for mocked HTTP seams."""

    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON body")
        return self._payload


# ---------------------------------------------------------------------------
# Rule: providers never raise; failures become provenance-marked degraded notes
# ---------------------------------------------------------------------------

class BrokenProvider(EvidenceProvider):
    name = "broken"
    evidence_type = "trend_signal"
    source_type = "trend_signal"

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None):
        raise RuntimeError("boom")


def test_provider_never_raises_and_emits_degraded_note():
    provider = BrokenProvider()
    result = provider.collect("demand", market="ebooks")
    assert len(result) == 1
    note = result[0]
    assert note["data_mode"] == "degraded"
    assert note["source_metadata"]["degraded"] is True
    assert note["source_metadata"]["provider"] == "broken"
    assert "unavailable" in note["observation"].lower()
    # degraded note must not report invented numbers
    assert "no numbers are reported" in note["observation"]


# ---------------------------------------------------------------------------
# Rule: TrendsProvider degrades on blocked/missing pytrends; real numbers only
# when actually returned
# ---------------------------------------------------------------------------

def test_trends_provider_degrades_on_google_error(monkeypatch):
    from app.services.research.connectors import trends as trends_module

    def blocked_fetch(self, keywords, geography):
        raise requests.exceptions.HTTPError("400 Client Error for url: trends.google.com")

    monkeypatch.setattr(trends_module.TrendsProvider, "_fetch", blocked_fetch)
    provider = trends_module.TrendsProvider()
    result = provider.collect("demand", market="educacion", target_segment="cursos online")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert result[0]["evidence_type"] == "trend_signal"
    assert "unavailable" in result[0]["observation"].lower()


def test_trends_provider_degrades_when_pytrends_missing(monkeypatch):
    from app.services.research.connectors import trends as trends_module

    def missing_fetch(self, keywords, geography):
        raise ImportError("No module named 'pytrends'")

    monkeypatch.setattr(trends_module.TrendsProvider, "_fetch", missing_fetch)
    provider = trends_module.TrendsProvider()
    result = provider.collect("demand", market="educacion", target_segment="cursos")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert result[0]["source_metadata"]["reason"] == "pytrends_not_installed"


def test_trends_provider_degrades_on_empty_payload(monkeypatch):
    from app.services.research.connectors import trends as trends_module

    monkeypatch.setattr(
        trends_module.TrendsProvider, "_fetch",
        lambda self, keywords, geography: {"interest": {}, "related": {}},
    )
    provider = trends_module.TrendsProvider()
    result = provider.collect("demand", market="educacion", target_segment="cursos")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"


def test_trends_provider_reports_real_interest_numbers(monkeypatch):
    from app.services.research.connectors import trends as trends_module

    fake_data = {
        "interest": {
            "cursos online": [
                {"period": "2024-11-01", "value": 80.0},
                {"period": "2024-12-01", "value": 100.0},
            ],
        },
        "related": {
            "cursos online": {
                "top": [{"query": "curso de notion", "value": 100}],
                "rising": [],
            },
        },
    }
    monkeypatch.setattr(
        trends_module.TrendsProvider, "_fetch",
        lambda self, keywords, geography: fake_data,
    )
    provider = trends_module.TrendsProvider()
    result = provider.collect("demand", market="educacion", target_segment="cursos online")
    assert len(result) == 1
    ev = result[0]
    assert ev["data_mode"] is None
    assert ev["evidence_type"] == "trend_signal"
    # real numbers from the mocked response: latest 100, average 90 over 2
    assert "100" in ev["observation"]
    assert "90" in ev["observation"]
    summary = ev["source_metadata"]["interest_summary"]
    assert summary["latest"] == 100.0
    assert summary["average"] == 90.0
    assert summary["periods"] == 2


def test_urllib3_compat_shim_translates_method_whitelist():
    """pytrends 4.9.2 passes removed urllib3 1.x kwarg; shim must translate."""
    from app.services.research.connectors.trends import install_urllib3_retry_compat
    from urllib3.util.retry import Retry

    assert install_urllib3_retry_compat() is True
    retry = Retry(method_whitelist=["GET", "POST"])
    assert "GET" in retry.allowed_methods
    assert "POST" in retry.allowed_methods


# ---------------------------------------------------------------------------
# Rule: WikipediaPageviewsProvider — real view counts only when returned;
# non-200 (404/403 in this environment) degrades
# ---------------------------------------------------------------------------

def test_wikipedia_provider_degrades_on_non_200(monkeypatch):
    from app.services.research.connectors import wikipedia as wiki_module

    monkeypatch.setattr(
        wiki_module, "_http_get",
        lambda url, headers=None, timeout=8: FakeResponse(status_code=404),
    )
    provider = wiki_module.WikipediaPageviewsProvider()
    result = provider.collect("demand", market="productividad", target_segment="notion", language="es")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert result[0]["source_type"] == "pageviews"
    assert "unavailable" in result[0]["observation"].lower()


def test_wikipedia_provider_degrades_on_connection_error(monkeypatch):
    from app.services.research.connectors import wikipedia as wiki_module

    def blocked(url, headers=None, timeout=8):
        raise requests.exceptions.ConnectionError("network blocked")

    monkeypatch.setattr(wiki_module, "_http_get", blocked)
    provider = wiki_module.WikipediaPageviewsProvider()
    result = provider.collect("demand", market="productividad", target_segment="notion")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"


def test_wikipedia_provider_reports_real_pageviews(monkeypatch):
    from app.services.research.connectors import wikipedia as wiki_module

    payload = {
        "items": [
            {"timestamp": "2024110100", "views": 500},
            {"timestamp": "2024120100", "views": 1500},
        ],
    }
    monkeypatch.setattr(
        wiki_module, "_http_get",
        lambda url, headers=None, timeout=8: FakeResponse(status_code=200, payload=payload),
    )
    provider = wiki_module.WikipediaPageviewsProvider()
    # candidates: market first, then target_segment -> 2 articles fetched
    result = provider.collect("demand", market="productividad", target_segment="notion", language="es")
    assert len(result) == 2
    for ev in result:
        assert ev["data_mode"] is None
        assert ev["evidence_type"] == "pageviews"
        assert ev["source_metadata"]["total_views"] == 2000
        # real numbers from the mocked response
        assert "2000" in ev["observation"]
    assert result[0]["url"].endswith("/wiki/Productividad")
    assert result[1]["url"].endswith("/wiki/Notion")


# ---------------------------------------------------------------------------
# Rule: PageEnrichmentProvider — FULL page content, no fabrication
# ---------------------------------------------------------------------------

def test_page_enrichment_extracts_price_from_full_page(monkeypatch):
    from app.services.research.connectors import page_enrichment as pe_module

    html = (
        "<html><body><h1>Curso de Notion</h1>"
        "<p>Precio US$ 25.000 ARS. 1,234 sales. 87 reviews.</p>"
        "</body></html>"
    )
    monkeypatch.setattr(
        pe_module, "_http_get",
        lambda url, headers=None, timeout=6: FakeResponse(status_code=200, text=html),
    )
    provider = pe_module.PageEnrichmentProvider()
    evidence = [{"url": "https://example.gumroad.com/l/curso-notion", "title": "Curso de Notion"}]
    result = provider.collect("demand", evidence=evidence)
    assert len(result) == 1
    ev = result[0]
    assert ev["evidence_type"] == "enriched_page"
    enrichment = ev["source_metadata"]["enrichment"]
    assert enrichment["price"] == 25000.0
    assert enrichment["sales_count"] == 1234
    assert enrichment["reviews_count"] == 87
    assert enrichment["marketplace"] == "Gumroad"
    provenance = ev["source_metadata"]["provenance"]
    assert provenance["method"] == "full_page_fetch"
    assert provenance["fetched_url"] == "https://example.gumroad.com/l/curso-notion"


def test_page_enrichment_returns_nothing_on_fetch_failure(monkeypatch):
    from app.services.research.connectors import page_enrichment as pe_module

    def blocked(url, headers=None, timeout=6):
        raise requests.exceptions.ConnectionError("blocked")

    monkeypatch.setattr(pe_module, "_http_get", blocked)
    provider = pe_module.PageEnrichmentProvider()
    result = provider.collect("demand", evidence=[{"url": "https://x.gumroad.com/l/a", "title": "A"}])
    assert result == []


def test_page_enrichment_returns_nothing_without_commercial_data(monkeypatch):
    from app.services.research.connectors import page_enrichment as pe_module

    monkeypatch.setattr(
        pe_module, "_http_get",
        lambda url, headers=None, timeout=6: FakeResponse(status_code=200, text="A plain page without prices."),
    )
    provider = pe_module.PageEnrichmentProvider()
    result = provider.collect("demand", evidence=[{"url": "https://x.gumroad.com/l/a", "title": "A"}])
    assert result == []


def test_non_marketplace_fetching_limited_to_top_n(monkeypatch):
    # Wave 3 T5 (S2/D8): the old "marketplace-only qualification" rule became
    # "marketplace pass + bounded top-N non-marketplace pass". Non-marketplace
    # URLs are still never fetched unbounded: only the documented top-N,
    # ranked by score, are attempted. Intent preserved from the previous
    # test_page_enrichment_skips_non_marketplace_urls (calls were asserted zero).
    from app.services.research.connectors import page_enrichment as pe_module

    calls = []

    def fake_get(url, headers=None, timeout=6):
        calls.append(url)
        return FakeResponse(status_code=200, text="US$ 10 and 5 sales")

    monkeypatch.setattr(pe_module, "_http_get", fake_get)
    provider = pe_module.PageEnrichmentProvider()
    evidence = [
        {"url": f"https://blog{i}.example.com/post", "title": f"Post {i}",
         "search_score": float(i) / 10}
        for i in range(6)
    ]
    result = provider.collect("demand", evidence=evidence)
    assert len(calls) == pe_module.MAX_NON_MARKETPLACE_URLS  # capped, not zero
    assert len(result) == pe_module.MAX_NON_MARKETPLACE_URLS


# ---------------------------------------------------------------------------
# Rule: worker merges connector evidence additively; existing behavior intact
# ---------------------------------------------------------------------------

SEARCH_URL = "https://example.gumroad.com/l/curso"


class MockSearchProvider:
    async def search(self, queries, max_results=5):
        return [{
            "url": SEARCH_URL,
            "title": "Curso de Notion",
            "body": "Curso de Notion publicado en Gumroad con informacion comercial del vendedor.",
            "score": 0.9,
        }]


class FakeTrendsProvider:
    name = "google_trends"

    def collect(self, area, market=None, target_segment=None,
                geography=None, language=None, evidence=None):
        return [{
            "area": area, "url": "https://trends.google.com/trends/explore?q=cursos",
            "title": "Google Trends: cursos", "observation": "interest 100",
            "evidence_type": "trend_signal", "source_type": "trend_signal",
            "data_mode": None, "source_metadata": {"provider": self.name},
        }]


class FakeWikipediaProvider:
    name = "wikipedia_pageviews"

    def collect(self, area, market=None, target_segment=None,
                geography=None, language=None, evidence=None):
        return [{
            "area": area, "url": "https://es.wikipedia.org/wiki/Cursos",
            "title": "Wikipedia pageviews: Cursos", "observation": "2000 views",
            "evidence_type": "pageviews", "source_type": "pageviews",
            "data_mode": None, "source_metadata": {"provider": self.name},
        }]


class FakeEnrichmentProvider:
    name = "page_enrichment"

    def collect(self, area, market=None, target_segment=None,
                geography=None, language=None, evidence=None):
        return [{
            "area": area, "url": SEARCH_URL,
            "title": "Curso de Notion", "observation": "price 25000",
            "evidence_type": "enriched_page", "source_type": "enriched_page",
            "data_mode": None,
            "source_metadata": {
                "provider": self.name,
                "enrichment": {
                    "marketplace": "Gumroad", "price": 25000.0, "currency": "USD",
                    "sales_count": 1234, "reviews_count": 87,
                },
                "provenance": {"method": "full_page_fetch", "fetched_url": SEARCH_URL},
            },
        }]


def test_worker_merges_connector_evidence_additively(monkeypatch):
    from app.nodes.research import worker as worker_module

    monkeypatch.setattr(worker_module, "_PROVIDER", MockSearchProvider())
    monkeypatch.setattr(
        worker_module, "_connector_providers",
        lambda: (FakeTrendsProvider(), FakeWikipediaProvider(), FakeEnrichmentProvider()),
    )

    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["curso notion"]},
        "market": "educacion",
        "target_segment": "notion",
        "geography": "Argentina",
        "use_data_connectors": True,
    }))

    evidence = result["evidence"]
    urls = [e["url"] for e in evidence]
    # connector evidence merged in
    assert "https://trends.google.com/trends/explore?q=cursos" in urls
    assert "https://es.wikipedia.org/wiki/Cursos" in urls
    # search evidence intact (additive, not replaced)
    search_ev = next(e for e in evidence if e["url"] == SEARCH_URL)
    assert search_ev["evidence_type"] == "search_result"
    assert search_ev["title"] == "Curso de Notion"
    # enrichment merged in place into the matching search evidence
    meta = search_ev["source_metadata"] or {}
    assert meta.get("price") == 25000.0
    assert meta.get("sales_count") == 1234
    enrichment = meta.get("enrichment") or {}
    assert enrichment.get("source") == "enriched_page"
    assert enrichment.get("provenance", {}).get("method") == "full_page_fetch"


def test_worker_keeps_degraded_connector_notes_when_flag_on(monkeypatch):
    """Degraded notes are provenance-marked evidence, not silent drops."""
    from app.nodes.research import worker as worker_module

    class DegradedTrends:
        name = "google_trends"

        def collect(self, area, market=None, target_segment=None,
                    geography=None, language=None, evidence=None):
            return [{
                "area": area, "url": "", "title": "google_trends: unavailable",
                "observation": "source unavailable (HTTPError); no numbers are reported",
                "evidence_type": "trend_signal", "source_type": "trend_signal",
                "data_mode": "degraded",
                "source_metadata": {"provider": self.name, "degraded": True},
            }]

    monkeypatch.setattr(worker_module, "_PROVIDER", MockSearchProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: (DegradedTrends(),))

    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["curso notion"]},
        "market": "educacion",
        "use_data_connectors": True,
    }))
    degraded = [e for e in result["evidence"] if e.get("data_mode") == "degraded"]
    assert len(degraded) == 1
    assert degraded[0]["source_metadata"]["degraded"] is True


def test_worker_connectors_disabled_by_default(monkeypatch):
    """PRESERVE: without the flag, existing search-only behavior is unchanged."""
    from app.nodes.research import worker as worker_module

    def forbidden():
        raise AssertionError("connectors must not run when flag is off")

    monkeypatch.setattr(worker_module, "_PROVIDER", MockSearchProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", forbidden)

    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["curso notion"]},
        "market": "educacion",
        "target_segment": "notion",
    }))
    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["evidence_type"] == "search_result"


from app.nodes.research.worker import research_worker  # noqa: E402  (used above)

if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])