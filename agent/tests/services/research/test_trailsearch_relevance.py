"""Relevance filtering of SearXNG results for quoted-subject queries (S1).

Niche research queries carry the niche as a quoted phrase. Generic engine
results that share no significant token with that subject (Canva/Slidesgo
template pages, Google homepages, unrelated shops) must not enter evidence.
Queries without a quoted subject are never filtered, so market_validation and
existing adapter behaviour are preserved.
"""
import asyncio as _asyncio
import json as _json

from app.services.research.trailsearch_adapter import TrailSearchAdapter as _TrailSearchAdapter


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


def _response(results):
    return _FakeResponse(200, _json.dumps(
        {"query": "q", "results": results, "unresponsive_engines": []}
    ))


def test_unquoted_query_keeps_every_result():
    """No quoted subject -> no relevance filter (PRESERVE existing behaviour)."""
    payload = _response([
        {"url": "https://ejemplo.com/a", "title": "Cualquier cosa", "content": "texto libre"},
        {"url": "https://otro.com/b", "title": "Otra cosa distinta", "content": "texto"},
    ])
    adapter = _adapter_with([payload])
    results = _asyncio.run(adapter.search("finanzas personales"))
    assert len(results) == 2


def test_quoted_subject_drops_unrelated_results():
    """Junk with no overlap with the quoted niche is dropped; overlap is kept."""
    query = ('"presupuestos y gestión de costos para cocineros caseros" '
             'competencia saturación cantidad de vendedores Argentina')
    payload = _response([
        {"url": "https://www.goofies.com.ar/", "title": "Goofies",
         "content": "Indumentaria masculina ropa urbana"},
        {"url": "https://www.canva.com/plantillas", "title": "Plantillas gratis",
         "content": "Diseño de plantillas"},
        {"url": "https://economipedia.com/definiciones/presupuestos.html",
         "title": "Presupuestos qué son y ejemplos",
         "content": "Los presupuestos permiten planificar gastos"},
    ])
    adapter = _adapter_with([payload])
    results = _asyncio.run(adapter.search(query))
    urls = [r["url"] for r in results]
    # Overlaps the quoted niche term "presupuestos" -> kept.
    assert "https://economipedia.com/definiciones/presupuestos.html" in urls
    # No overlap with the niche -> dropped.
    assert "https://www.goofies.com.ar/" not in urls
    assert "https://www.canva.com/plantillas" not in urls


def test_google_homepage_for_trends_query_is_dropped():
    """The 'Google Trends ...' query must not admit Google's own homepage."""
    query = ('Google Trends "plantillas de contenido digital para cocineros caseros" '
             'interés de búsqueda Argentina')
    payload = _response([
        {"url": "https://www.google.com/", "title": "Google", "content": "Buscador web"},
        {"url": "https://slidesgo.com/es/", "title": "Plantillas para PowerPoint y Google Slides",
         "content": "Descarga plantillas"},
    ])
    adapter = _adapter_with([payload])
    results = _asyncio.run(adapter.search(query))
    urls = [r["url"] for r in results]
    # "google" is not a niche term -> homepage dropped.
    assert "https://www.google.com/" not in urls
    # Overlaps the niche term "plantillas" -> kept.
    assert "https://slidesgo.com/es/" in urls


def test_all_results_filtered_yields_empty_not_junk():
    """When every result is unrelated, the query yields no evidence (honest)."""
    query = '"cocineros caseros" competencia saturación Argentina'
    payload = _response([
        {"url": "https://www.goofies.com.ar/", "title": "Goofies",
         "content": "Indumentaria masculina"},
    ])
    adapter = _adapter_with([payload])
    results = _asyncio.run(adapter.search(query))
    assert results == []