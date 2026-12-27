"""T1/T2 (S1, S2) — Sellability scoring (B3) and saturation metric (B4).

Candidate scoring over commercial evidence metadata
(`source_metadata.commercial`):
- build_candidates groups evidence by (marketplace, title stem) and keeps the
  max observed price/sales/reviews;
- saturation counts distinct commercial URLs and cross-marketplace duplicates;
- sellability is the deterministic composite 0-10 score;
- rank_candidates orders by score desc with a deterministic tiebreak and
  exposes the score components.

The evaluator wiring is additive: a "vendabilidad" score entry plus a
candidates list; the three existing area scores must not change.
"""

from app.nodes.research import evaluator
from app.nodes.research.candidate_scoring import (
    build_candidates,
    demand_signals,
    rank_candidates,
    saturation,
    sellability,
)


def _commercial(marketplace="Gumroad", price=None, currency=None,
                sales=None, reviews=None):
    return {
        "marketplace": marketplace,
        "price": price,
        "currency": currency,
        "sales_count": sales,
        "reviews_count": reviews,
    }


def _item(url, title, source=None, area="competitors", commercial=None,
          with_metadata=True):
    item = {
        "area": area,
        "source": source or url.split("/")[2],
        "url": url,
        "title": title,
        "observation": "evidence body long enough for filtering",
    }
    if with_metadata:
        item["source_metadata"] = {"commercial": commercial}
    return item


# ---------------------------------------------------------------------------
# build_candidates (S1)
# ---------------------------------------------------------------------------

def test_build_candidates_groups_and_keeps_max_observed_values():
    evidence = [
        _item(
            "https://gumroad.example/p/2", "CURSO DE REPOSTERÍA",
            commercial=_commercial("Gumroad", price=20.0, currency="ARS",
                                   sales=100, reviews=50),
        ),
        _item(
            "https://gumroad.example/p/1", "curso de reposteria",
            source="otro.dominio",
            commercial=_commercial("Gumroad", price=35.0, currency="USD",
                                   sales=500, reviews=2000),
        ),
    ]
    candidates = build_candidates(evidence)
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["marketplace"] == "Gumroad"
    assert candidate["title_stem"] == "curso de reposteria"
    assert candidate["price"] == 35.0
    assert candidate["currency"] == "USD"
    assert candidate["sales_count"] == 500
    assert candidate["reviews_count"] == 2000
    assert candidate["evidence_urls"] == [
        "https://gumroad.example/p/1",
        "https://gumroad.example/p/2",
    ]
    assert candidate["source_count"] == 2


def test_build_candidates_separates_marketplaces_and_stems():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso",
              commercial=_commercial("Gumroad")),
        _item("https://etsy.example/p/2", "Curso",
              commercial=_commercial("Etsy")),
        _item("https://gumroad.example/p/3", "Otro",
              commercial=_commercial("Gumroad")),
    ]
    assert len(build_candidates(evidence)) == 3


def test_build_candidates_title_stem_normalization_and_40_char_truncation():
    long_title = "Curso de Repostería — ¡Guía! " + "x" * 60
    evidence = [
        _item("https://gumroad.example/p/1", long_title,
              commercial=_commercial("Gumroad")),
        _item("https://gumroad.example/p/2",
              "curso de reposteria guia " + "x" * 60,
              commercial=_commercial("Gumroad")),
    ]
    candidates = build_candidates(evidence)
    assert len(candidates) == 1
    expected_stem = "curso de reposteria guia " + "x" * 15
    assert len(expected_stem) == 40
    assert candidates[0]["title_stem"] == expected_stem


def test_build_candidates_skips_items_without_commercial_marketplace():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso", commercial=None),
        _item("https://gumroad.example/p/2", "Curso",
              commercial=_commercial(marketplace=None)),
        _item("https://blog.example/p/3", "Curso", with_metadata=False),
        {"area": "demand", "url": "https://x.example/p/4", "title": "Curso"},
    ]
    assert build_candidates(evidence) == []
    assert build_candidates([]) == []


# ---------------------------------------------------------------------------
# saturation (S2 / B4)
# ---------------------------------------------------------------------------

def test_saturation_levels_boundaries_at_5_and_15():
    for count, expected_level in [
        (4, "low"), (5, "medium"), (15, "medium"), (16, "high"),
    ]:
        evidence = [
            _item(f"https://gumroad.example/p/{i}", f"Producto {i}",
                  commercial=_commercial("Gumroad"))
            for i in range(count)
        ]
        result = saturation(evidence)
        assert result["competition_index"] == count
        assert result["saturation_level"] == expected_level, \
            f"count={count}: expected {expected_level}, got {result['saturation_level']}"


def test_saturation_counts_cross_marketplace_duplicates():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso de Repostería",
              commercial=_commercial("Gumroad")),
        _item("https://etsy.example/p/2", "curso de reposteria",
              commercial=_commercial("Etsy")),
        _item("https://hotmart.example/p/3", "Otro producto",
              commercial=_commercial("Hotmart")),
    ]
    result = saturation(evidence)
    assert result["competition_index"] == 3
    assert result["saturation_level"] == "low"
    assert result["duplicates_by_stem"]["curso de reposteria"] == 2
    assert result["duplicates_by_stem"]["otro producto"] == 1


def test_saturation_empty_evidence():
    result = saturation([])
    assert result["competition_index"] == 0
    assert result["saturation_level"] == "low"
    assert result["duplicates_by_stem"] == {}


# ---------------------------------------------------------------------------
# sellability (S1 / B3) — exact deterministic numbers
# ---------------------------------------------------------------------------

def test_sellability_exact_numbers_single_marketplace():
    candidate = {
        "marketplace": "Gumroad", "title_stem": "alpha", "price": 25.0,
        "sales_count": 500, "reviews_count": 2000,
    }
    sat = {"duplicates_by_stem": {"alpha": 1}}
    # demand = min(1, 500/500 + 2000/2000) = 1.0; competition = 1.0;
    # margin from real economics (R4): Gumroad fee rate 0.10, cost basis 0.0
    # -> margin = (25*0.9 - 0)/25 = 0.9; legality = 1.0
    # -> 1.0*1.0*0.9*1.0*10 = 9.0
    assert sellability(candidate, sat) == 9.0


def test_sellability_duplicate_stem_halves_competition_factor():
    candidate = {
        "marketplace": "Gumroad", "title_stem": "alpha", "price": 25.0,
        "sales_count": 500, "reviews_count": 2000,
    }
    sat = {"duplicates_by_stem": {"alpha": 2}}
    # competition = 1/(1+(2-1)) = 0.5; margin 0.9 (Gumroad fee 0.10)
    # -> 1.0*0.5*0.9*1.0*10 = 4.5
    assert sellability(candidate, sat) == 4.5


def test_sellability_unknown_price_neutral_unknown_marketplace_penalized():
    candidate = {
        "marketplace": "TiendaDesconocida", "title_stem": "beta",
        "price": None, "sales_count": 500, "reviews_count": 2000,
    }
    sat = {"duplicates_by_stem": {"beta": 1}}
    # No price -> UNKNOWN_PRICE_MARGIN 0.5 fallback (provenance unavailable,
    # R4): demand 1.0 * competition 1.0 * margin 0.5 * legality 0.4 * 10 = 2.0
    assert sellability(candidate, sat) == 2.0


def test_sellability_missing_counts_treat_as_zero_demand():
    candidate = {
        "marketplace": "Etsy", "title_stem": "gamma", "price": 10.0,
        "sales_count": None, "reviews_count": None,
    }
    sat = {"duplicates_by_stem": {"gamma": 1}}
    assert sellability(candidate, sat) == 0.0


# ---------------------------------------------------------------------------
# rank_candidates (S1)
# ---------------------------------------------------------------------------

def test_rank_candidates_sorts_by_score_desc_with_stem_tiebreak():
    evidence = [
        _item("https://gumroad.example/p/beta", "Beta curso",
              commercial=_commercial("Gumroad", price=25.0, sales=500,
                                     reviews=2000)),
        _item("https://etsy.example/p/alpha", "Alpha curso",
              commercial=_commercial("Etsy", price=25.0, sales=500,
                                     reviews=2000)),
        _item("https://hotmart.example/p/gamma", "Gamma curso",
              commercial=_commercial("Hotmart", price=50.0, sales=500,
                                     reviews=2000)),
    ]
    ranked = rank_candidates(evidence)
    # beta (Gumroad, price 25): margin 0.9 from the documented Gumroad fee
    # (rate 0.10) -> 9.0. gamma (Hotmart, price 50): documented fee (wave 2
    # T1/S1, rate 0.099) -> margin 0.901 -> 9.0, tying beta; the tie is broken
    # by title_stem ascending ("beta curso" < "gamma curso"). alpha (Etsy,
    # price 25): documented fee (rate 0.095 + fixed 0.45) -> margin 0.8872
    # -> 8.9.
    assert [c["title_stem"] for c in ranked] == [
        "beta curso", "gamma curso", "alpha curso",
    ]
    top = ranked[0]
    assert top["sellability"] == 9.0
    assert top["demand"] == 1.0
    assert top["competition_factor"] == 1.0
    assert top["margin_factor"] == 0.9
    assert top["legality"] == 1.0
    # Every ranked candidate carries the score components for transparency.
    for candidate in ranked:
        assert {"demand", "competition_factor", "margin_factor",
                "legality", "sellability"} <= set(candidate)


def test_rank_candidates_empty_evidence():
    assert rank_candidates([]) == []


# ---------------------------------------------------------------------------
# Evaluator integration (T2 / S1): additive wiring
# ---------------------------------------------------------------------------

def test_evaluator_adds_vendabilidad_score_and_candidates_list():
    item = _item(
        "https://gumroad.example/p/curso", "Curso de Repostería",
        area="demand",
        commercial=_commercial("Gumroad", price=25.0, currency="USD",
                               sales=500, reviews=2000),
    )
    item["confidence"] = "high"
    item["geo_relevance"] = "target_market"
    result = evaluator.evaluate_opportunity({"evidence": [item]})

    criteria = [entry["criterion"] for entry in result["scores"]]
    assert criteria == ["demanda", "competencia", "problemas", "vendabilidad"]

    vendabilidad = result["scores"][-1]
    # Gumroad price 25: real-economics margin 0.9 (fee rate 0.10)
    # -> 1.0*1.0*0.9*1.0*10 = 9.0 (R4).
    assert vendabilidad["score"] == 9.0
    assert vendabilidad["evidence_count"] == 1
    assert vendabilidad["domains_count"] == 1
    assert "1" in vendabilidad["rationale"]
    assert "low" in vendabilidad["rationale"]

    assert len(result["candidates"]) == 1
    assert result["candidates"][0]["sellability"] == 9.0

    # Existing area scores unchanged for the same fixture:
    # demanda: 1 item, confidence high, target_market ->
    # coverage 1.0, quality 10.0 -> 0.4 + 6.0 = 6.4.
    scores = {entry["criterion"]: entry for entry in result["scores"]}
    assert scores["demanda"]["score"] == 6.4
    assert scores["demanda"]["evidence_count"] == 1
    assert scores["competencia"]["score"] == 0.0
    assert scores["problemas"]["score"] == 0.0


def test_evaluator_vendabilidad_is_mean_of_top_three_candidates():
    evidence = [
        _item("https://hotmart.example/p/gamma", "Gamma",
              commercial=_commercial("Hotmart", price=50.0, sales=500,
                                     reviews=2000)),  # documented fee 0.099 -> margin 0.901 -> 9.0
        _item("https://gumroad.example/p/alpha", "Alpha",
              commercial=_commercial("Gumroad", price=25.0, sales=500,
                                     reviews=2000)),  # margin 0.9 -> 9.0
        _item("https://kiwify.example/p/delta", "Delta",
              commercial=_commercial("Kiwify", price=10.0, sales=100,
                                     reviews=400)),   # documented fee 0.0999 -> demand 0.4 x margin 0.9 -> 3.6
        _item("https://etsy.example/p/omega", "Omega",
              commercial=_commercial("Etsy", sales=500, reviews=2000)),
              # no price -> UNKNOWN_PRICE_MARGIN 0.5 -> 5.0
    ]
    result = evaluator.evaluate_opportunity({"evidence": evidence})
    vendabilidad = result["scores"][-1]
    assert vendabilidad["criterion"] == "vendabilidad"
    # top-3: 9.0, 9.0, 5.0 -> mean 23.0/3 = 7.6666... -> 7.7
    assert vendabilidad["score"] == 7.7
    assert vendabilidad["evidence_count"] == 4
    # distinct marketplaces among candidates: Gumroad, Hotmart, Kiwify, Etsy
    assert vendabilidad["domains_count"] == 4
    assert len(result["candidates"]) == 4


def test_evaluator_without_commercial_evidence_scores_zero_and_empty_candidates():
    result = evaluator.evaluate_opportunity({"evidence": []})
    vendabilidad = result["scores"][-1]
    assert vendabilidad["score"] == 0.0
    assert vendabilidad["evidence_count"] == 0
    assert vendabilidad["domains_count"] == 0
    assert result["candidates"] == []


# ---------------------------------------------------------------------------
# Report passthrough and schema (T2): additive only
# ---------------------------------------------------------------------------

def test_report_passes_candidates_through_from_state():
    from app.nodes.research.report import generate_report

    state = {
        "research_id": "r-1", "market": "M", "target_segment": "S",
        "objective": "O", "evidence": [],
        "candidates": [{"marketplace": "Gumroad", "title_stem": "curso",
                        "sellability": 5.0}],
    }
    result = generate_report(state)
    assert result["report"]["candidates"] == state["candidates"]

    result_default = generate_report({
        "research_id": "r-2", "market": "M", "target_segment": "S",
        "objective": "O", "evidence": [],
    })
    assert result_default["report"]["candidates"] == []


def test_research_report_candidates_is_additive_with_defaults():
    from app.schemas.research import Candidate, ResearchReport

    base = dict(
        research_id="r-1", market="M", target_segment="S", objective="O",
        status="completed", executive_summary="s", evidence_count=0,
        scores=[], findings=[], limitations=[], evidence=[],
    )
    # Default keeps existing serialization valid.
    assert ResearchReport(**base).candidates == []

    candidate = Candidate(
        marketplace="Gumroad", title_stem="curso", price=25.0, currency="USD",
        sales_count=500, reviews_count=2000, sellability=5.0,
        evidence_urls=["https://gumroad.example/p/1"],
    )
    report_with = ResearchReport(**base, candidates=[candidate])
    assert report_with.candidates[0].sellability == 5.0


# ---------------------------------------------------------------------------
# T2 / S2 (B7): multi-marketplace validation — additive fields
# ---------------------------------------------------------------------------

def test_rank_candidates_exposes_multi_marketplace_validation():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso de Repostería",
              commercial=_commercial("Gumroad", price=25.0, sales=500,
                                     reviews=2000)),
        _item("https://etsy.example/p/2", "curso de reposteria",
              commercial=_commercial("Etsy", price=25.0, sales=500,
                                     reviews=2000)),
        _item("https://hotmart.example/p/3", "Otro producto",
              commercial=_commercial("Hotmart", price=25.0, sales=500,
                                     reviews=2000)),
    ]
    ranked = rank_candidates(evidence)
    by_stem = {c["title_stem"]: c for c in ranked}

    # Stem present in 2 distinct marketplaces -> validated in both.
    shared = by_stem["curso de reposteria"]
    assert shared["validated_marketplaces"] == 2
    assert shared["multi_marketplace_validated"] is True

    # Single marketplace -> not multi-marketplace validated.
    single = by_stem["otro producto"]
    assert single["validated_marketplaces"] == 1
    assert single["multi_marketplace_validated"] is False


def test_candidate_schema_validation_fields_are_additive_with_defaults():
    from app.schemas.research import Candidate

    candidate = Candidate(marketplace="Gumroad", title_stem="curso",
                          sellability=5.0)
    assert candidate.validated_marketplaces == 1
    assert candidate.multi_marketplace_validated is False


def test_evaluator_vendabilidad_rationale_mentions_validated_count():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso",
              commercial=_commercial("Gumroad", price=25.0, sales=500,
                                     reviews=2000)),
        _item("https://etsy.example/p/2", "Curso",
              commercial=_commercial("Etsy", price=25.0, sales=500,
                                     reviews=2000)),
        _item("https://hotmart.example/p/3", "Otro",
              commercial=_commercial("Hotmart", price=25.0, sales=500,
                                     reviews=2000)),
    ]
    result = evaluator.evaluate_opportunity({"evidence": evidence})
    vendabilidad = result["scores"][-1]
    # 3 candidates: "curso" sold in Gumroad + Etsy (2 validated),
    # "otro" only in Hotmart -> 2/3 validated in 2+ marketplaces.
    assert "2/3 candidatos validados en 2+ marketplaces." \
        in vendabilidad["rationale"]


# ---------------------------------------------------------------------------
# Fase 3 / R5: honest provenance markers on candidates
# ---------------------------------------------------------------------------

def _gumroad_evidence_item(url, title, price, rating_count):
    """Gumroad connector-shaped evidence (real source_type + commercial)."""
    return {
        "area": "demand",
        "source": "gumroad:discover",
        "url": url,
        "title": title,
        "observation": "Gumroad evidence body long enough for filtering",
        "source_type": "gumroad",
        "source_metadata": {
            "is_synthetic": False,
            "commercial": {
                "marketplace": "Gumroad", "price": price, "currency": "USD",
                "sales_count": None, "reviews_count": rating_count,
            },
        },
    }


def test_rank_candidates_marks_provenance_real_derived_unavailable():
    evidence = [
        _gumroad_evidence_item("https://gumroad.com/l/real", "Curso Real",
                               price=20.0, rating_count=5),
        _item("https://etsy.example/p/derived", "Curso Derivado",
              commercial=_commercial("Etsy", price=30.0, sales=100,
                                     reviews=50)),
    ]
    ranked = rank_candidates(evidence)
    by_stem = {c["title_stem"]: c for c in ranked}

    real = by_stem["curso real"]
    assert real["provenance"]["price"] == "real"
    assert real["provenance"]["reviews_count"] == "real"
    # Gumroad has no sales count -> honestly unavailable, not observed-zero.
    assert real["provenance"]["sales_count"] == "unavailable"
    assert real["provenance"]["marketplace"] == "real"

    derived = by_stem["curso derivado"]
    assert derived["provenance"]["price"] == "derived"
    assert derived["provenance"]["sales_count"] == "derived"
    assert derived["provenance"]["reviews_count"] == "derived"
    assert derived["provenance"]["marketplace"] == "derived"


def test_gumroad_without_sales_scores_low_but_provenance_is_honest():
    evidence = [
        _gumroad_evidence_item("https://gumroad.com/l/nosales",
                               "Producto Sin Ventas", price=20.0,
                               rating_count=0),
    ]
    ranked = rank_candidates(evidence)
    # No observed demand (no sales, zero reviews) -> score 0.0, but the
    # provenance distinguishes "no observed demand" from "no demand".
    assert ranked[0]["sellability"] == 0.0
    assert ranked[0]["provenance"]["sales_count"] == "unavailable"
    assert ranked[0]["provenance"]["reviews_count"] == "real"


def test_candidate_provenance_schema_field_is_additive_with_default():
    from app.schemas.research import Candidate

    candidate = Candidate(marketplace="Gumroad", title_stem="curso",
                          sellability=5.0)
    assert candidate.provenance is None


# ---------------------------------------------------------------------------
# T1 / S2+S5: real demand signals feed the demand component, honest provenance
# ---------------------------------------------------------------------------

def _trends_item(average):
    """Trends connector-shaped evidence with a real interest number."""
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


def _wikipedia_item(total_views):
    """Wikipedia connector-shaped evidence with real pageview numbers."""
    return {
        "area": "demand",
        "source": "wikipedia_pageviews:Reposteria",
        "url": "https://es.wikipedia.org/wiki/Reposteria",
        "title": "Wikipedia pageviews: Reposteria",
        "observation": "Wikipedia evidence body long enough to filter",
        "source_type": "pageviews",
        "source_metadata": {
            "provider": "wikipedia_pageviews",
            "total_views": total_views,
        },
    }


def _degraded_demand_note(source_type, reason):
    """Degraded connector note (Trends 400 / Wikipedia 404-403 in this env)."""
    return {
        "area": "demand",
        "source": f"connector:{source_type}",
        "url": "",
        "title": f"{source_type}: unavailable",
        "observation": "source unavailable; no real data collected",
        "source_type": source_type,
        "data_mode": "degraded",
        "source_metadata": {
            "provider": source_type, "degraded": True, "reason": reason,
        },
    }


def _gumroad_total_item(url, title, total, price=25.0, sales=100, reviews=0):
    """Gumroad connector-shaped evidence carrying marketplace_total."""
    return {
        "area": "demand",
        "source": "gumroad:discover",
        "url": url,
        "title": title,
        "observation": "Gumroad evidence body long enough for filtering",
        "source_type": "gumroad",
        "source_metadata": {
            "provider": "gumroad",
            "marketplace_total": total,
            "commercial": {
                "marketplace": "Gumroad", "price": price, "currency": "USD",
                "sales_count": sales, "reviews_count": reviews,
            },
        },
    }


def test_demand_signals_extract_real_trends_and_wikipedia_numbers():
    signal = demand_signals([_trends_item(80.0), _wikipedia_item(5000)])
    assert signal["provenance"] == "real"
    assert signal["observed_count"] == 2
    # Trends 80/100 = 0.8 is the strongest observed signal.
    assert signal["value"] == 0.8


def test_demand_signals_degraded_sources_mark_degraded_and_contribute_zero():
    evidence = [
        _degraded_demand_note("trend_signal", "HTTPError"),
        _degraded_demand_note("pageviews", "wikipedia_pageviews_unavailable"),
    ]
    signal = demand_signals(evidence)
    assert signal["provenance"] == "degraded"
    assert signal["value"] == 0.0
    assert signal["observed_count"] == 0
    assert signal["degraded_sources"] == ["pageviews", "trend_signal"]


def test_demand_signals_without_demand_evidence_are_unavailable():
    plain = {
        "area": "demand", "url": "https://blog.example/d",
        "source_type": "web", "source_metadata": None,
    }
    signal = demand_signals([plain])
    assert signal["provenance"] == "unavailable"
    assert signal["value"] == 0.0


def test_demand_signals_numberless_search_items_contribute_nothing_fabricated():
    # Worker-tagged demand_signal search items carry no observed numbers;
    # S5 forbids fabricating a value from mere presence.
    item = {
        "area": "demand",
        "url": "https://trends.google.com/trends/explore?q=x",
        "source_type": "demand_signal",
        "source_metadata": None,
    }
    signal = demand_signals([item])
    assert signal["provenance"] == "unavailable"
    assert signal["value"] == 0.0


def test_rank_candidates_demand_component_includes_real_demand_signals():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso",
              commercial=_commercial("Gumroad", price=25.0, sales=100,
                                     reviews=0)),
        _trends_item(80.0),
    ]
    ranked = rank_candidates(evidence)
    candidate = ranked[0]
    # base demand 100/500 = 0.2 + observed 0.8 -> capped 1.0
    assert candidate["demand"] == 1.0
    assert candidate["provenance"]["demand_signal"] == "real"
    # 1.0 * 1.0 * 0.9 (margin from Gumroad fee 0.10) * 1.0 * 10 = 9.0
    assert candidate["sellability"] == 9.0


def test_degraded_demand_signals_contribute_no_fabricated_value():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso",
              commercial=_commercial("Gumroad", price=25.0, sales=100,
                                     reviews=0)),
        _degraded_demand_note("trend_signal", "HTTPError"),
    ]
    ranked = rank_candidates(evidence)
    candidate = ranked[0]
    # Demand stays at the observed base 0.2; the degraded source adds nothing.
    assert candidate["demand"] == 0.2
    assert candidate["provenance"]["demand_signal"] == "degraded"
    # 0.2 * 1.0 * 0.9 (Gumroad fee 0.10) * 1.0 * 10 = 1.8
    assert candidate["sellability"] == 1.8


def test_sellability_demand_signal_parameter_is_additive():
    candidate = {
        "marketplace": "Gumroad", "title_stem": "alpha", "price": 25.0,
        "sales_count": 100, "reviews_count": 0,
    }
    sat = {"duplicates_by_stem": {"alpha": 1}}
    # Without the parameter the base demand 0.2 stands: 0.2*1.0*0.9*1.0*10.
    assert sellability(candidate, sat) == 1.8
    # With a real signal 0.5: demand 0.7 -> 6.3.
    assert sellability(candidate, sat,
                       {"provenance": "real", "value": 0.5}) == 6.3
    # Degraded/unavailable signals contribute nothing.
    assert sellability(candidate, sat,
                       {"provenance": "degraded", "value": 0.0}) == 1.8


# ---------------------------------------------------------------------------
# T1 / S3+S5: Gumroad marketplace_total in the competition/saturation metric
# ---------------------------------------------------------------------------

def test_saturation_reports_observed_marketplace_totals_with_real_provenance():
    result = saturation([_gumroad_total_item("https://gumroad.com/l/1",
                                             "Curso", 421)])
    assert result["marketplace_totals_by_marketplace"] == {"Gumroad": 421}
    assert result["marketplace_total_provenance"] == "real"


def test_saturation_marketplace_totals_unavailable_without_observation():
    result = saturation([_item("https://gumroad.example/p/1", "Curso",
                               commercial=_commercial("Gumroad"))])
    assert result["marketplace_totals_by_marketplace"] == {}
    assert result["marketplace_total_provenance"] == "unavailable"


def test_observed_marketplace_total_penalizes_competition_factor():
    evidence = [_gumroad_total_item("https://gumroad.com/l/1", "Curso", 200)]
    ranked = rank_candidates(evidence)
    candidate = ranked[0]
    # duplicates 1 -> base competition 1.0; MARKETPLACE_TOTAL_CAP 200 ->
    # 200/(200+200) = 0.5 observed-breadth penalty.
    assert candidate["competition_factor"] == 0.5
    assert candidate["provenance"]["competition"] == "real"
    assert candidate["marketplace_total"] == 200
    # demand 100/500 = 0.2 * 0.5 * 0.9 (Gumroad fee 0.10) * 1.0 * 10 = 0.9
    assert candidate["sellability"] == 0.9


def test_without_marketplace_total_competition_factor_stays_derived():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso",
              commercial=_commercial("Gumroad", price=25.0, sales=100,
                                     reviews=0)),
    ]
    ranked = rank_candidates(evidence)
    candidate = ranked[0]
    assert candidate["competition_factor"] == 1.0
    assert candidate["provenance"]["competition"] == "derived"
    assert candidate["marketplace_total"] is None