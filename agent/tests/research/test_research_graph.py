from app.graph.research.graph import build_research_graph


def test_research_graph_runs_all_workers_and_builds_report():
    calls = []
    def fake_worker(state):
        area = state["current_task"]["area"]
        calls.append(area)
        return {"evidence": [{
            "area": area,
            "source": f"{area}.example",
            "url": f"https://{area}.example/result",
            "title": f"{area} result",
            "observation": "test evidence with sufficient length to pass worker filtering threshold of 75 characters for realistic testing scenarios and meet minimum observation requirements.",
            "collected_at": "2026-12-02T12:00:00+00:00",
            "confidence": "low",
        }], "errors": []}

    graph = build_research_graph(worker=fake_worker)
    result = graph.invoke(
        {
            "research_id": "research-1",
            "thread_id": "thread-1",
            "market": "digital products",
            "target_segment": "home bakery",
            "objective": "Find digital product opportunities",
            "max_results_per_query": 2,
        },
        config={
            "configurable": {
                "thread_id": "thread-1",
                "checkpoint_ns": "research",
            }
        },
    )

    assert sorted(calls) == ["competitors", "demand", "problems"]
    
    # Verificar que se procesaron todas las áreas y hay al menos 3 evidencias
    evidence_items = result["report"].get("evidence", [])
    areas_in_evidence = sorted(set(item.get("area") for item in evidence_items))
    assert len(evidence_items) >= 3, f"Debería tener al menos 3 evidencias, tiene {len(evidence_items)}"
    assert sorted(areas_in_evidence) == ["competitors", "demand", "problems"], \
        f"Evidencias deben cubrir todas las áreas, faltan: {set(['competitors', 'demand', 'problems'] - areas_in_evidence)}"
    
    # Status depende de evidencia_count: completed si >=5, completed_with_warnings si <5
    evidence_count = result["report"].get("evidence_count", 0)
    if evidence_count >= 5:
        expected_status = "completed"
    else:
        expected_status = "completed_with_warnings"
    assert result["report"]["status"] == expected_status, \
        f"Expected status {expected_status}, got {result['report']['status']} (evidence_count={evidence_count})"
    
    # Verificar que hay scores para cada área
    assert [s["criterion"] for s in result["report"]["scores"]] == [
        "demanda", "competencia", "problemas", "vendabilidad",
    ]
