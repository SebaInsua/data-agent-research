"""SearXNG options-fallback tests (research-followups F2b).

SearXNG answers HTTP 200 with an empty results[] when a query option
legitimately empties an otherwise productive query: e.g. time_range
filtering against an engine whose results carry no publishedDate (bing),
or language filtering. The adapter must fall back to ONE retry without
the options before accepting "no results", so the worker's intentional
language/time_range wiring degrades gracefully instead of silently
starving the search path (observed: SearXNG 0 survivors in jobs
e77dfc7a and 4d6bb2de with errors=[]).

Pins: fallback happens exactly once, only after the options queries stay
empty, the fallback request carries no option params, and a successful
options query never triggers it.
"""
import json

from app.services.research import trailsearch_adapter as _ta
from app.services.research.trailsearch_adapter import TrailSearchAdapter


def _results_json(count, url_base):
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


class _RecordingClient:
    """Serves a script of responses and records the params of each call."""

    def __init__(self, script):
        self.script = script
        self.params_log = []

    async def get(self, url, params=None, timeout=None):
        item = self.script[min(len(self.params_log), len(self.script) - 1)]
        self.params_log.append(params)
        return item


def _adapter_with(script):
    adapter = TrailSearchAdapter(searxng_url="http://searxng.test")
    adapter.client = _RecordingClient(script)
    return adapter


def _opts():
    return {"language": "es", "time_range": "year", "categories": "general"}


import pytest


@pytest.fixture
def fast_backoff(monkeypatch):
    monkeypatch.setattr(_ta, "_SEARCH_BACKOFF_BASE_SECONDS", 0.0)


def test_empty_options_query_falls_back_once_without_options(fast_backoff):
    """Two empty attempts with options, then an unoptioned retry succeeds."""
    adapter = _adapter_with([
        _FakeResponse(200, _EMPTY_JSON),   # attempt 1 with options
        _FakeResponse(200, _EMPTY_JSON),   # attempt 2 with options
        _FakeResponse(200, _results_json(3, "https://fb.test")),  # fallback
    ])

    results = await_search(adapter, max_results=3)

    assert len(results) == 3
    fallback_params = adapter.client.params_log[-1]
    for name in ("language", "time_range", "categories"):
        assert fallback_params.get(name) is None, (
            f"fallback request must drop '{name}'"
        )


def test_fallback_also_empty_returns_no_results_without_more_calls(fast_backoff):
    """Fallback fires exactly once; both empty means genuine no-results."""
    adapter = _adapter_with([
        _FakeResponse(200, _EMPTY_JSON),
        _FakeResponse(200, _EMPTY_JSON),
        _FakeResponse(200, _EMPTY_JSON),
    ])

    results = await_search(adapter, max_results=3)

    assert results == []
    assert len(adapter.client.params_log) == 3  # 2 options + 1 fallback


def test_options_results_never_trigger_fallback(fast_backoff):
    """A productive options query returns without any unoptioned retry."""
    adapter = _adapter_with([
        _FakeResponse(200, _results_json(2, "https://fb.test")),
    ])

    results = await_search(adapter, max_results=3)

    assert len(results) == 2
    assert len(adapter.client.params_log) == 1


def _search(adapter, **kwargs):
    return adapter.search(
        "calendarios digitales para emprendedores",
        max_results=kwargs.get("max_results", 3),
        language="es", time_range="year", categories="general",
    )


# asyncio.run without pytest-asyncio (suite style check: other adapter tests
# call adapter.search through asyncio.run as well).
def await_search(adapter, max_results):
    import asyncio
    return asyncio.run(_search(adapter, max_results=max_results))