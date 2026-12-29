"""S2 (research-wave-1 T1): search input quality.

1. Adapter SearXNG params: ``language``, ``time_range``, ``categories`` and
   ``engines`` are sent when provided; absent/None values are omitted so the
   request stays backward compatible. ``engines`` is never hardcoded here (it
   is driven by the container settings.yml).
2. Worker wiring: the worker passes ``language`` from state (default "es"),
   ``time_range="year"`` and ``categories="general"`` to providers that accept
   the options; two-argument providers keep working unchanged.
3. Language filter: an item whose title+observation share no token with the
   target language vocabulary is DOWN-RANKED to low confidence, never dropped
   (lesson R3-001). Unknown language never down-ranks.
4. Geo down-rank: when a geography is specified and ``geo_relevance`` is None,
   confidence is down-ranked to low (the item is kept).
"""
import asyncio
import json

from app.nodes.research import worker as worker_module
from app.services.research.trailsearch_adapter import TrailSearchAdapter


def _response(payload=None):
    class _Resp:
        status_code = 200
        text = payload or json.dumps({"results": []})

    return _Resp


def _results_payload():
    """A payload with one result so the options query succeeds and the
    F2b options-fallback never fires in these param-capture tests."""
    return json.dumps({"results": [
        {"url": "https://fb.test/page", "title": "Resultado de prueba",
         "content": "Contenido de prueba."},
    ]})


class _CapturingClient:
    def __init__(self, payload=None):
        self.payload = payload
        self.params = None

    async def get(self, url, params=None, timeout=None):
        self.params = params
        return _response(self.payload)


def _adapter(payload=None):
    adapter = TrailSearchAdapter(searxng_url="http://searxng.test")
    adapter.client = _CapturingClient(payload)
    return adapter


# --- 1. adapter params ------------------------------------------------------

def test_search_sends_language_time_range_categories_params():
    adapter = _adapter(_results_payload())
    asyncio.run(adapter.search(
        "q", language="es", time_range="year", categories="general",
    ))
    assert adapter.client.params == {
        "q": "q",
        "format": "json",
        "language": "es",
        "time_range": "year",
        "categories": "general",
    }


def test_search_omits_absent_options_backward_compatible():
    """PRESERVE: without options the request is exactly q + format=json."""
    adapter = _adapter()
    asyncio.run(adapter.search("q"))
    assert adapter.client.params == {"q": "q", "format": "json"}


def test_search_passes_engines_only_when_given():
    adapter = _adapter(_results_payload())
    asyncio.run(adapter.search("q", engines=["google", "duckduckgo"]))
    assert adapter.client.params.get("engines") == ["google", "duckduckgo"]

    adapter2 = _adapter()
    asyncio.run(adapter2.search("q"))
    assert "engines" not in (adapter2.client.params or {}), (
        "engines must not be hardcoded; it stays driven by settings.yml"
    )


# --- 2. worker wiring -------------------------------------------------------

def test_worker_passes_search_options_to_provider(monkeypatch):
    class RecordingProvider:
        def __init__(self):
            self.kwargs = None

        async def search(self, queries, max_results=5, language=None,
                         time_range=None, categories=None, engines=None):
            self.kwargs = {
                "language": language, "time_range": time_range,
                "categories": categories, "engines": engines,
            }
            return []

    provider = RecordingProvider()
    monkeypatch.setattr(worker_module, "_PROVIDER", provider)
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: ())

    asyncio.run(worker_module.research_worker({
        "current_task": {"area": "demand", "queries": ["q"]},
        "market": None, "target_segment": None,
    }))
    assert provider.kwargs == {
        "language": "es",        # default from research state
        "time_range": "year",
        "categories": "general",
        "engines": None,
    }

    provider2 = RecordingProvider()
    monkeypatch.setattr(worker_module, "_PROVIDER", provider2)
    asyncio.run(worker_module.research_worker({
        "current_task": {"area": "demand", "queries": ["q"]},
        "language": "en",
        "market": None, "target_segment": None,
    }))
    assert provider2.kwargs["language"] == "en"


def test_worker_keeps_two_arg_provider_contract(monkeypatch):
    """PRESERVE: providers/mocks with the old (query, max_results) signature
    keep working when the worker wires the new options."""

    class LegacyProvider:
        async def search(self, queries, max_results=5):
            return [{"url": "https://example.com/articulo",
                     "title": "Articulo de prueba",
                     "body": "Contenido de prueba con longitud suficiente para pasar el filtro."}]

    monkeypatch.setattr(worker_module, "_PROVIDER", LegacyProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: ())

    result = asyncio.run(worker_module.research_worker({
        "current_task": {"area": "demand", "queries": ["q"]},
        "market": None, "target_segment": None,
    }))
    assert len(result["evidence"]) == 1


# --- 3. language filter (down-rank, not drop) ------------------------------

def test_text_matches_language_pure_function():
    # English text under an es target shares no vocabulary -> mismatch.
    assert worker_module.text_matches_language(
        "Best top guides for making money online with reviews", "es") is False
    # Spanish text matches.
    assert worker_module.text_matches_language(
        "Plantillas de Notion para freelancers en Argentina", "es") is True
    # Unknown or absent language never down-ranks anything.
    assert worker_module.text_matches_language(
        "Best top guides for making money", "xx") is True
    assert worker_module.text_matches_language(
        "Best top guides for making money", None) is True


def test_language_mismatch_item_down_ranked_not_dropped(monkeypatch):
    class MockProvider:
        async def search(self, queries, max_results=5):
            return [
                # English contamination under an es target: kept, low confidence.
                {"url": "https://example.com/best-courses",
                 "title": "Best online courses for beginners",
                 "body": ("This guide lists the best online courses for beginners "
                          "with reviews and prices from several providers this year."),
                 "score": 1.0},
                # Spanish item under the same target: confidence untouched.
                {"url": "https://ejemplo.com/curso-es",
                 "title": "Curso de ventas para ecommerce",
                 "body": ("Curso completo de ventas enfocado en ecommerce con "
                          "estrategias de mercado para el publico objetivo."),
                 "score": 0.5},
            ]

    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: ())

    result = asyncio.run(worker_module.research_worker({
        "current_task": {"area": "demand", "queries": ["q"]},
        "market": None, "target_segment": None,
        # no geography: the geo rule stays inactive for both items
    }))

    by_url = {e["url"]: e["confidence"] for e in result["evidence"]}
    assert len(result["evidence"]) == 2, "items must never be dropped (R3-001)"
    assert by_url["https://example.com/best-courses"] == "low"
    assert by_url["https://ejemplo.com/curso-es"] != "low"


# --- 4. geo down-rank -------------------------------------------------------

def test_geo_none_item_down_ranked_when_geography_specified(monkeypatch):
    class MockProvider:
        async def search(self, queries, max_results=5):
            return [{
                "url": "https://example.com/sin-geo",
                "title": "Plantillas de Notion",
                "body": ("Pack de plantillas de Notion para organizacion personal "
                         "y ventas de contenido digital sin mencion geografica."),
                "score": 1.0,
            }]

    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: ())

    result = asyncio.run(worker_module.research_worker({
        "current_task": {"area": "demand", "queries": ["q"]},
        "geography": "Argentina",
        "market": "plantillas", "target_segment": None,
    }))

    assert len(result["evidence"]) == 1, "geo mismatch down-ranks, never drops"
    evidence = result["evidence"][0]
    assert evidence["geo_relevance"] is None  # computation itself stays intact
    assert evidence["confidence"] == "low"


def test_geo_down_rank_inactive_without_geography(monkeypatch):
    """PRESERVE: without a geography the old confidence mapping is unchanged."""

    class MockProvider:
        async def search(self, queries, max_results=5):
            return [{
                "url": "https://example.com/sin-geo",
                "title": "Plantillas de Notion",
                "body": ("Pack de plantillas de Notion para organizacion personal "
                         "y ventas de contenido digital sin mencion geografica."),
                "score": 1.0,
            }]

    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: ())

    result = asyncio.run(worker_module.research_worker({
        "current_task": {"area": "demand", "queries": ["q"]},
        "geography": None,
        "market": "plantillas", "target_segment": None,
    }))

    assert result["evidence"][0]["confidence"] == "high"