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
            "observation": "test evidence",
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
    assert result["report"]["evidence_count"] == 3
    assert result["report"]["status"] == "completed_with_warnings"
    assert len(result["report"]["scores"]) == 3
