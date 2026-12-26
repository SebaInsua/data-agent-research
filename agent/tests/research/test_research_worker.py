import asyncio
from app.nodes.research.worker import research_worker


def test_worker_provider_resolves_env_set_after_import(monkeypatch, tmp_path):
    """El search provider se resuelve en el primer uso, no al importar.

    main.py carga agent/.env DESPUES de importar el grafo de research, que a su
    vez importa este worker. Si el provider se construye al importar, lee un
    entorno vacio y desactiva en silencio los flags opt-in de Tavily/Exa.
    Resolviendo en el primer uso, el entorno ya esta cargado. El getter respeta
    un _PROVIDER reemplazado (contrato que usan el resto de los tests).
    """
    from app.nodes.research import worker as worker_module

    monkeypatch.setattr(worker_module, "_PROVIDER", None)
    monkeypatch.setenv("RESEARCH_USE_TAVILY", "true")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")
    monkeypatch.setenv("RESEARCH_USE_EXA", "true")
    monkeypatch.setenv("EXA_API_KEY", "exa-test-key")
    monkeypatch.setenv("RESEARCH_SEARCH_BUDGET_FILE", str(tmp_path / "budget.json"))

    provider = worker_module._resolve_provider()
    names = [p.name for p in provider.web_providers]
    assert names == ["tavily", "exa"]


def test_worker_collects_provider_errors():
    """Test: Worker maneja errores del search provider."""
    
    class FakeProviderErrorProvider:
        async def search(self, query, max_results=5):
            return [{"url": "test", "title": "test"}]
    
    from app.nodes.research import worker as worker_module
    
    original_provider = worker_module._PROVIDER
    try:
        worker_module._PROVIDER = FakeProviderErrorProvider()
        
        result = asyncio.run(research_worker({
            "current_task": {"area": "demand", "queries": ["test"]},
            "market": None,
            "target_segment": None,
        }))
        
        print(f"Result: {result}")
    finally:
        worker_module._PROVIDER = original_provider


def test_worker_records_provider_unavailable_error():
    """Test: Worker registra error cuando el proveedor de búsqueda no está disponible."""
    from app.nodes.research import worker as worker_module
    from app.services.research.trailsearch_adapter import TrailSearchProviderError

    class UnavailableProvider:
        async def search(self, queries, max_results=5):
            raise TrailSearchProviderError(
                "SearXNG search failed after 3 attempts for query 'x'"
            )

    original_provider = worker_module._PROVIDER
    try:
        worker_module._PROVIDER = UnavailableProvider()
        result = asyncio.run(research_worker({
            "current_task": {"area": "demand", "queries": ["test"]},
            "market": None,
            "target_segment": None,
        }))
        assert result["errors"], "el worker deberia registrar un error del proveedor"
        assert result["evidence"] == [], "no deberia haber evidencias si el proveedor fallo"
    finally:
        worker_module._PROVIDER = original_provider


def test_worker_sets_geo_relevance_target_market(monkeypatch):
    """T3: worker sets geo_relevance='target_market' when geography is mentioned."""

    class MockProvider:
        async def search(self, queries, max_results=5):
            return [{
                "url": "https://ejemplo.com/articulo",
                "title": "Emprendedores en Argentina",
                "body": "Este articulo habla sobre emprendedores en Argentina y su mercado comercial digital.",
                "score": 1.0,
            }]

    from app.nodes.research import worker as worker_module
    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())

    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["emprendedores argentina"]},
        "geography": "Argentina",
        "market": None,
        "target_segment": None,
    }))

    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["geo_relevance"] == "target_market"


def test_worker_evidence_drives_geographic_score(monkeypatch):
    """T3 end-to-end: worker geo_relevance feeds evaluator geographic coverage."""
    from app.nodes.research.evaluator import evaluate_opportunity

    class MockProvider:
        async def search(self, queries, max_results=5):
            return [{
                "url": "https://ejemplo.com/articulo",
                "title": "Emprendedores en Argentina",
                "body": "Este articulo habla sobre emprendedores en Argentina y su mercado comercial digital.",
                "score": 1.0,
            }]

    from app.nodes.research import worker as worker_module
    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())

    worker_result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["emprendedores argentina"]},
        "geography": "Argentina",
        "market": None,
        "target_segment": None,
    }))

    # The evaluator only reports geographic coverage when the request
    # specifies a geography; pass the same one the worker searched against.
    eval_result = evaluate_opportunity({
        "evidence": worker_result["evidence"],
        "geography": "Argentina",
    })
    demand_score = next(s for s in eval_result["scores"] if s["criterion"] == "demanda")
    assert "Cobertura geográfica: 1/1" in demand_score["rationale"]


def test_worker_confidence_combines_score_and_market_relevance(monkeypatch):
    """T5: worker confidence combines community, SearXNG score and market/segment relevance."""

    class MockProvider:
        async def search(self, queries, max_results=5):
            return [
                # Community domain -> high (strongest signal, must hold)
                {"url": "https://reddit.com/r/ecommerce",
                 "title": "Experiencia vendiendo en ecommerce",
                 "body": "Comparto mi experiencia vendiendo productos de ecommerce en Argentina en reddit con la comunidad de emprendedores.",
                 "score": 0.8},
                # High score + market mentioned -> high
                {"url": "https://ejemplo.com/ventas-ecommerce",
                 "title": "Curso de ventas para ecommerce",
                 "body": "Curso completo de ventas enfocado en ecommerce con estrategias de mercado y segmentacion de publico objetivo en Argentina.",
                 "score": 1.0},
                # Medium score, no market mention -> medium
                {"url": "https://ejemplo.com/noticia",
                 "title": "Noticia general de negocios",
                 "body": "Noticia general sobre el panorama de negocios y economia en Argentina sin foco en un mercado o segmento especifico.",
                 "score": 0.5},
                # Low score, no market mention -> low
                {"url": "https://ejemplo.com/blog",
                 "title": "Blog generico",
                 "body": "Contenido muy generico que no tiene relacion con el mercado objetivo en Argentina ni con el segmento de publico.",
                 "score": 0.1},
            ]

    from app.nodes.research import worker as worker_module
    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())

    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["ventas ecommerce"]},
        "geography": "Argentina",
        "market": "ecommerce",
        "target_segment": None,
    }))

    by_url = {e["url"]: e["confidence"] for e in result["evidence"]}
    assert by_url["https://reddit.com/r/ecommerce"] == "high"
    assert by_url["https://ejemplo.com/ventas-ecommerce"] == "high"
    assert by_url["https://ejemplo.com/noticia"] == "medium"
    assert by_url["https://ejemplo.com/blog"] == "low"


def test_worker_evidence_carries_source_metadata_and_published_date(monkeypatch):
    """S1: evidence items pass through commercial metadata and published_date."""

    class MockProvider:
        async def search(self, queries, max_results=5):
            return [{
                "url": "https://example.gumroad.com/l/curso-notion",
                "title": "Curso de Notion",
                "body": "Curso de Notion por 25 dolares con 1200 sales y 85 reviews en la plataforma Gumroad.",
                "score": 0.9,
                "published_date": "2024-05-01",
                "commercial": {
                    "marketplace": "Gumroad",
                    "price": 25.0,
                    "currency": "$",
                    "sales_count": 1200,
                    "reviews_count": 85,
                },
            }]

    from app.nodes.research import worker as worker_module
    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())

    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["curso notion"]},
        "market": None,
        "target_segment": None,
    }))

    assert len(result["evidence"]) == 1
    evidence = result["evidence"][0]
    assert evidence["source_metadata"] == {
        "marketplace": "Gumroad",
        "price": 25.0,
        "currency": "$",
        "sales_count": 1200,
        "reviews_count": 85,
    }
    assert evidence["published_date"] == "2024-05-01"


def test_worker_evidence_source_metadata_none_when_commercial_absent(monkeypatch):
    """S1: when provider items have no 'commercial' key, source_metadata is None."""

    class MockProvider:
        async def search(self, queries, max_results=5):
            return [{
                "url": "https://ejemplo.com/articulo",
                "title": "Articulo generico",
                "body": "Contenido generico sin datos comerciales ni fecha de publicacion asociada.",
                "score": 0.5,
            }]

    from app.nodes.research import worker as worker_module
    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())

    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["test"]},
        "market": None,
        "target_segment": None,
    }))

    assert len(result["evidence"]) == 1
    evidence = result["evidence"][0]
    assert evidence["source_metadata"] is None
    assert evidence["published_date"] is None


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
