"""T1 (S1/S2): resource_request emission from the research graph.

The research agent emits a structured resource_request {items: [{what, why,
suggested_format}]} when gaps are significant; an empty items list keeps the
normal flow unchanged. User-pasted material (prior_research.user_material)
covers the gaps: no request is emitted and the material lands in the report.
"""

from app.graph.research.graph import build_research_graph


def _run_graph(worker, **extra_state):
    graph = build_research_graph(worker=worker)
    input_state = {
        "research_id": "research-rr",
        "thread_id": "thread-rr",
        "market": "digital products",
        "target_segment": "home bakery",
        "objective": "Find digital product opportunities",
        "max_results_per_query": 2,
        **extra_state,
    }
    return graph.invoke(
        input_state,
        config={"configurable": {"thread_id": "thread-rr", "checkpoint_ns": "research"}},
    )


def _evidence(area, n, prefix):
    return [
        {
            "area": area,
            "source": f"{area}.example",
            "url": f"https://{area}.example/{prefix}-{i}",
            "title": f"{area} result {i}",
            "observation": (
                f"Evidencia de prueba sobre {area} numero {i} con contenido "
                "suficientemente largo para superar los filtros del worker."
            ),
            "collected_at": "2026-12-24T12:00:00+00:00",
            "confidence": "medium",
        }
        for i in range(n)
    ]


def test_no_evidence_emits_resource_request_items():
    """Significant gaps (no evidence at all) emit one item per missing area."""
    def worker(state):
        return {"evidence": [], "errors": []}

    result = _run_graph(worker)
    report = result["report"]

    assert "resource_request" in report
    items = report["resource_request"]["items"]
    assert len(items) >= 3, f"Expected one item per missing area, got {items}"
    for item in items:
        assert set(item.keys()) == {"what", "why", "suggested_format"}
        assert item["what"]
        assert item["why"]
        assert item["suggested_format"] == "texto"
    assert report["status"] == "insufficient_evidence"


def test_sufficient_evidence_emits_empty_resource_request():
    """No significant gaps -> empty items list (normal flow unchanged)."""
    def worker(state):
        area = state["current_task"]["area"]
        return {
            "evidence": _evidence(area, 2, area),
            "errors": [],
        }

    result = _run_graph(worker)
    report = result["report"]

    assert report["evidence_count"] >= 5
    assert report["resource_request"]["items"] == []


def test_partial_gaps_emit_only_missing_area_items():
    """Only the missing areas produce items; covered areas do not."""
    def worker(state):
        area = state["current_task"]["area"]
        if area != "demand":
            return {"evidence": [], "errors": []}
        return {"evidence": _evidence(area, 2, area), "errors": []}

    result = _run_graph(worker)
    report = result["report"]

    items = report["resource_request"]["items"]
    assert len(items) >= 2, f"Expected items for the missing areas, got {items}"
    whats = " ".join(item["what"] for item in items).lower()
    assert "demanda" not in whats, "demanda is covered and must not be requested"


def test_user_material_suppresses_request_and_lands_in_report():
    """Continuation with user-pasted material: no request, material integrated."""
    def worker(state):
        return {"evidence": [], "errors": []}

    material = "Notas pegadas por el usuario sobre demanda real del mercado."
    result = _run_graph(worker, prior_research={"user_material": material})
    report = result["report"]

    assert report["resource_request"]["items"] == []
    assert report["user_material"] == material