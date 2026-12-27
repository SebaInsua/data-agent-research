"""S2: every demand and competitors query must be anchored to the market so a
research run does not drift to generic digital-products results. The problems
area keeps its routed pain-point queries (social tokens stripped, wave 2 T4)
and is not asserted here (its noise is filtered separately in S1)."""
import pytest

from app.nodes.research.planner import build_research_plan


@pytest.fixture(autouse=True)
def _llm_planner_disabled(monkeypatch):
    """research-wave-5 T2: the LLM planner flag is opt-in. Pin it off
    explicitly so a stray environment can never enable it — these anchoring
    tests stay on the deterministic path with or without Strata running."""
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "off")


MARKET = "plantillas de Notion"


def _plan_queries():
    result = build_research_plan({
        "market": MARKET,
        "target_segment": "freelancers y creadores de contenido",
        "geography": "Argentina",
    })
    return {task["area"]: task["queries"] for task in result["research_plan"]}


def test_demand_and_competitors_queries_are_market_anchored():
    queries = _plan_queries()
    for area in ("demand", "competitors"):
        for q in queries[area]:
            assert MARKET in q, f"{area} query not anchored to market: {q!r}"
