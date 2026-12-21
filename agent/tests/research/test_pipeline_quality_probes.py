"""Verifier regression probes for odd/tasks/research-pipeline-quality.md (S1-S4)."""
from app.nodes.research.candidate_scoring import (
    candidate_is_relevant, rank_candidates,
)
from app.nodes.research.planner import _build_niche_catalog
from app.nodes.research.report import _build_niche_ranking
from app.services.research.connectors.gumroad import GumroadProvider

MARKET = "Gastronomia"
SEGMENT = "cocineros caseros / food trucks / dueños de restaurantes"
NICHE = "plantillas de contenido digital para cocineros caseros"


def _state(tasks=None, evidence=None):
    return {
        "research_id": "r-probe", "market": MARKET, "target_segment": SEGMENT,
        "objective": "obj", "geography": "Argentina", "language": "es",
        "research_type": "niche_discovery",
        "niche_catalog": [{"niche": NICHE, "suggested_product": "p"}],
        "research_plan": tasks or [], "evidence": evidence or [],
    }


def _commercial_item(title, marketplace, price):
    return {
        "area": "commercial", "title": title, "search_query": "['q-recetas']",
        "url": f"https://{marketplace}.com/item", "source": marketplace + ".com",
        "source_metadata": {"marketplace": marketplace, "title": title,
                            "price": price, "currency": "USD"},
    }


# S1
def test_niche_catalog_anchored_to_market_and_segment():
    catalog = _build_niche_catalog(MARKET, SEGMENT)
    assert len(catalog) == 6
    assert all("cocineros caseros" in e["niche"] for e in catalog)
    assert all("gastronomia" in e["suggested_product"].lower() for e in catalog)


def test_niche_catalog_has_no_legacy_generic_entries():
    legacy = {"plantillas de Canva para redes sociales",
              "currículums y cartas de presentación",
              "presupuestos y facturas para freelancers"}
    assert not legacy & {e["niche"] for e in _build_niche_catalog(MARKET, SEGMENT)}


def test_niche_catalog_fallbacks():
    assert all("gastronomia" in e["niche"] for e in _build_niche_catalog(MARKET, None))
    assert all("emprendedores" in e["niche"] for e in _build_niche_catalog("", ""))


def test_niche_catalog_deterministic():
    assert _build_niche_catalog(MARKET, SEGMENT) == _build_niche_catalog(MARKET, SEGMENT)


# S2
def test_irrelevant_candidates_dropped_before_ranking():
    task = {"area": "commercial", "niche": NICHE, "queries": ["q-recetas"]}
    evidence = [_commercial_item("Plantilla de recetas para cocineros caseros", "gumroad", 5.0),
                _commercial_item("amazoncom prime video", "amazon", 0.0)]
    top = _build_niche_ranking(_state(tasks=[task], evidence=evidence))[0]
    assert top["price"] == 5.0 and top["score_basis"] == "sellability"


def test_rank_candidates_untouched_by_filter():
    task = {"area": "commercial", "niche": NICHE, "queries": ["q-recetas"]}
    ranked = rank_candidates([_commercial_item("amazoncom prime video", "amazon", 0.0)])
    assert any("prime video" in c["title_stem"] for c in ranked)


def test_empty_terms_keep_every_candidate():
    assert candidate_is_relevant({"title_stem": "cualquier cosa"}, set()) is True


# S3
def _signal(extra):
    task = {"area": "commercial", "niche": NICHE, "queries": ["q-recetas"]}
    return _build_niche_ranking(_state(tasks=[task], evidence=extra))[0]["demand"]["signal"]


def test_demand_signal_value_null_when_unavailable():
    s = _signal([])
    assert s["value"] is None and s["provenance"] == "unavailable"


def test_demand_signal_value_null_when_degraded():
    s = _signal([{"area": "demand", "search_query": "['q-recetas']",
                  "source_type": "trend_signal", "data_mode": "degraded",
                  "source_metadata": {}}])
    assert s["value"] is None and s["provenance"] == "degraded"


def test_demand_signal_real_value_preserved_including_zero():
    s = _signal([{"area": "demand", "search_query": "['q-recetas']",
                  "source_type": "trend_signal",
                  "source_metadata": {"interest_summary": {"average": 82.17}}}])
    assert s["provenance"] == "real" and abs(s["value"] - 0.8217) < 1e-9
    z = _signal([{"area": "demand", "search_query": "['q-recetas']",
                  "source_type": "trend_signal",
                  "source_metadata": {"interest_summary": {"average": 0}}}])
    assert z["provenance"] == "real" and z["value"] == 0.0


# S4
def test_gumroad_query_uses_first_segment_entry():
    assert GumroadProvider.build_query(market=MARKET, target_segment=SEGMENT) == "cocineros caseros"


def test_gumroad_query_falls_back_to_market():
    assert GumroadProvider.build_query(market=MARKET, target_segment=None) == MARKET
    assert GumroadProvider.build_query(market=MARKET, target_segment="  ") == MARKET
    assert GumroadProvider.build_query(market=MARKET, target_segment="/") == MARKET
    assert GumroadProvider.build_query(market=None, target_segment=None) is None