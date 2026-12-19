"""Tests for TrailSearch adapter."""
import pytest
import sys
sys.path.insert(0, '.')

from pathlib import Path
import os


def test_import_trailsearch_adapter():
    """Test that TrailSearchAdapter can be imported without errors."""
    from app.services.research.trailsearch_adapter import TrailSearchAdapter
    assert TrailSearchAdapter is not None


def test_get_trailsearch_adapter_creation():
    """Test creating TrailSearchAdapter instance."""
    from app.services.research.trailsearch_adapter import get_trailsearch_adapter
    
    # Mock SearXNG URL if needed
    searxng_url = os.environ.get('TRAILSEARCH_SEARXNG_URL', 'http://localhost:8081')
    
    try:
        adapter = get_trailsearch_adapter(
            searxng_url=searxng_url,
            trafilatura_enabled=True
        )
        assert adapter is not None
        print(f"✓ Created adapter for {adapter.searxng_url}")
    except Exception as e:
        pytest.skip(f"SearXNG not available for test: {str(e)[:100]}")


def test_trailsearch_adapter_has_search_method():
    """Test that TrailSearchAdapter has search method."""
    from app.services.research.trailsearch_adapter import TrailSearchAdapter
    
    adapter = TrailSearchAdapter(searxng_url='http://localhost:8081')
    assert hasattr(adapter, 'search')
    assert callable(getattr(adapter, 'search'))


def test_trailsearch_adapter_inherits_from_runtime_error():
    """Test TrailSearchProviderError exists."""
    from app.services.research.trailsearch_adapter import TrailSearchProviderError
    assert issubclass(TrailSearchProviderError, RuntimeError)


# --- retry / backoff behaviour (S3) ---
import asyncio as _asyncio
import httpx as _httpx
import pytest as _pytest
from app.services.research import trailsearch_adapter as _ta
from app.services.research.trailsearch_adapter import (
    TrailSearchAdapter as _TrailSearchAdapter,
    TrailSearchProviderError as _TrailSearchProviderError,
)

import json as _json

_VALID_RESULT_JSON = _json.dumps({
    "query": "finanzas personales",
    "results": [
        {
            "url": "https://ejemplo.com/articulo",
            "title": "Titulo de prueba lo suficientemente largo para pasar el filtro",
            "content": "Snippet de prueba con contenido suficiente para ser valido.",
            "score": 1.0,
            "publishedDate": None,
            "engine": "bing",
        }
    ],
    "unresponsive_engines": [],
})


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
    adapter = _TrailSearchAdapter(searxng_url="http://searxng.test")
    adapter.client = _FakeClient(script)
    return adapter


@pytest.fixture
def fast_backoff(monkeypatch):
    monkeypatch.setattr(_ta, "_SEARCH_BACKOFF_BASE_SECONDS", 0.0)


def test_search_retries_transient_errors_then_succeeds(fast_backoff):
    script = [
        _httpx.TransportError("connection refused"),
        _httpx.TransportError("connection refused"),
        _FakeResponse(200, _VALID_RESULT_JSON),
    ]
    adapter = _adapter_with(script)
    results = _asyncio.run(adapter.search("finanzas personales"))
    assert adapter.client.calls == 3
    assert len(results) >= 1


def test_search_retries_http_error_then_succeeds(fast_backoff):
    script = [
        _FakeResponse(503),
        _FakeResponse(200, _VALID_RESULT_JSON),
    ]
    adapter = _adapter_with(script)
    results = _asyncio.run(adapter.search("finanzas personales"))
    assert adapter.client.calls == 2
    assert len(results) >= 1


def test_search_raises_provider_error_after_max_attempts(fast_backoff):
    script = [_httpx.TransportError("connection refused")]
    adapter = _adapter_with(script)
    with _pytest.raises(_TrailSearchProviderError):
        _asyncio.run(adapter.search("finanzas personales"))
    assert adapter.client.calls == _ta._SEARCH_MAX_ATTEMPTS


# --- SearXNG JSON format (T1) ---
def test_search_parses_searxng_json_response(fast_backoff):
    """T1: adapter parses SearXNG JSON format (results[]), not HTML."""
    script = [_FakeResponse(200, _VALID_RESULT_JSON)]
    adapter = _adapter_with(script)
    results = _asyncio.run(adapter.search("finanzas personales"))
    assert len(results) >= 1
    assert results[0]["url"] == "https://ejemplo.com/articulo"
    assert results[0]["title"].startswith("Titulo de prueba")
    assert results[0]["score"] == 1.0


# --- retry on empty results (T2) ---
_EMPTY_RESULT_JSON = _json.dumps({
    "query": "finanzas personales",
    "results": [],
    "unresponsive_engines": ["duckduckgo", "CAPTCHA"],
})


def test_search_retries_on_empty_results(fast_backoff):
    """T2: retry when SearXNG returns 0 results on a 200 (rate-limit)."""
    script = [
        _FakeResponse(200, _EMPTY_RESULT_JSON),
        _FakeResponse(200, _VALID_RESULT_JSON),
    ]
    adapter = _adapter_with(script)
    results = _asyncio.run(adapter.search("finanzas personales"))
    assert adapter.client.calls == 2
    assert len(results) >= 1

