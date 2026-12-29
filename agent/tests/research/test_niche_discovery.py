"""Niche discovery research type (T1 / S1, S3, S4).

Behavior-level tests for:
- ``research_type`` in request schemas, ResearchState, and the fail-closed
  allowlist in app.main (S4 default: market_validation).
- Planner niche-discovery branch: autonomous candidate niches (cap ~6-8) with
  per-niche queries covering demand, competition/saturation, and commercial
  evidence (S1, S3).
- Generalized area vocabulary through evaluator/aggregator/report without
  renaming existing areas.
- Additive niche-ranking report section reusing candidate_scoring.
- Backward compatibility: default research_type output matches pre-change
  behavior (S4).
"""
import re

import pytest
from pydantic import ValidationError

from app.graph.research.state import ResearchState
from app.nodes.research.aggregator import aggregate_evidence
from app.nodes.research.evaluator import evaluate_opportunity
from app.nodes.research.planner import build_research_plan
from app.nodes.research.report import generate_report
from app.schemas.research import (
    ResearchExecutionRequest,
    ResearchReport,
    ResearchRequest,
)


BASE_STATE = {
    "research_id": "r-1",
    "market": "plantillas digitales",
    "target_segment": "repostería casera",
    "objective": "Encontrar los nichos más rentables para productos digitales",
    "geography": "Argentina",
    "language": "es",
}

NICHE_STATE = {**BASE_STATE, "research_type": "niche_discovery"}


def _legacy_request(**overrides):
    base = dict(
        research_id="r1", thread_id="t1", market="gumroad",
        target_segment="reposteria", objective="encontrar producto digital",
    )
    base.update(overrides)
    return base


def _execution_request(**overrides):
    base = dict(
        contract_version="1.0", job_id="j", attempt_id="a", execution_id="e",
        deadline_at="2026-12-20T00:00:00Z", market="gumroad",
        target_segment="reposteria", objective="encontrar producto digital",
    )
    base.update(overrides)
    return base


def _contract_body(**overrides):
    base = {
        "contract_version": "1.0",
        "job_id": "j",
        "attempt_id": "a",
        "execution_id": "e",
        "deadline_at": "2026-12-20T00:00:00Z",
        "market": "plantillas de notion",
        "target_segment": "freelancers",
        "objective": "encontrar demanda",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Request schemas and state declaration
# ---------------------------------------------------------------------------

def test_research_request_research_type_defaults_market_validation():
    req = ResearchRequest(**_legacy_request())
    assert req.research_type == "market_validation"
    assert req.model_dump()["research_type"] == "market_validation"


def test_research_request_accepts_niche_discovery():
    req = ResearchRequest(**_legacy_request(research_type="niche_discovery"))
    assert req.research_type == "niche_discovery"


def test_research_request_rejects_invalid_research_type():
    with pytest.raises(ValidationError):
        ResearchRequest(**_legacy_request(research_type="product_research"))


def test_execution_request_research_type_default_and_validation():
    req = ResearchExecutionRequest(**_execution_request())
    assert req.research_type == "market_validation"
    assert req.model_dump()["research_type"] == "market_validation"

    req_niche = ResearchExecutionRequest(
        **_execution_request(research_type="niche_discovery")
    )
    assert req_niche.research_type == "niche_discovery"

    with pytest.raises(ValidationError):
        ResearchExecutionRequest(**_execution_request(research_type="nope"))


def test_research_state_declares_research_type_and_niche_catalog():
    # LangGraph drops undeclared input/output keys; both must be in the schema.
    assert "research_type" in ResearchState.__annotations__
    assert "niche_catalog" in ResearchState.__annotations__


# ---------------------------------------------------------------------------
# Fail-closed allowlist mapping (contract-v1 execution path)
# ---------------------------------------------------------------------------

def test_mapper_accepts_research_type_niche_discovery():
    from app.main import _map_request_body_to_research_state

    state = _map_request_body_to_research_state(
        _contract_body(research_type="niche_discovery")
    )
    assert state["research_type"] == "niche_discovery"


def test_mapper_defaults_research_type_market_validation_when_absent():
    from app.main import _map_request_body_to_research_state

    state = _map_request_body_to_research_state(_contract_body())
    assert state["research_type"] == "market_validation"


def test_mapper_rejects_invalid_research_type_fail_closed():
    from app.main import _map_request_body_to_research_state

    with pytest.raises(ValueError):
        _map_request_body_to_research_state(
            _contract_body(research_type="unknown_type")
        )


# ---------------------------------------------------------------------------
# Planner niche-discovery branch (S1, S3)
# ---------------------------------------------------------------------------

def test_niche_plan_uses_generalized_area_vocabulary():
    result = build_research_plan(dict(NICHE_STATE))
    areas = {task["area"] for task in result["research_plan"]}
    assert areas == {"demand", "competition", "commercial"}


def test_niche_plan_generates_candidate_niches_within_cap():
    result = build_research_plan(dict(NICHE_STATE))
    catalog = result["niche_catalog"]
    # S3: the agent generates candidate niches autonomously, cap ~6-8.
    assert 6 <= len(catalog) <= 8
    for entry in catalog:
        assert isinstance(entry, dict)
        assert entry.get("niche")
        assert entry.get("suggested_product")

    plan = result["research_plan"]
    niches = {task["niche"] for task in plan}
    assert niches == {entry["niche"] for entry in catalog}
    # Each candidate niche is investigated in all three dimensions.
    for niche in niches:
        areas = {task["area"] for task in plan if task["niche"] == niche}
        assert areas == {"demand", "competition", "commercial"}


def test_niche_queries_reference_niche_and_dimension():
    result = build_research_plan(dict(NICHE_STATE))
    for task in result["research_plan"]:
        niche = task["niche"].lower()
        assert task["queries"], f"{task['area']}/{niche}: no queries"
        for query in task["queries"]:
            assert niche in query.lower(), (
                f"query must target the niche: {query!r}"
            )
        joined = " ".join(task["queries"]).lower()
        if task["area"] == "demand":
            assert "demanda" in joined or "demand" in joined
        elif task["area"] == "competition":
            assert "competencia" in joined or "saturación" in joined
        elif task["area"] == "commercial":
            # Commercial evidence: sales/prices (S1).
            assert "precio" in joined and "ventas" in joined


def test_niche_catalog_is_anchored_to_market_and_segment():
    # research-pipeline-quality: niches must not drift away from the request.
    # The Gastronomia probe returned generic Canva-template nichos identical to
    # an unrelated request; the catalog must be conditioned on market/segment.
    state = {
        **NICHE_STATE,
        "market": "Gastronomia",
        "target_segment": "cocineros caseros / food trucks / dueños de restaurantes",
    }
    result = build_research_plan(dict(state))
    catalog = result["niche_catalog"]
    for entry in catalog:
        niche = entry["niche"].lower()
        assert "gastronomia" in niche or "cocineros caseros" in niche, (
            f"niche must reference the market or segment: {entry['niche']!r}"
        )
    # The generic hardcoded catalog must not leak through.
    niches = {entry["niche"] for entry in catalog}
    assert "currículums y cartas de presentación" not in niches


def test_niche_catalog_audience_falls_back_to_market_without_segment():
    state = {**NICHE_STATE, "market": "Gastronomia", "target_segment": None}
    result = build_research_plan(dict(state))
    for entry in result["niche_catalog"]:
        assert "gastronomia" in entry["niche"].lower()


def test_niche_plan_is_deterministic():
    first = build_research_plan(dict(NICHE_STATE))
    second = build_research_plan(dict(NICHE_STATE))
    assert first == second


def test_niche_plan_queries_are_non_empty_strings():
    result = build_research_plan(dict(NICHE_STATE))
    for task in result["research_plan"]:
        assert isinstance(task["queries"], list)
        assert all(isinstance(q, str) and q for q in task["queries"])


# ---------------------------------------------------------------------------
# Backward compatibility of the planner (S4)
# ---------------------------------------------------------------------------

def test_default_plan_unchanged_when_research_type_explicit():
    # S4: explicit market_validation must produce the identical pre-change plan.
    implicit = build_research_plan(dict(BASE_STATE))
    explicit = build_research_plan({**BASE_STATE, "research_type": "market_validation"})
    assert implicit == explicit
    assert "niche_catalog" not in implicit


# ---------------------------------------------------------------------------
# Evaluator / aggregator area vocabulary generalization
# ---------------------------------------------------------------------------

def test_evaluator_scores_niche_area_vocabulary():
    evidence = [
        {"area": "demand", "source": "one.test", "confidence": "high"},
        {"area": "competition", "source": "two.test", "confidence": "medium"},
        {"area": "commercial", "source": "three.test", "confidence": "low"},
    ]
    result = evaluate_opportunity({"evidence": evidence, "research_type": "niche_discovery"})
    criteria = [item["criterion"] for item in result["scores"]]
    assert criteria == ["demanda", "competencia", "comercial", "vendabilidad"]
    counts = {item["criterion"]: item["evidence_count"] for item in result["scores"]}
    assert counts["demanda"] == 1
    assert counts["competencia"] == 1
    assert counts["comercial"] == 1


def test_evaluator_default_area_vocabulary_unchanged():
    # PRESERVE: market_validation keeps the pre-change criteria and areas.
    result = evaluate_opportunity({"evidence": [
        {"area": "demand", "source": "one.test"},
        {"area": "competitors", "source": "two.test"},
        {"area": "problems", "source": "three.test"},
    ]})
    criteria = [item["criterion"] for item in result["scores"]]
    assert criteria == ["demanda", "competencia", "problemas", "vendabilidad"]


def test_aggregator_niche_mode_reports_niche_areas():
    result = aggregate_evidence({"evidence": [], "research_type": "niche_discovery"})
    limitations = " ".join(result["limitations"])
    assert "competition" in limitations
    assert "commercial" in limitations


def test_aggregator_default_mode_unchanged():
    # PRESERVE: default mode keeps the pre-change areas in limitations.
    result = aggregate_evidence({"evidence": []})
    limitations = " ".join(result["limitations"])
    assert "competitors" in limitations
    assert "problems" in limitations
    assert "competition" not in limitations
    assert "commercial" not in limitations


# ---------------------------------------------------------------------------
# Report niche-ranking section (S1, additive)
# ---------------------------------------------------------------------------

def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _niche_report_state():
    """Build a niche-mode report state from the real planner output, with
    evidence attributed exactly the way the worker tags it
    (search_query = str(task["queries"]), area = task["area"])."""
    plan_result = build_research_plan(dict(NICHE_STATE))
    plan = plan_result["research_plan"]
    catalog = plan_result["niche_catalog"]

    niche_a = catalog[0]["niche"]
    niche_b = catalog[1]["niche"]

    def task_for(niche, area):
        return next(t for t in plan if t["niche"] == niche and t["area"] == area)

    evidence = []

    def add(niche, area, **fields):
        task = task_for(niche, area)
        evidence.append({
            "area": area,
            "source": fields.pop("source"),
            "url": fields.pop("url"),
            "title": fields.pop("title"),
            "observation": fields.pop("observation", "evidence observation"),
            "confidence": fields.pop("confidence", "medium"),
            "search_query": str(task["queries"]),
            **fields,
        })

    # Niche A: strong commercial evidence (Gumroad, real price/sales).
    for url_suffix in ("a1", "a2"):
        add(niche_a, "commercial",
            source="gumroad.com",
            url=f"https://gumroad.com/l/{url_suffix}",
            title=f"Producto digital para {niche_a}",
            source_metadata={
                "marketplace": "Gumroad", "price": 25.0, "currency": "USD",
                "sales_count": 300, "reviews_count": 1500,
            })
    add(niche_a, "demand", source="blog.test",
        url="https://blog.test/demand-a", title=f"Demand for {niche_a}")
    add(niche_a, "competition", source="blog.test",
        url="https://blog.test/competition-a", title=f"Competition in {niche_a}")

    # Niche B: weak commercial evidence.
    add(niche_b, "commercial",
        source="gumroad.com",
        url="https://gumroad.com/l/b1",
        title=f"Producto digital para {niche_b}",
        source_metadata={
            "marketplace": "Gumroad", "price": 10.0, "currency": "USD",
            "sales_count": 10,
        })

    return {
        **NICHE_STATE,
        "research_plan": plan,
        "niche_catalog": catalog,
        "evidence": evidence,
    }


def test_niche_report_ranks_by_sellability_reusing_candidate_scoring():
    from app.nodes.research.report import NICHE_RANKING_TOP_N

    state = _niche_report_state()
    catalog = state["niche_catalog"]
    result = generate_report(state)
    ranking = result["report"]["niche_ranking"]

    assert isinstance(ranking, list)
    assert 1 <= len(ranking) <= NICHE_RANKING_TOP_N
    assert [entry["rank"] for entry in ranking] == list(range(1, len(ranking) + 1))

    # Niche A has strong commercial evidence -> highest sellability, first.
    top = ranking[0]
    assert top["niche"] == catalog[0]["niche"]
    assert top["score_basis"] == "sellability"
    assert top["score"] == 9.0  # demand 1.0 x competition 1.0 x gumroad margin 0.9 x legality 1.0 x 10
    assert top["price"] == 25.0
    assert top["currency"] == "USD"
    assert top["economics"] is not None
    assert top["economics"]["platform_fee_rate"] == 0.1
    assert top["economics"]["net_after_fees"] == 22.5
    assert top["suggested_product"] == catalog[0]["suggested_product"]
    assert top["demand"]["evidence_count"] >= 1
    assert top["competition"]["saturation_level"] in ("low", "medium", "high")

    # Niche B (weak evidence) ranks below niche A.
    by_niche = {entry["niche"]: entry for entry in ranking}
    assert by_niche[catalog[1]["niche"]]["score"] < top["score"]


def test_niche_ranking_filters_irrelevant_candidates():
    # research-pipeline-quality S2: candidates unrelated to the market must
    # not rank (observed offenders: "amazoncom prime video",
    # "calendarios mercadolibre" with sellability 0.0-0.2).
    plan_result = build_research_plan(dict(NICHE_STATE))
    plan = plan_result["research_plan"]
    catalog = plan_result["niche_catalog"]
    niche = catalog[0]["niche"]
    commercial_task = next(
        t for t in plan if t["niche"] == niche and t["area"] == "commercial"
    )

    def commercial_evidence(title, price):
        return {
            "area": "commercial",
            "source": "mercadolibre.test",
            "url": f"https://mercadolibre.test/{_slug(title)}",
            "title": title,
            "observation": "commercial observation",
            "confidence": "medium",
            "search_query": str(commercial_task["queries"]),
            "source_metadata": {
                "marketplace": "MercadoLibre", "price": price,
            },
        }

    state = {
        **NICHE_STATE,
        "market": "Gastronomia",
        "target_segment": "cocineros caseros",
        "research_plan": plan,
        "niche_catalog": catalog,
        "evidence": [
            # Irrelevant: relates to nothing in the request.
            commercial_evidence("Calendarios mercadolibre 2026", 5.0),
            commercial_evidence("Amazon Prime Video suscripcion", 3.0),
            # Relevant: ties to the audience/market.
            commercial_evidence("Menu semanal para cocineros caseros", 20.0),
        ],
    }
    result = generate_report(state)
    entry = next(e for e in result["report"]["niche_ranking"] if e["niche"] == niche)

    # Only the relevant candidate drives the best: its price, not the junk's.
    assert entry["price"] == 20.0
    assert entry["score_basis"] == "sellability"


def test_niche_ranking_without_relevant_candidates_is_honest():
    # All commercial evidence irrelevant: no fabricated best/price.
    plan_result = build_research_plan(dict(NICHE_STATE))
    plan = plan_result["research_plan"]
    catalog = plan_result["niche_catalog"]
    niche = catalog[0]["niche"]
    commercial_task = next(
        t for t in plan if t["niche"] == niche and t["area"] == "commercial"
    )
    state = {
        **NICHE_STATE,
        "market": "Gastronomia",
        "target_segment": "cocineros caseros",
        "research_plan": plan,
        "niche_catalog": catalog,
        "evidence": [{
            "area": "commercial",
            "source": "mercadolibre.test",
            "url": "https://mercadolibre.test/junk",
            "title": "Amazon Prime Video suscripcion",
            "observation": "commercial observation",
            "confidence": "medium",
            "search_query": str(commercial_task["queries"]),
            "source_metadata": {
                "marketplace": "MercadoLibre", "price": 3.0,
            },
        }],
    }
    result = generate_report(state)
    entry = next(e for e in result["report"]["niche_ranking"] if e["niche"] == niche)
    assert entry["price"] is None
    assert entry["score_basis"] != "sellability"


def test_niche_demand_signal_not_reported_as_zero_when_unavailable():
    # research-pipeline-quality S3: when connectors are down, a 0.0 demand
    # signal must not be reported as an observed signal (no value presented).
    plan_result = build_research_plan(dict(NICHE_STATE))
    plan = plan_result["research_plan"]
    catalog = plan_result["niche_catalog"]
    niche = catalog[0]["niche"]
    demand_task = next(t for t in plan if t["niche"] == niche and t["area"] == "demand")
    state = {
        **NICHE_STATE,
        "research_plan": plan,
        "niche_catalog": catalog,
        "evidence": [{
            "area": "demand",
            "source": "blog.test",
            "url": "https://blog.test/demand-only",
            "title": f"Demand for {niche}",
            "observation": "evidence",
            "confidence": "medium",
            "search_query": str(demand_task["queries"]),
        }],
    }
    result = generate_report(state)
    entry = next(e for e in result["report"]["niche_ranking"] if e["niche"] == niche)
    signal = entry["demand"]["signal"]
    assert signal["value"] is None
    assert signal["provenance"] == "unavailable"


def test_niche_demand_signal_real_value_preserved():
    # PRESERVE: real observed demand numbers still surface as the value.
    plan_result = build_research_plan(dict(NICHE_STATE))
    plan = plan_result["research_plan"]
    catalog = plan_result["niche_catalog"]
    niche = catalog[0]["niche"]
    demand_task = next(t for t in plan if t["niche"] == niche and t["area"] == "demand")
    state = {
        **NICHE_STATE,
        "research_plan": plan,
        "niche_catalog": catalog,
        "evidence": [{
            "area": "demand",
            "source": "wikipedia.org",
            "url": "https://es.wikipedia.org/wiki/Cocineros",
            "title": "Wikipedia pageviews",
            "observation": "pageviews observation",
            "confidence": "medium",
            "source_type": "pageviews",
            "search_query": str(demand_task["queries"]),
            "source_metadata": {"total_views": 5000},
        }],
    }
    result = generate_report(state)
    entry = next(e for e in result["report"]["niche_ranking"] if e["niche"] == niche)
    signal = entry["demand"]["signal"]
    assert signal["provenance"] == "real"
    assert isinstance(signal["value"], float) and signal["value"] > 0


def test_niche_report_without_commercial_evidence_is_honest():
    from app.nodes.research.report import EVIDENCE_SUPPORT_CAP

    plan_result = build_research_plan(dict(NICHE_STATE))
    plan = plan_result["research_plan"]
    catalog = plan_result["niche_catalog"]
    niche = catalog[0]["niche"]
    demand_task = next(t for t in plan if t["niche"] == niche and t["area"] == "demand")

    state = {
        **NICHE_STATE,
        "research_plan": plan,
        "niche_catalog": catalog,
        "evidence": [{
            "area": "demand",
            "source": "blog.test",
            "url": "https://blog.test/demand-only",
            "title": f"Demand for {niche}",
            "observation": "evidence",
            "confidence": "medium",
            "search_query": str(demand_task["queries"]),
        }],
    }
    result = generate_report(state)
    entry = next(e for e in result["report"]["niche_ranking"] if e["niche"] == niche)

    # No commercial evidence: no fabricated price/economics (S5 honesty).
    assert entry["score_basis"] == "evidence_support"
    assert entry["price"] is None
    assert entry["currency"] is None
    assert entry["economics"] is None
    assert entry["score"] == min(EVIDENCE_SUPPORT_CAP, 1.0)


def test_niche_report_covers_catalog_top_n():
    from app.nodes.research.report import NICHE_RANKING_TOP_N

    state = _niche_report_state()
    result = generate_report(state)
    # Every catalog niche is considered; the report keeps the top N.
    assert len(result["report"]["niche_ranking"]) == min(
        len(state["niche_catalog"]), NICHE_RANKING_TOP_N
    )


def test_market_validation_report_has_no_niche_ranking():
    # S4 additive-only: the default report keeps its pre-change keys plus the
    # additive ones (resource_request: research-human-in-the-loop S1 gap ask;
    # query_plan: research-pipeline-strategies S2.3 shared traceability, empty
    # when no research_plan is in state).
    result = generate_report({
        "research_id": "r-1", "market": "M", "target_segment": "S",
        "objective": "O", "evidence": [], "scores": [], "findings": [],
    })
    assert "niche_ranking" not in result["report"]
    expected_keys = {
        "research_id", "market", "target_segment", "objective", "status",
        "executive_summary", "evidence_count", "discarded", "discarded_count",
        "scores", "findings", "candidates", "limitations", "evidence",
        "executor_brief", "resource_request", "query_plan",
    }
    assert set(result["report"].keys()) == expected_keys


def test_report_schema_niche_ranking_is_additive():
    from app.schemas.research import ResearchReport

    base = dict(
        research_id="r-1", market="M", target_segment="S", objective="O",
        status="completed", executive_summary="s", evidence_count=0,
        scores=[], findings=[], limitations=[], evidence=[],
    )
    # Default remains valid and None (additive).
    report = ResearchReport(**base)
    assert report.niche_ranking is None

    with_ranking = ResearchReport(**base, niche_ranking=[{
        "rank": 1, "niche": "n", "score": 9.0,
        "score_basis": "sellability", "suggested_product": "p",
        "demand": {}, "competition": {}, "price": None, "currency": None,
        "economics": None, "evidence_count": 1,
    }])
    assert with_ranking.niche_ranking[0].niche == "n"


# ---------------------------------------------------------------------------
# Wave 1 T4 (S1): niche_discovery brief seeded from the rank-1 niche entry
# ---------------------------------------------------------------------------

def test_niche_discovery_brief_seeds_concept_from_rank1_entry():
    state = _niche_report_state()
    result = generate_report(state)
    report = result["report"]
    brief = report["executor_brief"]
    entry = report["niche_ranking"][0]

    # Concept/audience seeded from the rank-1 niche entry, not the raw top
    # candidate (niche name + suggested_product).
    assert entry["niche"] == state["niche_catalog"][0]["niche"]
    assert brief["concept"]["niche"] == entry["niche"]
    assert brief["concept"]["title_stem"] == entry["suggested_product"]
    assert brief["audience"] == entry["niche"]
    # Price band seeded from the entry's attributed-evidence price.
    band = brief["price_band"]
    assert band["provenance"] == "derived"
    assert band["min"] == entry["price"] == 25.0
    assert band["max"] == entry["price"]
    assert band["median"] == entry["price"]
    assert band["currency"] == entry["currency"]
    # Other brief fields keep their current sources (no candidates here).
    assert brief["competition"]["candidate_count"] == 0
    assert brief["sellability"] is None


def test_niche_discovery_brief_unchanged_when_niche_ranking_empty():
    # Empty niche_ranking: the brief stays candidate-based (current behavior).
    state = {
        **NICHE_STATE,
        "niche_catalog": [],
        "candidates": [{
            "marketplace": "Gumroad",
            "title_stem": "plantillas notion para freelancers",
            "price": 12.0,
            "currency": "USD",
            "sellability": 5.0,
        }],
        "evidence": [],
    }
    result = generate_report(state)
    report = result["report"]
    assert report["niche_ranking"] == []
    brief = report["executor_brief"]
    assert brief["concept"]["title_stem"] == "plantillas notion para freelancers"
    assert brief["concept"]["niche"] == state["target_segment"]
    assert brief["audience"] == state["target_segment"]
    assert brief["sellability"] == 5.0
    assert not any("fell back" in warning for warning in brief["warnings"])


# ---------------------------------------------------------------------------
# End-to-end through the public graph interface (niche mode)
# ---------------------------------------------------------------------------

def test_graph_niche_mode_builds_ranking_end_to_end():
    from app.graph.research.graph import build_research_graph
    from app.nodes.research.report import NICHE_RANKING_TOP_N

    def fake_worker(state):
        task = state["current_task"]
        slug = _slug(f"{task['niche']}-{task['area']}")
        return {"evidence": [{
            "area": task["area"],
            "source": f"{slug}.test",
            "url": f"https://{slug}.test/result",
            "title": f"evidence for {task['niche']} ({task['area']})",
            "observation": (
                "Deterministic test observation long enough to be treated as "
                "usable evidence by downstream nodes."
            ),
            "collected_at": "2026-12-20T12:00:00+00:00",
            "confidence": "medium",
            "search_query": str(task["queries"]),
        }], "errors": []}

    graph = build_research_graph(worker=fake_worker)
    result = graph.invoke(
        {
            **NICHE_STATE,
            "thread_id": "thread-niche-1",
            "max_results_per_query": 2,
        },
        config={
            "configurable": {
                "thread_id": "thread-niche-1",
                "checkpoint_ns": "research",
            }
        },
    )

    report = result["report"]
    assert "niche_ranking" in report
    # Every catalog niche is ranked; the report keeps the top N.
    assert len(report["niche_ranking"]) == min(
        len(result["niche_catalog"]), NICHE_RANKING_TOP_N
    )
    areas = {item["area"] for item in report["evidence"]}
    assert areas == {"demand", "competition", "commercial"}
    criteria = [score["criterion"] for score in report["scores"]]
    assert criteria == ["demanda", "competencia", "comercial", "vendabilidad"]