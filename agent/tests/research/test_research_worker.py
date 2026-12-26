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


def test_worker_flag_commercial_connectors_enabled():
    """Test: Flag para conectores comerciales habilitados - debe fallar por market=None"""
    
    class FakeProvider2:
        async def search(self, query, max_results=5):
            return [{"url": "test", "title": "test"}]
    
    from app.nodes.research import worker as worker_module
    
    original_provider = worker_module._PROVIDER
    try:
        worker_module._PROVIDER = FakeProvider2()
        
        # Con use_commercial_connectors=True y market=None, debe fallar por ValueError
        result = asyncio.run(research_worker({
            "current_task": {"area": "demand", "queries": ["test"]},
            "market": None,
            "use_commercial_connectors": True,
            "target_segment": None,
        }))
        
        # Si llega aquí sin error, es incorrecto porque el conector requiere market
        raise AssertionError("Expected ValueError for missing market when use_commercial_connectors=True")
    except (ValueError, TypeError) as e:
        # Debería ser ValueError de validación o TypeError si hay problema del conector
        assert "market" in str(e).lower()


def test_worker_market_missing():
    """Test: Falla cuando market es None."""
    
    class FakeProvider4:
        async def search(self, query, max_results=5):
            return [{"url": "test", "title": "test"}]
    
    from app.nodes.research import worker as worker_module
    
    original_provider = worker_module._PROVIDER
    try:
        worker_module._PROVIDER = FakeProvider4()
        
        result = asyncio.run(research_worker({
            "current_task": {"area": "demand", "queries": ["test"]},
            "use_commercial_connectors": True,
            "market": None,
            "target_segment": None,
        }))
        
        assert False, f"Expected ValueError for missing market but got result: {result}"
    except (ValueError, TypeError) as e:
        assert "market" in str(e).lower()


def test_integration_worker_with_hotmart_mock(monkeypatch):
    """
    TEST INTEGRACIÓN: Worker con HotmartMockConnector
    
    Verifica:
    1. use_commercial_connectors=True activa el conector Hotmart
    2. market="ebooks" filtra catálogo correctamente  
    3. queries=["cursos"] coincide con "Cursos de Reposteria Online"
    4. Modo MOCK (no consume créditos)
    5. Evidencias HotMart incluyen data_mode="mock", source_metadata.is_synthetic=True
    6. URL determinista con product_id=1
    7. Respeta contrato ResearchEvidence
    8. Se conservan evidencias del provider principal + se agregan las de Hotmart
    """
    
    from app.nodes.research import worker as worker_module
    
    # Mock provider que devuelve 1 resultado para probar coexistencia
    class MockProvider:
        async def search(self, queries, max_results=5):
            return [{"url": "mock://search.com/result", 
                     "title": "Mock Search Result", 
                     "body": "x" * 60}]
    
    # Monkeypatch: reemplazar _PROVIDER (NO restaurar manualmente)
    monkeypatch.setattr(worker_module, "_PROVIDER", MockProvider())
    
    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["cursos"]},
        "market": "ebooks",
        "target_segment": None,
        "use_commercial_connectors": True,
        "max_results_per_query": 5,
    }))
    
    # Validar estructura base
    assert isinstance(result, dict)
    assert "evidence" in result
    assert "errors" in result
    
    evidence_list = result["evidence"]
    assert isinstance(evidence_list, list)
    
    # Separar evidencias por fuente (Hotmart vs Mock provider)
    hotmart_evidence = [ev for ev in evidence_list 
                        if "hotmart" in str(ev.get("source", "")).lower() or
                           ev.get("data_mode") == "mock"]
    
    mock_provider_evidence = [ev for ev in evidence_list 
                              if ev.get("url", "").startswith("mock://search.com")]
    
    # Debería haber evidencias del provider principal (1) + hotmart (al menos 1 si coinciden queries)
    print(f"Total evidence: {len(evidence_list)}")
    print(f"Mock provider evidence: {len(mock_provider_evidence)}")
    print(f"Hotmart evidence: {len(hotmart_evidence)}")
    
    # Si queries=["cursos"] no coinciden, solo mock evidence debería estar
    # Pero como "Cursos de Reposteria Online" contiene "cursos", debe haber hotmart también
    assert len(hotmart_evidence) > 0, (
        "No se encontraron evidencias de HotMart - las queries ['cursos'] no coincidieron con el catálogo."
    )
    
    # Validar atributos específicos en evidencias HotMart
    for ev in hotmart_evidence:
        # data_mode debe ser "mock"
        assert ev.get("data_mode") == "mock", (
            f"data_mode incorrecto: {ev.get('data_mode')!r} (debe ser 'mock')"
        )
        
        # source_type puede ser "mock" o "hotmart_mock" (ambos son válidos)
        assert ev.get("source_type") in ["mock", "hotmart_mock"], (
            f"source_type incorrecto: {ev.get('source_type')!r} (debe ser 'mock' o 'hotmart_mock')"
        )
        
        # source_metadata.is_synthetic debe ser True
        source_meta = ev.get("source_metadata", {}) or {}
        assert source_meta.get("is_synthetic") is True, (
            f"source_metadata.is_synthetic incorrecto: {source_meta.get('is_synthetic')!r} (debe ser True)"
        )
        
        # URL determinista con product_id (ej: product-1)
        url = ev.get("url", "") or ""
        assert "product-1" in url.lower(), (
            f"URL no contiene 'product-1': {url!r}"
        )
    
    print(f"Test_integration_worker_with_hotmart_mock PASADO")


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
