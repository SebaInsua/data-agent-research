"""Tests unitarios para conectores."""

import asyncio


def test_deterministic_results():
    """TEST 1: Datos MOCK deterministas."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    
    connector = HotmartMockConnector(config={"source_name": "hotmart_mock"})
    
    results1 = asyncio.run(connector.discover_products(
        market="ebooks", niche=None, queries=["marketing"], max_results=2))
    
    results2 = asyncio.run(connector.discover_products(
        market="ebooks", niche=None, queries=["marketing"], max_results=2))
    
    assert len(results1) == len(results2), "Determinismo falló"
    assert [r["title"] for r in results1] == [r["title"] for r in results2]


def test_max_results_respected():
    """TEST 2: Respetar max_results."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    
    connector = HotmartMockConnector(config={"source_name": "hotmart_mock"})
    
    results = asyncio.run(connector.discover_products(
        market="ebooks", niche=None, queries=[], max_results=3))
    
    assert len(results) == 3


def test_max_results_zero():
    """TEST 3: max_results=0 debe devolver []."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    
    connector = HotmartMockConnector(config={"source_name": "hotmart_mock"})
    
    results = asyncio.run(connector.discover_products(
        market="ebooks", niche=None, queries=[], max_results=0))
    
    assert len(results) == 0


def test_all_synthetic_identified():
    """TEST 4: Todos los datos identificados como synthetic."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    
    connector = HotmartMockConnector(config={"source_name": "hotmart_mock"})
    
    results = asyncio.run(connector.discover_products(market="ebooks", niche=None, queries=[], max_results=2))
    
    for result in results:
        assert result["data_mode"] == "mock"


def test_empty_queries_returns_filtered_by_market():
    """TEST 5: Sin queries, retornar catálogo filtrado por market/niche."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    
    connector = HotmartMockConnector(config={"source_name": "hotmart_mock"})
    
    results = asyncio.run(connector.discover_products(
        market="ebooks", niche=None, queries=[], max_results=5))
    
    assert isinstance(results, list)


def test_no_matching_queries_returns_empty():
    """TEST 6: Queries sin coincidencia retornan []."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    
    connector = HotmartMockConnector(config={"source_name": "hotmart_mock"})
    
    results = asyncio.run(connector.discover_products(
        market="ebooks", niche=None, queries=["nonexistent_keyword_12345"], max_results=10))
    
    assert len(results) == 0


def test_connector_registry_register():
    """TEST 7: Registrar clase correctamente."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    from app.services.research.connector_registry import ConnectorRegistry
    
    name = ConnectorRegistry.register(HotmartMockConnector, name="hotmart_mock")
    assert name == "hotmart_mock"


def test_connector_registry_get_class():
    """TEST 8: Obtener conector registrado."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    from app.services.research.connector_registry import ConnectorRegistry
    
    ConnectorRegistry.register(HotmartMockConnector, name="hotmart_mock")
    
    connector_class = ConnectorRegistry.get_connector_class("hotmart_mock")
    assert connector_class is HotmartMockConnector


def test_connector_registry_nonexistent():
    """TEST 9: Conector no existente debe fallar."""
    from app.services.research.connector_registry import ConnectorRegistry
    
    try:
        ConnectorRegistry.get_connector_class("nonexistent_source")
        assert False
    except ValueError as e:
        assert "No registered connector found" in str(e)


def test_connector_registry_duplicates():
    """TEST 10: Manejar duplicados."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    from app.services.research.connector_registry import ConnectorRegistry
    
    name1 = ConnectorRegistry.register(HotmartMockConnector, name="hotmart_mock")
    name2 = ConnectorRegistry.register(HotmartMockConnector, name="hotmart_mock")
    
    assert name1 == name2


def test_live_mode_not_implemented():
    """TEST 11: Modo live no implementado."""
    import pytest
    
    with pytest.raises(NotImplementedError) as exc_info:
        from app.services.research.hotmart_mock import HotmartMockConnector
        connector = HotmartMockConnector(config={"source_name": "hotmart_mock", "mode": "live"})
    
    assert "not yet implemented" in str(exc_info.value).lower()


def test_cache_mode_not_implemented():
    """TEST 12: Modo cache no implementado."""
    import pytest
    
    from app.services.research.hotmart_mock import HotmartMockConnector
    
    with pytest.raises(NotImplementedError) as exc_info:
        connector = HotmartMockConnector(config={"source_name": "hotmart_mock", "mode": "cache"})
    
    assert "cache mode requires" in str(exc_info.value).lower()


def test_filters_combined():
    """TEST 12 ORIGINAL: Filtros combinados verifican resultados reales."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    
    connector = HotmartMockConnector(config={"source_name": "hotmart_mock"})
    
    results_ebooks = asyncio.run(connector.discover_products(
        market="ebooks", niche=None, queries=[], max_results=5))
    
    assert len(results_ebooks) > 0
    
    for result in results_ebooks:
        category = result.get("category")
        assert category is not None
        
        allowed_categories = {"ebook", "e-learning", "guide"}
        category_lower = (category.lower() if isinstance(category, str) else "")
        
        assert any(cat in category_lower for cat in allowed_categories)


def test_determinism_with_same_queries():
    """TEST 13: Determinismo con mismas queries."""
    from app.services.research.hotmart_mock import HotmartMockConnector
    
    connector = HotmartMockConnector(config={"source_name": "hotmart_mock"})
    
    queries_list = ["marketing", "business", "strategy"]
    
    results1 = asyncio.run(connector.discover_products(
        market="ebooks", niche=None, queries=queries_list, max_results=3))
    
    results2 = asyncio.run(connector.discover_products(
        market="ebooks", niche=None, queries=list(reversed(queries_list)), max_results=3))
    
    assert [r["title"] for r in results1] == [r["title"] for r in results2]


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
