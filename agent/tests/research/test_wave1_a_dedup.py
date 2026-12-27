"""S4 (research-wave-1 T2): unified URL dedup key across all layers.

Before this wave three different keys coexisted: the adapter deduped by the
full lowercase URL, the worker by a query-stripped key, and the graph-level
``merge_evidence`` dropped only ``#fragment`` and KEPT query strings. The
same page therefore arrived as duplicate evidence depending on the layer.

Rule: one shared pure function (lowercase, strip scheme/www, strip trailing
slash, strip query string AND fragment) used by the worker, ``merge_evidence``
and the adapter dedup.
"""
import asyncio
import json

from app.graph.research.state import merge_evidence
from app.nodes.research import worker as worker_module
from app.services.research.trailsearch_adapter import TrailSearchAdapter


# --- shared pure function -------------------------------------------------

def test_shared_key_strips_scheme_www_case_slash_query_fragment():
    from app.services.research.url_dedup import normalized_url_key

    assert (
        normalized_url_key("HTTPS://WWW.Example.com/Page/?utm_source=news#section")
        == "example.com/page"
    )
    assert normalized_url_key("http://example.com/page/") == "example.com/page"
    assert normalized_url_key("www.example.com/page?a=1") == "example.com/page"
    assert normalized_url_key("example.com/page#frag") == "example.com/page"
    assert normalized_url_key("") == ""
    assert normalized_url_key(None) == ""


# --- RED: the same URL with different query params must dedup -------------

def test_merge_evidence_drops_same_url_with_different_query_params():
    """merge_evidence must drop the duplicate that differs only by query."""
    merged = merge_evidence(
        [{"url": "https://example.com/page?utm_source=newsletter", "title": "Primero"}],
        [{"url": "https://example.com/page/", "title": "Segundo"}],
    )
    assert len(merged) == 1, (
        "query-string variants of the same URL must dedup at graph level"
    )
    assert merged[0]["title"] == "Primero"  # first wins


def test_worker_dedups_same_url_with_different_query_params(monkeypatch):
    """The worker must not collect the same page twice when the provider
    returns it with different query parameters."""

    class MockProvider:
        async def search(self, queries, max_results=5):
            body = "Contenido de prueba con longitud suficiente para pasar el filtro."
            return [
                {"url": "https://example.com/page?ref=a", "title": "Pagina A", "body": body},
                {"url": "https://example.com/page?ref=b", "title": "Pagina B", "body": body},
            ]

    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: ())

    result = asyncio.run(worker_module.research_worker({
        "current_task": {"area": "demand", "queries": ["q"]},
        "market": None,
        "target_segment": None,
    }))
    assert len(result["evidence"]) == 1, (
        "worker dedup must collapse query-string variants of the same URL"
    )


class _CapturingClient:
    """Fake httpx client that records the request params and serves a payload."""

    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def get(self, url, params=None, timeout=None):
        self.calls.append(params)

        class _Resp:
            status_code = 200
            text = payload

        return _Resp()


def _adapter(payload):
    adapter = TrailSearchAdapter(searxng_url="http://searxng.test")
    adapter.client = _CapturingClient(payload)
    return adapter


def _payload(url):
    return json.dumps({"results": [{
        "url": url,
        "title": "Resultado con titulo suficientemente largo",
        "content": "Contenido de prueba con longitud suficiente para el parseo.",
        "score": 1.0,
    }]})


def test_adapter_dedups_same_url_with_different_query_params():
    """Adapter-level merge must collapse the same page served with different
    query parameters across queries."""
    adapter = _adapter(None)
    adapter.client = _MultiPayloadClient([
        _payload("https://example.com/page?utm_source=a"),
        _payload("https://example.com/page?utm_source=b"),
    ])
    merged = asyncio.run(adapter.search(["q1", "q2"], max_results=5))
    assert len(merged) == 1, (
        "adapter dedup must collapse query-string variants of the same URL"
    )


class _MultiPayloadClient:
    """Serves a different payload per call."""

    def __init__(self, payloads):
        self.payloads = payloads
        self.index = 0

    async def get(self, url, params=None, timeout=None):
        payload = self.payloads[min(self.index, len(self.payloads) - 1)]
        self.index += 1

        class _Resp:
            status_code = 200
            text = payload

        return _Resp()


# --- PRESERVE: dedup behaviors that must stay unchanged --------------------

def test_merge_evidence_still_drops_exact_duplicates_and_keeps_urlless_items():
    """Exact duplicates still collapse (first wins) and items without URL are
    kept via the repr fallback key."""
    merged = merge_evidence(
        [{"url": "https://example.com/a", "title": "A"}],
        [
            {"url": "https://example.com/a", "title": "A2"},
            {"title": "sin url"},
        ],
    )
    assert len(merged) == 2
    assert merged[0]["title"] == "A"
    assert merged[1]["title"] == "sin url"


def test_worker_enrichment_merge_still_matches_by_normalized_url(monkeypatch):
    """_merge_enrichment must keep merging full-page enrichment into the
    matching search evidence by the normalized key."""
    evidence = [{"url": "https://example.com/page?ref=x", "source_metadata": None}]
    worker_module._merge_enrichment(evidence, {
        "url": "https://example.com/page#section",
        "source_metadata": {
            "enrichment": {"price": 25.0, "marketplace": "Gumroad"},
            "provenance": {"source": "test"},
        },
    })
    merged = evidence[0]["source_metadata"]
    assert merged["marketplace"] == "Gumroad"
    assert merged["price"] == 25.0