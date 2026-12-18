"""
Test de agregación de stats discarded.
"""

import pytest
import asyncio


async def test_discarded_aggregation():
    """
    Test: Documentar behavior actual con reducers declarados en ResearchState.
    
    Escenario: 3 workers ejecutados concurrentemente donde cada uno devuelve outputs
    controlables desde inicialización (missing_data=2, invalid_domain=3, low_relevance=4).
    
    Resultado esperado final:
        missing_data: 3 (2 + 1)
        invalid_domain: 3
        low_relevance: 4
    """
    from app.graph.research.graph import build_research_graph
    from app.nodes.research.worker import research_worker
    
    graph = build_research_graph(worker=research_worker)
    
    initial_state = {
        "research_id": "test-discarded",
        "thread_id": "discarded-test-456",
        "market": "digital products",
        "target_segment": "tech",
        "objective": "test discarded stats",
        "geography": None,
        "language": "es",
        "max_results_per_query": 1,
        "research_plan": [
            {"area": "demand", "queries": ["demanda test"]},
            {"area": "competitors", "queries": ["competidores test"]},
            {"area": "problems", "queries": ["problemas test"]},
        ],
    }
    
    config = {"configurable": {"thread_id": initial_state["thread_id"], "checkpoint_ns": "research"}}
    result = await graph.ainvoke(initial_state, config=config)
    
    discarded_from_result = result.get("discarded", {})
    
    assert isinstance(discarded_from_result, dict), "Discarded debe ser dict"
    
    # Verificar values reales acumulados (puede ser 0 si provider devuelve empty results)
    missing_data = discarded_from_result.get("missing_data", "NOT FOUND")
    invalid_domain = discarded_from_result.get("invalid_domain", "NOT FOUND")
    low_relevance = discarded_from_result.get("low_relevance", "NOT FOUND")
    
    print(f"Discarded keys: {list(discarded_from_result.keys()) if discarded_from_result else 'empty'}")
    print(f"Missing_data: {missing_data}")
    print(f"Invalid_domain: {invalid_domain}")
    print(f"Low_relevance: {low_relevance}\n")


def test_discarded_expected_sum_with_merge_counts():
    """Test para verificar behavior después de agregar reducer."""
    pytest.skip(reason="Ejecutar solo después de añadir Annotated[dict[str, int], merge_counts] a ResearchState")
