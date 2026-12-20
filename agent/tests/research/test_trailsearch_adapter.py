"""Focused tests for the TrailSearch adapter (S2 / R3-002 early stop).

Covers the query early-stop rule: once enough results are collected
(>= max_results total), search() must stop issuing further SearXNG
queries. Also pins the behaviors that must stay unchanged: URL dedup,
response shape, retry/backoff and the provider-error contract.
"""
import asyncio
import json

import httpx
import pytest

from app.services.research import trailsearch_adapter as _ta
from app.services.research.trailsearch_adapter import (
    TrailSearchAdapter,
    TrailSearchProviderError,
)


def _results_json(count, url_base):
    """Build a SearXNG JSON payload with `count` unique results."""
    results = [
        {
            "url": f"{url_base}/page-{i}",
            "title": f"Resultado {i} con titulo suficientemente largo",
            "content": "Contenido de prueba con longitud suficiente.",
            "score": 1.0 - i * 0.01,
            "publishedDate": None,
            "engine": "bing",
        }
        for i in range(count)
    ]
    return json.dumps({"results": results, "unresponsive_engines": []})


_EMPTY_JSON = json.dumps({"results": [], "unresponsive_engines": ["bing"]})


class _FakeResponse:
    def __init__(self, status_code, text=""):
        self.status_code = status_code
        self.text = text


class _FakeClient:
    def __init__(self, script):
        self.script = script
        self.calls = 0

    async def get(self, url, params=None, timeout=None):
        item = self.script[min(self.calls, len(self.script) - 1)]
        self.calls += 1
        if isinstance(item, BaseException):
            raise item
        return item


def _adapter_with(script):
    adapter = TrailSearchAdapter(searxng_url="http://searxng.test")
    adapter.client = _FakeClient(script)
    return adapter


@pytest.fixture
def fast_backoff(monkeypatch):
    monkeypatch.setattr(_ta, "_SEARCH_BACKOFF_BASE_SECONDS", 0.0)


# --- S2 (R3-002): early stop ---

def test_search_stops_early_once_max_results_collected(fast_backoff):
    """Once merged results reach max_results, no further queries are issued."""
    script = [
        _FakeResponse(200, _results_json(2, "https://q1.test")),
        _FakeResponse(200, _results_json(2, "https://q2.test")),
        _FakeResponse(200, _results_json(2, "https://q3.test")),
        _FakeResponse(200, _results_json(2, "https://q4.test")),
    ]
    adapter = _adapter_with(script)
    results = asyncio.run(adapter.search(["q1", "q2", "q3", "q4"], max_results=4))
    assert adapter.client.calls == 2, (
        "early stop must prevent queries 3 and 4 after max_results is reached"
    )
    assert len(results) == 4
    assert [r["url"] for r in results] == [
        "https://q1.test/page-0",
        "https://q1.test/page-1",
        "https://q2.test/page-0",
        "https://q2.test/page-1",
    ]


def test_search_issues_all_queries_while_below_max_results(fast_backoff):
    """When total results stay below max_results, every query still runs."""
    script = [
        _FakeResponse(200, _results_json(1, "https://q1.test")),
        _FakeResponse(200, _results_json(1, "https://q2.test")),
        _FakeResponse(200, _results_json(1, "https://q3.test")),
    ]
    adapter = _adapter_with(script)
    results = asyncio.run(adapter.search(["q1", "q2", "q3"], max_results=5))
    assert adapter.client.calls == 3
    assert len(results) == 3


def test_search_early_stop_with_dedup_across_queries(fast_backoff):
    """Dedup keeps working and the early stop still fires once enough
    unique results are collected across overlapping queries."""
    q1 = _results_json(2, "https://q1.test")  # page-0, page-1
    # q2 repeats q1's page-0 (dropped by dedup) and adds one new URL,
    # bringing the merged total to exactly max_results (3).
    q2_payload = {
        "results": [
            {
                "url": "https://q1.test/page-0",
                "title": "Duplicado de la primera consulta",
                "content": "Contenido del duplicado.",
                "score": 0.5,
            },
            {
                "url": "https://q2.test/nuevo-1",
                "title": "Nuevo resultado uno",
                "content": "Contenido uno.",
                "score": 0.9,
            },
        ]
    }
    script = [
        _FakeResponse(200, q1),
        _FakeResponse(200, json.dumps(q2_payload)),
        _FakeResponse(200, _results_json(2, "https://q3.test")),
    ]
    adapter = _adapter_with(script)
    results = asyncio.run(adapter.search(["q1", "q2", "q3"], max_results=3))
    assert adapter.client.calls == 2, (
        "third query must not be issued once 3 unique results are collected"
    )
    assert len(results) == 3
    urls = [r["url"] for r in results]
    assert "https://q1.test/page-0" in urls
    assert "https://q2.test/nuevo-1" in urls
    assert len(urls) == len(set(urls)), "URL dedup must still hold"


# --- PRESERVE: unchanged behaviors touched by the early-stop change ---

def test_search_single_query_caps_at_max_results(fast_backoff):
    """Single-query behavior and response shape are unchanged."""
    script = [_FakeResponse(200, _results_json(7, "https://solo.test"))]
    adapter = _adapter_with(script)
    results = asyncio.run(adapter.search("solo", max_results=5))
    assert adapter.client.calls == 1
    assert len(results) == 5
    result = results[0]
    for key in ("url", "title", "body", "score", "published_date", "commercial"):
        assert key in result, f"response shape must keep '{key}'"


def test_search_retries_transient_errors_then_succeeds(fast_backoff):
    """Retry/backoff contract unchanged after the early-stop change."""
    script = [
        httpx.TransportError("connection refused"),
        httpx.TransportError("connection refused"),
        _FakeResponse(200, _results_json(1, "https://ok.test")),
    ]
    adapter = _adapter_with(script)
    results = asyncio.run(adapter.search("finanzas personales"))
    assert adapter.client.calls == 3
    assert len(results) >= 1


def test_search_raises_provider_error_after_max_attempts(fast_backoff):
    """Provider outage still raises TrailSearchProviderError after retries."""
    script = [httpx.TransportError("connection refused")]
    adapter = _adapter_with(script)
    with pytest.raises(TrailSearchProviderError):
        asyncio.run(adapter.search("finanzas personales"))
    assert adapter.client.calls == _ta._SEARCH_MAX_ATTEMPTS


def test_search_retries_on_empty_results(fast_backoff):
    """Empty 200 responses are still retried before being accepted."""
    script = [
        _FakeResponse(200, _EMPTY_JSON),
        _FakeResponse(200, _results_json(1, "https://ok.test")),
    ]
    adapter = _adapter_with(script)
    results = asyncio.run(adapter.search("finanzas personales"))
    assert adapter.client.calls == 2
    assert len(results) >= 1