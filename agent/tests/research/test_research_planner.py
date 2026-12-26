import pytest

from app.nodes.research.planner import build_research_plan


@pytest.fixture(autouse=True)
def _llm_planner_disabled(monkeypatch):
    """research-wave-5 T2: the LLM planner flag is opt-in. Pin it off
    explicitly so a stray environment can never enable it — these contract
    tests stay on the deterministic path with or without Strata running."""
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "off")


BASE_STATE = {
    "market": "plantillas digitales",
    "target_segment": "repostería casera",
    "objective": "Encontrar problemas que puedan resolverse con plantillas",
    "geography": "Argentina",
    "language": "es",
}

# Baseline query counts produced by the original fixed per-area lists.
BASELINE_COUNTS = {"demand": 5, "competitors": 5, "problems": 10}


def _plan(state):
    return {task["area"]: task["queries"] for task in build_research_plan(state)["research_plan"]}


def test_plan_has_three_areas_in_order():
    result = build_research_plan(dict(BASE_STATE))
    assert [task["area"] for task in result["research_plan"]] == [
        "demand", "competitors", "problems"
    ]


def test_each_area_keeps_baseline_queries_plus_at_most_two_variations():
    plan = _plan(dict(BASE_STATE))
    # B2/S1 adds 2 demand-signal queries to the demand area only; every area
    # keeps baseline + at most 2 variations (demand: +2 more).
    allowances = {"demand": 4, "competitors": 2, "problems": 2}
    for area, baseline in BASELINE_COUNTS.items():
        count = len(plan[area])
        assert baseline <= count <= baseline + allowances[area], (
            f"{area}: expected {baseline}..{baseline + allowances[area]} queries, got {count}"
        )


def test_original_queries_keep_exact_text_and_order():
    plan = _plan(dict(BASE_STATE))
    # The original demand list opened with these exact queries; variations must
    # be appended, never inserted or reworded.
    assert plan["demand"][0] == '"plantillas digitales" demanda búsquedas tendencias consumidores en Argentina en español'
    assert plan["competitors"][0] == '"plantillas digitales" plataformas competidores alternativas precios en Argentina'
    assert plan["problems"][0] == "emprendedor Argentina problemas negocio dificultades"


def test_demand_variations_include_english_and_price_intent():
    queries = _plan(dict(BASE_STATE))["demand"]
    assert any("demand trends" in q for q in queries), "English demand variation missing"
    assert any("cuánto cuesta" in q and "precio" in q for q in queries), "Price-intent variation missing"


def test_competitors_variations_include_marketplace_filter_and_english_comparison():
    queries = _plan(dict(BASE_STATE))["competitors"]
    assert any(
        "site:gumroad.com" in q and "site:etsy.com" in q and "site:hotmart.com" in q
        for q in queries
    ), "Marketplace-filter variation missing"
    assert any("comparison" in q for q in queries), "English comparison variation missing"


def test_problems_variations_include_english_pain_point_and_segment_focus():
    queries = _plan(dict(BASE_STATE))["problems"]
    assert any("entrepreneur problems" in q for q in queries), "English pain-point variation missing"
    assert any("repostería casera" in q for q in queries), "Segment-focused variation missing"


def test_problems_segment_variation_falls_back_to_market_when_segment_absent():
    state = dict(BASE_STATE)
    state["target_segment"] = ""
    queries = _plan(state)["problems"]
    assert any("entrepreneur problems" in q for q in queries)
    assert not any("repostería casera" in q for q in queries)
    # Fallback phrasing must still be market-based.
    assert any("plantillas digitales" in q for q in queries[BASELINE_COUNTS["problems"]:]), (
        "Market-based fallback variation missing when segment is absent"
    )


def test_continuation_appends_validation_queries_to_demand_only():
    state = dict(BASE_STATE)
    state["prior_research"] = {"evidence": []}
    plan = {task["area"]: task["queries"] for task in build_research_plan(state)["research_plan"]}

    demand = plan["demand"]
    assert any("validación demanda comercial" in q for q in demand), "Validation queries must land in demand"
    assert not any("validación demanda comercial" in q for q in plan["competitors"])
    assert not any("validación demanda comercial" in q for q in plan["problems"])

    # demand: baseline + 2 variations + 2 demand-signal (B2) + 3 validation;
    # others: baseline + 2 variations.
    assert len(demand) == BASELINE_COUNTS["demand"] + 2 + 2 + 3
    assert len(plan["competitors"]) <= BASELINE_COUNTS["competitors"] + 2
    assert len(plan["problems"]) <= BASELINE_COUNTS["problems"] + 2


def test_plan_is_deterministic_for_same_state():
    first = build_research_plan(dict(BASE_STATE))
    second = build_research_plan(dict(BASE_STATE))
    assert first == second


def test_plan_shape_is_list_of_area_queries_dicts():
    result = build_research_plan(dict(BASE_STATE))
    for task in result["research_plan"]:
        assert isinstance(task, dict)
        assert set(task.keys()) == {"area", "queries"}
        assert isinstance(task["queries"], list)
        assert all(isinstance(q, str) and q for q in task["queries"])