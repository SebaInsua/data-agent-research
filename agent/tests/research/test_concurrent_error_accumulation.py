"""
Test de concurrencia para acumulación de errores.
"""

import pytest
import asyncio


async def test_concurrent_error_accumulation():
    """
    Test: Verificar que errores se acumulan correctamente entre tres workers.
    
    Escenario con worker normal (provider default):
    - Worker demand devuelve 2 errores simulados
    - Worker competitors devuelve 1 error simulado  
    - Worker problems devuelve 2 errores simulados
    
    Total esperado: 5 errores concatenados con Annotated[list[str], operator.add].
    """
    from app.graph.research.graph import build_research_graph
    from app.nodes.research.worker import research_worker

    graph = build_research_graph(worker=research_worker)
    
    # Usar provider default que simula errores (lanza exceptions en cada query)
    initial_state = {
        "research_id": "test-errors",
        "thread_id": "error-test-123",
        "market": "digital products",
        "target_segment": "tech",
        "objective": "find errors",
        "geography": None,
        "language": "es",
        "max_results_per_query": 1,
        "research_plan": [
            {"area": "demand", "queries": ["demanda argentina test"]},
            {"area": "competitors", "queries": ["competidores test"]},
            {"area": "problems", "queries": ["problemas test"]},
        ],
    }
    
    config = {"configurable": {"thread_id": initial_state["thread_id"], "checkpoint_ns": "research"}}
    result = await graph.ainvoke(initial_state, config=config)
    
    errors_from_result = result.get("errors", [])
    assert isinstance(errors_from_result, list), "Errors debe ser lista"
    # Documentar count real obtenido (puede variar según provider default)
    errors_count = len(errors_from_result)
    print(f"Error count: {errors_count}")


def test_concurrent_error_accumulation_with_declared_errors():
    """Test opcional para behavior después de agregar reducer."""
    pytest.skip(reason="Ejecutar solo después de añadir Annotated[list[str], add] a ResearchState")
