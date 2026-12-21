"""Tests for web search providers (Tavily/Exa) behind opt-in flags + budget.

Feature evidence-sources-v2 T2/S2: Tavily and Exa are merged into the search
adapter behind flags, with a monthly query budget and SearXNG as fallback.
Default behaviour (no providers) must be unchanged.
"""
import asyncio
import json
import sys

sys.path.insert(0, '.')

import httpx
import pytest

from app.services.research import web_search_providers as wsp
from app.services.research.trailsearch_adapter import TrailSearchAdapter


# --- budget ---

def test_budget_consume_and_limit(tmp_path):
    budget = wsp.SearchBudget(tmp_path / "budget.json", month="2026-12")
    assert budget.try_consume("tavily", 2) is True
    assert budget.try_consume("tavily", 2) is True
    assert budget.try_consume("tavily", 2) is False
    assert budget.used("tavily") == 2

    # persisted across instances
    reloaded = wsp.SearchBudget(tmp_path / "budget.json", month="2026-12")
    assert reloaded.used("tavily") == 2


def test_budget_month_separation(tmp_path):
    budget = wsp.SearchBudget(tmp_path / "budget.json", month="2026-12")
    budget.try_consume("tavily", 10)
    other_month = wsp.SearchBudget(tmp_path / "budget.json", month="2026-11")
    assert other_month.used("tavily") == 0


# --- tavily ---

def _tavily_payload():
    return {"results": [{
        "title": "Guia Plantilla Presupuesto Cocinero",
        "url": "https://soytutti.com/guias/plantilla-presupuesto-cocinero",
        "content": "x" * 900,
        "score": 0.9,
        "published_date": "2026-01-01",
    }]}


def test_tavily_disabled_without_key(tmp_path):
    def handler(request):
        raise AssertionError("HTTP must not be called when disabled")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = wsp.TavilySearchProvider("", wsp.SearchBudget(tmp_path / "b.json"), client=client)
    assert asyncio.run(provider.search("cocineros")) == []


def test_tavily_maps_results(tmp_path):
    def handler(request):
        assert request.headers["Authorization"].startswith("Bearer ")
        return httpx.Response(200, json=_tavily_payload())

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    budget = wsp.SearchBudget(tmp_path / "b.json", month="2026-12")
    provider = wsp.TavilySearchProvider("tvly-test", budget, client=client)
    results = asyncio.run(provider.search("cocineros"))
    assert len(results) == 1
    item = results[0]
    assert item["url"] == "https://soytutti.com/guias/plantilla-presupuesto-cocinero"
    assert len(item["body"]) == 500  # capped like SearXNG body
    assert item["score"] == 0.9
    assert budget.used("tavily") == 1


def test_tavily_budget_exhausted_returns_empty(tmp_path):
    def handler(request):
        raise AssertionError("HTTP must not be called when budget exhausted")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    budget = wsp.SearchBudget(tmp_path / "b.json", month="2026-12")
    provider = wsp.TavilySearchProvider("tvly-test", budget, limit=0, client=client)
    assert asyncio.run(provider.search("cocineros")) == []


# --- exa ---

def test_exa_maps_results(tmp_path):
    def handler(request):
        assert request.headers["x-api-key"] == "exa-test"
        return httpx.Response(200, json={"results": [{
            "title": "Carrusel de recetas TikTok",
            "url": "https://ferohq.com/es/plantillas/carrusel-de-recetas",
            "text": "y" * 2000,
            "score": 0.8,
        }]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    budget = wsp.SearchBudget(tmp_path / "b.json", month="2026-12")
    provider = wsp.ExaSearchProvider("exa-test", budget, client=client)
    results = asyncio.run(provider.search("plantillas"))
    assert len(results) == 1
    assert len(results[0]["body"]) == 500
    assert budget.used("exa") == 1


def test_exa_disabled_without_key(tmp_path):
    def handler(request):
        raise AssertionError("HTTP must not be called when disabled")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = wsp.ExaSearchProvider("", wsp.SearchBudget(tmp_path / "b.json"), client=client)
    assert asyncio.run(provider.search("plantillas")) == []


# --- adapter integration ---

class StubProvider:
    name = "stub"

    def __init__(self, results=None, exc=None):
        self._results = results or []
        self._exc = exc

    async def search(self, query, max_results=5):
        if self._exc:
            raise self._exc
        return self._results


def _searxng_client(payload):
    def handler(request):
        return httpx.Response(200, json=payload)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


_SEARXNG_PAYLOAD = {"results": [
    {"title": "Presupuestos para cocineros caseros", "url": "https://ejemplo.com/presupuestos",
     "content": "presupuestos cocineros caseros", "score": 0.5},
]}


def test_adapter_merges_provider_results(tmp_path):
    adapter = TrailSearchAdapter(searxng_url="http://localhost:8081", web_providers=[
        StubProvider(results=[{"url": "https://provider.com/a", "title": "Provider A",
                               "body": "plantillas cocineros", "score": 0.9,
                               "published_date": None, "commercial": None}]),
    ])
    adapter.client = _searxng_client(_SEARXNG_PAYLOAD)
    merged = asyncio.run(adapter.search("plantillas"))
    urls = [r["url"] for r in merged]
    assert "https://provider.com/a" in urls
    assert "https://ejemplo.com/presupuestos" in urls


def test_adapter_dedupes_provider_vs_searxng(tmp_path):
    adapter = TrailSearchAdapter(searxng_url="http://localhost:8081", web_providers=[
        StubProvider(results=[{"url": "https://ejemplo.com/presupuestos", "title": "Dup",
                               "body": "presupuestos cocineros", "score": 0.9,
                               "published_date": None, "commercial": None}]),
    ])
    adapter.client = _searxng_client(_SEARXNG_PAYLOAD)
    merged = asyncio.run(adapter.search("presupuestos"))
    assert len([r for r in merged if r["url"] == "https://ejemplo.com/presupuestos"]) == 1


def test_adapter_applies_relevance_filter_to_provider_results():
    provider_result = {"url": "https://junk.com/x", "title": "Login - IG UK",
                       "body": "inicia sesion cuentas google", "score": 0.1,
                       "published_date": None, "commercial": None}
    adapter = TrailSearchAdapter(searxng_url="http://localhost:8081", web_providers=[
        StubProvider(results=[provider_result]),
    ])
    adapter.client = _searxng_client({"results": []})
    merged = asyncio.run(adapter.search('"presupuestos" cocineros caseros'))
    assert all(r["url"] != "https://junk.com/x" for r in merged)


def test_adapter_falls_back_when_provider_fails():
    adapter = TrailSearchAdapter(searxng_url="http://localhost:8081", web_providers=[
        StubProvider(exc=RuntimeError("provider outage")),
    ])
    adapter.client = _searxng_client(_SEARXNG_PAYLOAD)
    merged = asyncio.run(adapter.search("presupuestos"))
    assert len(merged) == 1  # SearXNG still delivers


def test_adapter_default_unchanged_without_providers():
    adapter = TrailSearchAdapter(searxng_url="http://localhost:8081")
    adapter.client = _searxng_client(_SEARXNG_PAYLOAD)
    merged = asyncio.run(adapter.search("presupuestos"))
    assert len(merged) == 1
    assert merged[0]["url"] == "https://ejemplo.com/presupuestos"


# --- wiring (search_provider) ---

def test_get_search_provider_flags_off_by_default(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-x")
    monkeypatch.setenv("EXA_API_KEY", "exa-x")
    # Los flags opt-in deben estar sin setear para probar el default. Otros tests
    # importan app.main, que carga agent/.env con load_dotenv; si .env define los
    # flags, contaminarian os.environ. Los removemos para que el test controle su
    # premisa independientemente del entorno.
    monkeypatch.delenv("RESEARCH_USE_TAVILY", raising=False)
    monkeypatch.delenv("RESEARCH_USE_EXA", raising=False)
    monkeypatch.setenv("RESEARCH_SEARCH_BUDGET_FILE", "budget-default-test.json")
    from app.services.research.search_provider import get_search_provider
    adapter = get_search_provider()
    assert adapter.web_providers == []


def test_get_search_provider_builds_providers_when_flags_on(monkeypatch, tmp_path):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-x")
    monkeypatch.setenv("EXA_API_KEY", "exa-x")
    monkeypatch.setenv("RESEARCH_USE_TAVILY", "true")
    monkeypatch.setenv("RESEARCH_USE_EXA", "true")
    monkeypatch.setenv("RESEARCH_SEARCH_BUDGET_FILE", str(tmp_path / "budget.json"))
    from app.services.research.search_provider import get_search_provider
    adapter = get_search_provider()
    names = [p.name for p in adapter.web_providers]
    assert names == ["tavily", "exa"]