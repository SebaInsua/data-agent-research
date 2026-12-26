import asyncio
import pytest
from app.services.research.search_provider import ProviderError
"""Tests de integración para endpoint POST /research/run con FakeSearchProvider."""

from fastapi.testclient import TestClient
from app.api.routes.research import router
from app.graph.research.graph import build_research_graph


class FakeSearchProvider:
    """Fake search provider que devuelve resultados deterministas sin llamadas a Internet."""
    
    def __init__(self):
        self._call_count = 0
    
    async def search(self, queries, max_results=5):
        """Devuelve resultados mock para testing sin llamadas externas.
        
        Determinista: mismos inputs siempre producen mismos outputs.
        No utiliza random ni genera errores aleatorios.
        """
        results = []
        for i, query in enumerate(queries):
            result = {
                "url": f"https://mock-source-{i}.com/page{i}",
                "title": f"Mock result for: {query[:30]}...",
                "body": f"This is a mock observation about {query} that is sufficiently long to pass the filtering threshold and simulate realistic search results from various sources.",
                "score": float(i) + 0.5,  # Score determinista basado en índice
            }
            results.append(result)
        
        return results


async def create_research_graph_with_mock():
    """Crea grafo con fake provider para testing de integración."""
    graph = build_research_graph(worker=None)
    
    from app.nodes.research import worker as worker_module
    
    original_provider = getattr(worker_module, "_PROVIDER", None)
    worker_module._PROVIDER = FakeSearchProvider()
    
    return graph, original_provider


async def restore_original_provider(graph, original_provider):
    """Restaura provider original después de tests."""
    from app.nodes.research import worker as worker_module
    
    if original_provider is not None:
        worker_module._PROVIDER = original_provider


def test_post_research_run_success(client):
    """Test exitoso del endpoint POST /research/run con datos validos."""
    request_data = {
        "research_id": "test-integration-001",
        "thread_id": "integration-thread-1",
        "market": "digital products",
        "target_segment": "tech startups",
        "objective": "Find digital product opportunities in tech sector",
        "geography": None,
        "language": "es",
        "max_results_per_query": 2,
        "research_plan": [
            {"area": "demand", "queries": ["digital products demand"]},
            {"area": "competitors", "queries": ["main competitors"]},
            {"area": "problems", "queries": ["market problems"]},
        ],
    }
    
    response = client.post("/research/run", json=request_data, timeout=30.0)
    
    assert response.status_code == 200, f"Expected HTTP 200, got {response.status_code}"
    
    data = response.json()
    response_data = data
    
    assert response_data.get("research_id") == request_data["research_id"]
    assert response_data.get("thread_id") == request_data["thread_id"]
    
    valid_statuses = ["completed", "completed_with_warnings", "insufficient_evidence"]
    assert response_data["status"] in valid_statuses
    
    report = response_data.get("report", {})
    assert isinstance(report, dict)
    assert "evidence_count" in report
    assert "scores" in report
    
    evidence = report.get("evidence", [])
    assert isinstance(evidence, list)
    
    print(f"✓ POST /research/run exitoso: status={response_data['status']}, "
          f"evidence_count={report.get('evidence_count', 0)}")


def test_post_research_run_unavailable_graph(client):
    """Test que el endpoint devuelve HTTP 503 cuando grafo no está disponible.
    
    Simula grafo no disponible configurando research_graph = None en app.state.
    No modifica el provider ni el worker, solo el estado del grafo."""
    from fastapi import FastAPI
    
    # Crear cliente con grafo reseteado para este test
    app_no_graph = FastAPI()
    app_no_graph.include_router(router, prefix="/research")
    app_no_graph.state.research_graph = None  # Grafo no disponible
    client_no_graph = TestClient(app_no_graph)
    
    try:
        request_data = {
            "research_id": "test-graph-unavailable-001",
            "thread_id": "graph-unavailable-thread",
            "market": "testing graph unavailable",
            "target_segment": "test segment",
            "objective": "Test endpoint with unavailable graph",
            "max_results_per_query": 1,
            "research_plan": [
                {"area": "problems", "queries": ["test"]},
            ],
        }
        
        response = client_no_graph.post("/research/run", json=request_data, timeout=30.0)
        
        # Verificar HTTP 503
        assert response.status_code == 503, f"Expected HTTP 503 when graph is None, got {response.status_code}: {response.text}"
        
        data = response.json()
        detail = data.get("detail", "")
        
        # Verificar mensaje de error coherente
        assert "no disponible" in detail.lower() or "unavailable" in detail.lower(), f"Error message unexpected: {data}"
        
        print(f"✓ Endpoint devuelve HTTP 503 cuando grafo no disponible (detail: {detail})")
    finally:
        client_no_graph.close()


def test_fake_search_provider_deterministic():
    """Test que verifica determinismo de FakeSearchProvider.
    
    Ejecuta dos veces la misma query y verifica que resultados son idénticos.
    Esto asegura que los tests no sean afectados por random()."""
    from app.nodes.research import worker as worker_module
    
    # Guardar original temporalmente para test de determinismo
    original_provider = getattr(worker_module, "_PROVIDER", None)
    fake_provider_instance = FakeSearchProvider()
    worker_module._PROVIDER = fake_provider_instance
    
    try:
        queries = ["test query for determinism"]
        
        # Primera ejecución
        results1 = asyncio.run(fake_provider_instance.search(queries, max_results=2))
        
        # Segunda ejecución con las mismas inputs
        results2 = asyncio.run(fake_provider_instance.search(queries, max_results=2))
        
        # Verificar que resultados son idénticos
        assert len(results1) == len(results2), f"Different result counts: {len(results1)} vs {len(results2)}"
        
        for i in range(len(results1)):
            r1 = results1[i]
            r2 = results2[i]
            assert r1["url"] == r2["url"], f"URL mismatch at index {i}: {r1['url']} vs {r2['url']}"
            assert r1["title"] == r2["title"], f"Title mismatch at index {i}"
            assert r1["body"] == r2["body"], f"Body mismatch at index {i}"
            # Scores deben ser fijos (deterministas)
            expected_score = float(i) + 0.5
            assert r1["score"] == expected_score and r2["score"] == expected_score, \
                f"Score should be {expected_score}, got {r1['score']} vs {r2['score']}"
        
        print("✓ FakeSearchProvider es determinista: mismos inputs producen mismos outputs")
    finally:
        if original_provider is not None:
            worker_module._PROVIDER = original_provider
        # Si original_provider era None, el módulo no tenía _PROVIDER definido inicialmente.
        # No restauramos nada adicional porque el estado inicial del sistema ya era None.


def test_post_research_run_with_producer_errors(client):
    """Test que el endpoint captura y reporta errores del provider."""
    
    class FailingProvider:
        async def search(self, queries, max_results=5):
            raise ProviderError("Forced error for testing")
    
    from app.nodes.research import worker as worker_module
    
    original_provider = getattr(worker_module, "_PROVIDER", None)
    failing_provider = FailingProvider()
    worker_module._PROVIDER = failing_provider
    
    try:
        request_data = {
            "research_id": "test-errors-001",
            "thread_id": "error-handling-thread",
            "market": "error testing",
            "target_segment": "errors",
            "objective": "Test error handling",
            "max_results_per_query": 1,
            "research_plan": [
                {"area": "problems", "queries": ["test errors"]},
            ],
        }
        
        response = client.post("/research/run", json=request_data, timeout=30.0)
        
        assert response.status_code == 200, f"Endpoint debe manejar errores internamente con 200"
        
        data = response.json()
        response_data = data
        
        errors = response_data.get("errors", [])
        assert isinstance(errors, list), "errors debe ser lista de strings"
        assert len(errors) >= 1, f"Debería haber al menos 1 error string: {errors[:2]}"
        
        print(f"✓ Endpoint maneja errores del provider correctamente (errors: {len(errors)})")
    
    finally:
        worker_module._PROVIDER = original_provider


@pytest.fixture(scope="module")
def client():
    """Crea TestClient con grafo que usa FakeSearchProvider."""
    from fastapi import FastAPI
    
    app = FastAPI()
    app.include_router(router, prefix="/research")
    
    graph, original_provider = asyncio.run(create_research_graph_with_mock())
    app.state.research_graph = graph
    
    async def lifespan(app):
        try:
            await restore_original_provider(graph, original_provider)
        except Exception:
            pass
    
    app.router.lifespan_context = lifespan
    
    return TestClient(app)


def test_legacy_run_fresh_thread_per_call():
    """S1 (research-wave-7): el legacy /research/run no tiene idempotency
    key; un thread_id fijo en el payload hacía que PostgresSaver acumulara
    estado entre ejecuciones (evidencia 91->125->156; facts junk del
    checkpoint de la ronda 1 re-mezclados en cada ronda posterior). Cada
    llamada debe recibir un hilo de checkpoint fresco, mientras la respuesta
    sigue devolviendo el thread_id original para correlación."""
    from fastapi import FastAPI

    configs = []

    class RecordingGraph:
        async def ainvoke(self, payload, config=None):
            configs.append(config)
            return {"status": "completed", "report": None, "errors": []}

    app = FastAPI()
    app.include_router(router, prefix="/research")
    app.state.research_graph = RecordingGraph()
    client = TestClient(app)

    body = {
        "research_id": "wave7-thread",
        "thread_id": "wave7-thread",
        "market": "plantillas de notion para productividad",
        "target_segment": "estudiantes",
        "objective": "validar demanda",
        "language": "es",
        "max_results_per_query": 5,
        "use_data_connectors": True,
        "research_type": "market_validation",
    }
    for _ in range(2):
        response = client.post("/research/run", json=body)
        assert response.status_code == 200

    assert len(configs) == 2
    threads = [c["configurable"]["thread_id"] for c in configs]
    assert threads[0] != threads[1], "hilo de checkpoint repetido entre llamadas"
    assert all(c["configurable"]["checkpoint_ns"] == "research" for c in configs)


if __name__ == "__main__":
    print("Running integration tests for POST /research/run")
    client_instance = None
    try:
        graph, original_provider = asyncio.run(create_research_graph_with_mock())
        
        app = FastAPI()
        app.include_router(router, prefix="/research")
        app.state.research_graph = graph
        
        async def lifespan(app):
            try:
                await restore_original_provider(graph, original_provider)
            except Exception:
                pass
        
        app.router.lifespan_context = lifespan
        client_instance = TestClient(app)
        
        print("\n1️⃣  Test exitoso:")
        test_post_research_run_success(client_instance)
        
        print("\n2️⃣  Test grafo no disponible (manual):")
        test_post_research_run_unavailable_graph(client_instance)
        
        print("\n3️⃣  Test con provider fallible:")
        test_post_research_run_with_producer_errors(client_instance)
        
        print("\n✅ ALL INTEGRATION TESTS PASSED")
    
    finally:
        if client_instance:
            client_instance.close()
