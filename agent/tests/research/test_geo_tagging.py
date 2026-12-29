"""S3 (odd/tasks/research-followups.md): geo-tagged connector evidence.

``geo_relevance`` only existed on the SearXNG search path, so connector
evidence carried no geographic tag and the evaluator's coverage stayed 0/N.
The worker stamps ``geo_relevance`` on connector items at the same W-1
tagging site that stamps ``search_query``/``niche_id``, using the existing
``_is_geo_relevant`` matcher (accent-stripped, word-boundary) with the
regional variants, and mirrors the SearXNG value shape exactly:
``"target_market"`` when relevant, ``None`` otherwise.
"""
import asyncio

from app.nodes.research import worker as worker_module
from app.nodes.research.worker import research_worker


class EmptySearchProvider:
    """No SearXNG results: isolates the connector tagging path."""

    async def search(self, queries, max_results=5):
        return []


class FakeConnector:
    """Deterministic connector double returning pre-built evidence items."""

    name = "fake"

    def __init__(self, items):
        self._items = items

    def collect(self, area, market=None, target_segment=None,
                geography=None, language=None, evidence=None):
        return list(self._items)


def _connector_item(url, title, observation, **extra):
    item = {
        "area": "demand",
        "source": url,
        "url": url,
        "title": title,
        "observation": observation,
        "confidence": "medium",
        "evidence_type": "connector",
        "source_type": "connector",
        "data_mode": None,
        "source_metadata": None,
    }
    item.update(extra)
    return item


def _run_worker(monkeypatch, geography, connector_items, search_results=None):
    class SearchProvider(EmptySearchProvider):
        async def search(self, queries, max_results=5):
            return search_results or []

    monkeypatch.setattr(worker_module, "_PROVIDER", SearchProvider())
    monkeypatch.setattr(
        worker_module, "_connector_providers",
        lambda: (FakeConnector(connector_items),),
    )
    return asyncio.run(research_worker({
        "current_task": {
            "area": "demand",
            "queries": ["plantillas digitales"],
            "niche": "plantillas",
        },
        "geography": geography,
        "market": None,
        "target_segment": None,
        "use_data_connectors": True,
    }))


def test_connector_geo_relevant_item_is_stamped_target_market(monkeypatch):
    """Latam-relevant connector title -> geo_relevance='target_market'.

    Accent-stripping applies to both sides: the accented geography
    'Latinoamérica' matches the unaccented title text.
    """
    items = [_connector_item(
        "https://example.com/plantillas-latam",
        "Plantillas de contenido digital para emprendedores en Latinoamerica",
        "Paquete de plantillas digitales para creadores de la region.",
    )]
    result = _run_worker(monkeypatch, "Latinoamérica", items)
    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["geo_relevance"] == "target_market"


def test_connector_regional_variant_is_stamped_target_market(monkeypatch):
    """A regional variant (country of the region) counts as geo-relevant."""
    items = [_connector_item(
        "https://example.com/curso-mexico",
        "Curso de marketing digital para México",
        "Curso enfocado en el mercado de México y sus creadores digitales.",
    )]
    result = _run_worker(monkeypatch, "Latinoamérica", items)
    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["geo_relevance"] == "target_market"


def test_connector_irrelevant_item_is_stamped_none(monkeypatch):
    """Non-relevant connector item keeps the key with value None (additive)."""
    items = [_connector_item(
        "https://example.com/global",
        "Marketing digital global",
        "Estrategias de marketing digital para audiencias de todo el mundo.",
    )]
    result = _run_worker(monkeypatch, "Latinoamérica", items)
    assert len(result["evidence"]) == 1
    evidence = result["evidence"][0]
    assert "geo_relevance" in evidence
    assert evidence["geo_relevance"] is None


def test_connector_word_boundary_does_not_match_substrings(monkeypatch):
    """Word-boundary matching: 'MexicoCity' contains 'mexico' but is not it."""
    items = [_connector_item(
        "https://example.com/mexicocity",
        "Guia de MexicoCity para visitantes",
        "Informacion turistica de MexicoCity sin foco en mercado regional.",
    )]
    result = _run_worker(monkeypatch, "Latinoamérica", items)
    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["geo_relevance"] is None


def test_connector_no_geography_stamps_none(monkeypatch):
    """Without a geography the key is present with value None (never tagged)."""
    items = [_connector_item(
        "https://example.com/plantillas",
        "Plantillas de contenido digital",
        "Paquete de plantillas digitales para creadores de contenido.",
    )]
    result = _run_worker(monkeypatch, None, items)
    assert len(result["evidence"]) == 1
    evidence = result["evidence"][0]
    assert "geo_relevance" in evidence
    assert evidence["geo_relevance"] is None


def test_connector_degraded_note_is_stamped_none(monkeypatch):
    """Degraded notes pass through the same tagging site and carry the key."""
    items = [_connector_item(
        "",
        "fake: unavailable",
        "fake: source unavailable (Timeout); no real data was collected.",
        data_mode="degraded",
    )]
    result = _run_worker(monkeypatch, "Latinoamérica", items)
    assert len(result["evidence"]) == 1
    evidence = result["evidence"][0]
    assert "geo_relevance" in evidence
    assert evidence["geo_relevance"] is None


def test_searxng_path_stamping_is_not_doubled_or_overwritten(monkeypatch):
    """The SearXNG path stamps its own geo_relevance; the connector loop must
    not touch search-path evidence (no double-stamp, no overwrite)."""
    search_item = {
        "url": "https://search.example/articulo",
        "title": "Emprendedores en Argentina",
        "body": "Este articulo habla sobre emprendedores en Argentina y su mercado comercial digital.",
        "score": 1.0,
    }
    connector_item = _connector_item(
        "https://connector.example/listado",
        "Listado de productos en Brasil",
        "Listado de productos digitales con vendedores de Brasil.",
    )
    result = _run_worker(
        monkeypatch, "Latinoamérica",
        [connector_item],
        search_results=[search_item],
    )
    by_url = {e["url"]: e for e in result["evidence"]}
    assert set(by_url) == {"https://search.example/articulo",
                           "https://connector.example/listado"}
    # Both paths stamp the same value shape.
    assert by_url["https://search.example/articulo"]["geo_relevance"] == "target_market"
    assert by_url["https://connector.example/listado"]["geo_relevance"] == "target_market"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])