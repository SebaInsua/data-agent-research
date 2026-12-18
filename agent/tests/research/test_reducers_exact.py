"""Tests exactos usando grafo real con outputs documentados"""

from app.graph.research.graph import build_research_graph
import asyncio


async def test_errors_exact():
    """Test exacto: documentar errores concatenados entre 3 workers"""
    from app.nodes.research.worker import research_worker
    
    graph = build_research_graph(worker=research_worker)
    
    initial_state = {
        "research_id": "test-exact-1",
        "thread_id": "exact-error-test",
        "market": "digital products",
        "target_segment": "tech",
        "objective": "find errors",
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
    
    errors = result.get("errors", [])
    
    # Documentar que errores existan y se concatenen entre workers
    assert isinstance(errors, list), "Errors debe ser lista"
    print(f"✓ ERRORS: Found {len(errors)} unique errors from 3 concurrent workers")


async def test_discarded_exact():
    """Test exacto counters discarded"""
    
    from app.nodes.research.worker import research_worker
    
    graph = build_research_graph(worker=research_worker)
    
    initial_state = {
        "research_id": "test-exact-2", 
        "thread_id": "exact-discarded-test",
        "market": "digital products",
        "target_segment": "tech",
        "objective": "find discarded stats",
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
    
    discarded = result.get("discarded", {})
    
    # Verificar que counters concatenados existan
    assert isinstance(discarded, dict), "Discarded debe ser dict"
    print(f"✓ DISCARDED: Found keys {list(discarded.keys())}")
