"""T1/T2 (S1, S2) — Independent demand signals and multi-marketplace validation.

S1 (B2): demand-signal sources beyond search phrasing ("search tells what is
said, not what sells"). The planner appends two deterministic demand-signal
queries to the demand area only (one Google Trends-oriented, one marketplace
bestseller-oriented); the worker tags evidence from demand-signal URLs
(trends.google.com hostname, bestseller markers in path/query) as
source_type "demand_signal"; the evaluator demand rationale mentions the
demand-signal evidence count (additive; area scores unchanged).

S2 (B7): multi-marketplace validation. Ranked candidates carry
validated_marketplaces / multi_marketplace_validated (tested in
test_candidate_scoring.py); the vendabilidad rationale mentions how many
candidates are validated in 2+ marketplaces (also there).
"""

import asyncio

from app.nodes.research import evaluator
from app.nodes.research import worker as worker_module
from app.nodes.research.planner import build_research_plan
from app.nodes.research.worker import research_worker


BASE_STATE = {
    "market": "plantillas digitales",
    "target_segment": "repostería casera",
    "objective": "Encontrar problemas que puedan resolverse con plantillas",
    "geography": "Argentina",
    "language": "es",
}


def _plan_areas(state=None):
    result = build_research_plan(dict(state or BASE_STATE))
    return {task["area"]: task["queries"] for task in result["research_plan"]}


# ---------------------------------------------------------------------------
# T1 / S1 — planner: demand-signal queries, demand area only
# ---------------------------------------------------------------------------

def test_planner_demand_area_appends_two_demand_signal_queries():
    market = BASE_STATE["market"]
    geography = BASE_STATE["geography"]
    queries = _plan_areas()["demand"]
    expected_trends = (
        f'tendencias de búsqueda "{market}" site:trends.google.com {geography}'
    )
    expected_bestsellers = f'"{market}" más vendidos best sellers {geography}'
    # Appended after the existing fixed queries and variations (max +2).
    assert queries[-2:] == [expected_trends, expected_bestsellers]


def test_planner_demand_signal_queries_are_deterministic():
    assert _plan_areas()["demand"] == _plan_areas()["demand"]


def test_planner_non_demand_areas_have_no_demand_signal_queries():
    plan = _plan_areas()
    markers = (
        "tendencias de búsqueda",
        "site:trends.google.com",
        "best sellers",
        "más vendidos",
    )
    for area in ("competitors", "problems"):
        for query in plan[area]:
            assert not any(marker in query for marker in markers), \
                f"{area} must not carry demand-signal queries: {query}"


def test_planner_continuation_keeps_demand_signal_queries():
    state = dict(BASE_STATE)
    state["prior_research"] = {"evidence": []}
    queries = _plan_areas(state)["demand"]
    assert any("site:trends.google.com" in q for q in queries)
    assert any("best sellers" in q for q in queries)


# ---------------------------------------------------------------------------
# T1 / S1 — worker: source_type tagging from URL patterns
# ---------------------------------------------------------------------------

class _StubProvider:
    def __init__(self, items):
        self._items = items

    async def search(self, queries, max_results=5):
        return self._items


def _result(url):
    return {
        "url": url,
        "title": "Producto de ejemplo",
        "body": "Observación suficientemente larga para pasar el filtro mínimo del worker.",
        "score": 0.5,
    }


def _run_worker(items, monkeypatch):
    monkeypatch.setattr(worker_module, "_PROVIDER", _StubProvider(items))
    return asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": ["test"]},
        "market": None,
        "target_segment": None,
    }))["evidence"]


def test_worker_tags_trends_urls_as_demand_signal(monkeypatch):
    # The two URLs differ by PATH (explore vs research), not only by query:
    # S4 query-stripped dedup collapses query-param variants of the same path,
    # so a path difference is what keeps both as distinct evidence while the
    # tagging intent (trends.google.com host -> demand_signal) stays covered.
    urls = [
        "https://trends.google.com/trends/explore?q=notion",
        "https://www.trends.google.com/trends/research?topic=canva",
    ]
    evidence = _run_worker([_result(u) for u in urls], monkeypatch)
    assert {e["url"]: e["source_type"] for e in evidence} == {
        urls[0]: "demand_signal",
        urls[1]: "demand_signal",
    }


def test_worker_tags_bestseller_marker_urls_as_demand_signal(monkeypatch):
    urls = [
        "https://amazon.com/gp/best-sellers/books",       # best-sellers
        "https://example.com/bestsellers/digital",         # bestsellers
        "https://mercadolibre.com/candy/mas-vendidos",     # mas-vendidos
        "https://example.com/más-vendidos",                # accent variant
        "https://example.com/MAS-VENDIDOS",                # case variant
        "https://example.com/BEST-SELLERS",                # case variant
    ]
    evidence = _run_worker([_result(u) for u in urls], monkeypatch)
    assert len(evidence) == len(urls)
    assert {e["url"]: e["source_type"] for e in evidence} == {
        u: "demand_signal" for u in urls
    }


def test_worker_keeps_plain_urls_as_web(monkeypatch):
    evidence = _run_worker(
        [
            _result("https://blog.example/productos-digitales"),
            _result("https://trends.google.com/trends/explore?q=x"),
        ],
        monkeypatch,
    )
    by_url = {e["url"]: e["source_type"] for e in evidence}
    assert by_url["https://blog.example/productos-digitales"] == "web"
    assert by_url["https://trends.google.com/trends/explore?q=x"] == "demand_signal"


# ---------------------------------------------------------------------------
# T1 / S1 — evaluator: additive demand-signal mention, scores unchanged
# ---------------------------------------------------------------------------

def _demand_item(url, source_type):
    return {
        "area": "demand",
        "url": url,
        "source": url.split("/")[2],
        "confidence": "high",
        "geo_relevance": "target_market",
        "source_type": source_type,
    }


def test_evaluator_demand_rationale_mentions_demand_signal_count():
    evidence = [
        _demand_item("https://trends.google.com/trends/explore?q=x", "demand_signal"),
        _demand_item("https://blog.example/demand", "web"),
    ]
    result = evaluator.evaluate_opportunity({"evidence": evidence})
    demand = next(s for s in result["scores"] if s["criterion"] == "demanda")
    assert "Evidencias de señales de demanda: 1." in demand["rationale"]

    # Existing area scores unchanged for the same fixture:
    # 2 items, 2 domains, high confidence, full geo coverage ->
    # coverage min(10, 2*0.5 + 2*0.5) = 2.0; quality 7.0 + 3.0 = 10.0;
    # final 0.4*2.0 + 0.6*10.0 = 6.8.
    assert demand["score"] == 6.8
    assert demand["evidence_count"] == 2
    assert demand["domains_count"] == 2


def test_evaluator_demand_rationale_omits_clause_without_demand_signals():
    evidence = [_demand_item("https://blog.example/demand", "web")]
    result = evaluator.evaluate_opportunity({"evidence": evidence})
    demand = next(s for s in result["scores"] if s["criterion"] == "demanda")
    assert "señales de demanda" not in demand["rationale"]


# ---------------------------------------------------------------------------
# T1 / S2+S5 — evaluator: demand-signal provenance in vendabilidad rationale
# ---------------------------------------------------------------------------

def _commercial_demand_item():
    return {
        "area": "demand",
        "source": "gumroad:discover",
        "url": "https://gumroad.com/l/curso",
        "title": "Curso de ejemplo",
        "observation": "Gumroad evidence body long enough for filtering",
        "confidence": "high",
        "source_type": "gumroad",
        "source_metadata": {
            "commercial": {
                "marketplace": "Gumroad", "price": 25.0, "currency": "USD",
                "sales_count": 100, "reviews_count": 0,
            },
        },
    }


def _trends_evidence_item(average=80.0):
    return {
        "area": "demand",
        "source": "google_trends:explore",
        "url": "https://trends.google.com/trends/explore?q=reposteria",
        "title": "Google Trends: reposteria",
        "observation": "Google Trends evidence body long enough to filter",
        "source_type": "trend_signal",
        "source_metadata": {
            "provider": "google_trends",
            "interest_summary": {"latest": average, "average": average,
                                 "periods": 12},
        },
    }


def _degraded_trends_note(reason="HTTPError"):
    return {
        "area": "demand",
        "source": "connector:trend_signal",
        "url": "",
        "title": "trend_signal: unavailable",
        "observation": "source unavailable; no real data collected",
        "source_type": "trend_signal",
        "data_mode": "degraded",
        "source_metadata": {"provider": "google_trends", "degraded": True,
                            "reason": reason},
    }


def test_vendabilidad_rationale_mentions_observed_demand_signals():
    evidence = [_commercial_demand_item(), _trends_evidence_item(80.0)]
    result = evaluator.evaluate_opportunity({"evidence": evidence})
    vendabilidad = result["scores"][-1]
    assert "Señales de demanda observadas: 1." in vendabilidad["rationale"]
    # The candidate carries the demand-signal provenance.
    assert result["candidates"][0]["provenance"]["demand_signal"] == "real"


def test_vendabilidad_rationale_marks_degraded_demand_signals():
    evidence = [_commercial_demand_item(),
                _degraded_trends_note("HTTPError")]
    result = evaluator.evaluate_opportunity({"evidence": evidence})
    vendabilidad = result["scores"][-1]
    assert "degradadas" in vendabilidad["rationale"]
    assert "no se fabrica ningún valor" in vendabilidad["rationale"]
    assert result["candidates"][0]["provenance"]["demand_signal"] == "degraded"


def test_vendabilidad_rationale_omits_demand_signal_clause_without_signals():
    evidence = [_commercial_demand_item()]
    result = evaluator.evaluate_opportunity({"evidence": evidence})
    vendabilidad = result["scores"][-1]
    assert "Señales de demanda" not in vendabilidad["rationale"]