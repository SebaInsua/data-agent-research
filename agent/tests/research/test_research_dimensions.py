"""Phase 5 T1 (S1+S2+S3) — research dimensions R4/R3/R6 in the scoring pipeline.

- R4 (S2): real economics. PLATFORM_FEES documents public marketplace fees
  (Gumroad rate 0.10, fixed 0.0, provenance "derived"; wave 2 T1/S1 adds the
  documented Etsy/Hotmart/Kiwify/Payhip public rates, unknown-marketplace
  fallback unchanged); economics(candidate)
  computes net_after_fees and margin from the real observed price; the crude
  price/MARGIN_PRICE_CAP margin factor is replaced by clamp(margin, 0, 1).
  No price -> UNKNOWN_PRICE_MARGIN 0.5 fallback (provenance unavailable).
  Unknown marketplace fee -> provenance "unavailable", degraded margin
  contributes 0.0 (nothing fabricated).
- R3 (S1): feasibility(candidate, competition/saturation context) scores
  buildability 0-10 over measurable signals only (real price present,
  saturation level, multi-marketplace validation); complexity/tooling/time
  are declared as limitations, never fabricated.
- R6 (S3): audience_channels(evidence_items) scans channel keywords over
  title+observation+url; feeds the advisory audience_channel brief section.

All Candidate fields are additive (default None); the sellability formula
shape stays demand × competition_factor × margin_factor × legality × 10.
"""
import pytest

from app.nodes.research import evaluator
from app.nodes.research.candidate_scoring import (
    PLATFORM_FEES,
    UNKNOWN_PRICE_MARGIN,
    audience_channels,
    economics,
    feasibility,
    rank_candidates,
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


def _item(url, title, observation="evidence body long enough for filtering",
          commercial=None, source_type=None):
    item = {
        "area": "competitors",
        "source": url.split("/")[2],
        "url": url,
        "title": title,
        "observation": observation,
    }
    if source_type:
        item["source_type"] = source_type
    if commercial is not None:
        item["source_metadata"] = {"commercial": commercial}
    return item


# ---------------------------------------------------------------------------
# R4 (S2): PLATFORM_FEES — documented public fee constants
# ---------------------------------------------------------------------------

def test_platform_fees_documents_gumroad_public_fee():
    assert PLATFORM_FEES["gumroad"] == {"rate": 0.10, "fixed": 0.0}


# ---------------------------------------------------------------------------
# R4 (S2): economics() — real price + known fees, honest provenance
# ---------------------------------------------------------------------------

def test_economics_gumroad_known_fee_exact_numbers():
    candidate = {
        "marketplace": "Gumroad", "title_stem": "alpha",
        "price": 25.0, "currency": "USD",
    }
    result = economics(candidate)
    assert result == {
        "price": 25.0,
        "currency": "USD",
        "platform_fee_rate": 0.10,
        "net_after_fees": 22.5,
        "margin": 0.9,
        "cost_basis": 0.0,
        "provenance": "derived",
    }


def test_economics_unknown_marketplace_fee_is_unavailable_not_fabricated():
    # Wave 2 T1/S1 repoint: Etsy now has documented public fees, so the
    # "unknown marketplace" case uses a marketplace still outside PLATFORM_FEES
    # (MercadoLibre). Every assertion's intent is unchanged.
    candidate = {
        "marketplace": "MercadoLibre", "title_stem": "beta",
        "price": 30.0, "currency": "USD",
    }
    result = economics(candidate)
    # Price is real, but the fee is unknown: nothing is fabricated.
    assert result["price"] == 30.0
    assert result["platform_fee_rate"] is None
    assert result["net_after_fees"] is None
    assert result["margin"] is None
    assert result["cost_basis"] == 0.0
    assert result["provenance"] == "unavailable"


def test_economics_returns_none_when_price_is_none():
    candidate = {
        "marketplace": "Gumroad", "title_stem": "gamma", "price": None,
    }
    assert economics(candidate) is None


def test_economics_marketplace_lookup_is_case_insensitive():
    candidate = {
        "marketplace": "gumroad", "title_stem": "delta", "price": 10.0,
    }
    result = economics(candidate)
    assert result["provenance"] == "derived"
    assert result["platform_fee_rate"] == 0.10


def test_real_economics_replaces_crude_margin_factor_in_sellability():
    sat = {"duplicates_by_stem": {"alpha": 1}}
    # Gumroad price 25: margin = 0.9 -> 1.0*1.0*0.9*1.0*10 = 9.0.
    gumroad = {
        "marketplace": "Gumroad", "title_stem": "alpha", "price": 25.0,
        "sales_count": 500, "reviews_count": 2000,
    }
    assert sellability(gumroad, sat) == 9.0
    # MercadoLibre price known but fee unknown: degraded margin contributes
    # 0.0 (wave 2 T1/S1 repoint from Etsy, which now has documented fees).
    mercado_libre = {
        "marketplace": "MercadoLibre", "title_stem": "alpha", "price": 25.0,
        "sales_count": 500, "reviews_count": 2000,
    }
    assert sellability(mercado_libre, sat) == 0.0
    # No price: UNKNOWN_PRICE_MARGIN 0.5 fallback (provenance unavailable).
    no_price = {
        "marketplace": "Gumroad", "title_stem": "alpha", "price": None,
        "sales_count": 500, "reviews_count": 2000,
    }
    assert sellability(no_price, sat) == UNKNOWN_PRICE_MARGIN * 10


def test_economics_margin_never_exceeds_clamp_bounds():
    # Cost basis 0.0 and proportional fee keep margin in [0, 1]; the
    # margin_factor clamp must not distort any legitimate value.
    candidate = {
        "marketplace": "Gumroad", "title_stem": "alpha", "price": 5.0,
    }
    result = economics(candidate)
    assert 0.0 <= result["margin"] <= 1.0


# ---------------------------------------------------------------------------
# R3 (S1): feasibility() — measurable signals only, honest limitations
# ---------------------------------------------------------------------------

def test_feasibility_full_measurable_signal_score():
    candidate = {
        "marketplace": "Gumroad", "title_stem": "alpha", "price": 25.0,
    }
    context = {
        "saturation_level": "low",
        "duplicates_by_stem": {"alpha": 2},
    }
    result = feasibility(candidate, context)
    # base 5.0 + real price 2.0 + low saturation 2.0 + multi-marketplace 1.0
    assert result["score"] == 10.0
    assert len(result["factors"]) == 3
    assert result["limitations"] == [
        "complexity/tooling/time not observable from current sources"
    ]
    assert result["provenance"] == "derived"


def test_feasibility_high_saturation_penalizes():
    candidate = {
        "marketplace": "Gumroad", "title_stem": "beta", "price": None,
    }
    context = {
        "saturation_level": "high",
        "duplicates_by_stem": {"beta": 1},
    }
    result = feasibility(candidate, context)
    # base 5.0 - high saturation 2.0; no price and no multi-marketplace bonus.
    assert result["score"] == 3.0
    assert any("saturación" in factor.lower() for factor in result["factors"])


def test_feasibility_missing_context_stays_base_without_fabrication():
    candidate = {
        "marketplace": "Gumroad", "title_stem": "gamma", "price": 25.0,
    }
    result = feasibility(candidate, None)
    # Only the real-price signal applies: base 5.0 + 2.0.
    assert result["score"] == 7.0
    assert result["provenance"] == "derived"
    assert result["limitations"] == [
        "complexity/tooling/time not observable from current sources"
    ]


def test_feasibility_score_is_bounded_0_to_10():
    candidate = {
        "marketplace": "Gumroad", "title_stem": "delta", "price": 25.0,
    }
    context = {
        "saturation_level": "low",
        "duplicates_by_stem": {"delta": 3},
    }
    result = feasibility(candidate, context)
    assert 0.0 <= result["score"] <= 10.0


def test_rank_candidates_carries_feasibility_per_candidate():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso",
              commercial=_commercial("Gumroad", price=25.0, sales=100)),
    ]
    ranked = rank_candidates(evidence)
    candidate = ranked[0]
    assert "feasibility" in candidate
    assert candidate["feasibility"]["provenance"] == "derived"
    # One commercial URL -> saturation "low" -> base 5.0 + price 2.0 + low 2.0
    # (duplicates 1 -> no multi-marketplace bonus).
    assert candidate["feasibility"]["score"] == 9.0


# ---------------------------------------------------------------------------
# R6 (S3): audience_channels() — keyword scan, derived provenance
# ---------------------------------------------------------------------------

def test_audience_channels_scans_title_observation_and_url():
    evidence = [
        _item("https://www.reddit.com/r/reposteria", "Hilos de reposteria",
              observation="La comunidad pide recetas"),
        _item("https://tiktok.example/@pasteleros", "Recetas virales",
              observation="TikTok tutorial de tortas"),
        _item("https://blog.example/guia", "Guía de costeo",
              observation="Discutido en el foro de pasteleros"),
        _item("https://shop.example/p/1", "Producto",
              observation="Sin señal de canal"),
    ]
    result = audience_channels(evidence)
    names = {channel["name"]: channel["mentions"] for channel in result["channels"]}
    assert names["reddit"] == 1
    assert names["tiktok"] == 1
    assert names["forums"] == 1
    assert result["total_mentions"] == 3
    assert result["provenance"] == "derived"
    # Deterministic ordering: mentions desc, then name asc.
    assert result["channels"] == sorted(
        result["channels"], key=lambda c: (-c["mentions"], c["name"])
    )


def test_audience_channels_twitter_and_x_domain_keyword():
    evidence = [
        _item("https://x.com/pastelera", "Hilos de ventas",
              observation="Community selling"),
    ]
    result = audience_channels(evidence)
    assert result["channels"] == [{"name": "twitter/x", "mentions": 1}]
    assert result["total_mentions"] == 1


def test_audience_channels_without_signals_are_empty_not_fabricated():
    result = audience_channels([
        _item("https://shop.example/p/1", "Producto",
              observation="Sin canal mencion"),
    ])
    assert result["channels"] == []
    assert result["total_mentions"] == 0
    assert result["provenance"] == "derived"
    assert audience_channels([])["channels"] == []


def test_rank_candidates_carries_audience_channels_for_its_stem_evidence():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso de Repostería",
              commercial=_commercial("Gumroad", price=25.0, sales=100)),
        _item("https://reddit.com/r/reposteria", "Curso de Repostería",
              observation="Hilos pidiendo el curso", source_type="web"),
    ]
    ranked = rank_candidates(evidence)
    candidate = ranked[0]
    assert "audience_channels" in candidate
    names = [c["name"] for c in candidate["audience_channels"]["channels"]]
    assert names == ["reddit"]
    assert candidate["audience_channels"]["provenance"] == "derived"


def test_rank_candidates_carries_economics_with_honest_provenance():
    evidence = [
        _item("https://gumroad.example/p/1", "Curso",
              commercial=_commercial("Gumroad", price=25.0, sales=100)),
        _item("https://mercadolibre.example/p/2", "Otro",
              commercial=_commercial("MercadoLibre", price=25.0, sales=100)),
    ]
    ranked = rank_candidates(evidence)
    by_stem = {c["title_stem"]: c for c in ranked}
    assert by_stem["curso"]["economics"]["provenance"] == "derived"
    assert by_stem["curso"]["provenance"]["economics"] == "derived"
    assert by_stem["otro"]["economics"]["provenance"] == "unavailable"
    assert by_stem["otro"]["provenance"]["economics"] == "unavailable"


# ---------------------------------------------------------------------------
# Candidate schema: additive dimension fields with defaults
# ---------------------------------------------------------------------------

def test_candidate_dimension_fields_are_additive_with_defaults():
    from app.schemas.research import Candidate

    candidate = Candidate(marketplace="Gumroad", title_stem="curso",
                          sellability=5.0)
    assert candidate.economics is None
    assert candidate.feasibility is None
    assert candidate.audience_channels is None

    enriched = Candidate(
        marketplace="Gumroad", title_stem="curso", sellability=9.0,
        economics={"price": 25.0, "margin": 0.9, "provenance": "derived"},
        feasibility={"score": 9.0, "provenance": "derived"},
        audience_channels={"channels": [], "total_mentions": 0,
                           "provenance": "derived"},
    )
    assert enriched.economics["margin"] == 0.9
    assert enriched.feasibility["score"] == 9.0
    assert enriched.audience_channels["total_mentions"] == 0


# ---------------------------------------------------------------------------
# Evaluator passthrough: candidates carry the new dimensions
# ---------------------------------------------------------------------------

def test_evaluator_candidates_carry_phase5_dimensions():
    item = _item(
        "https://gumroad.example/p/curso", "Curso de Repostería",
        commercial=_commercial("Gumroad", price=25.0, currency="USD",
                               sales=500, reviews=2000),
    )
    result = evaluator.evaluate_opportunity({"evidence": [item]})
    candidate = result["candidates"][0]
    assert candidate["economics"]["provenance"] == "derived"
    assert candidate["economics"]["margin"] == pytest.approx(0.9)
    assert candidate["feasibility"]["provenance"] == "derived"
    assert isinstance(candidate["audience_channels"], dict)
    # Vendabilidad still uses the same formula shape with real-economics margin:
    # demand 1.0 * competition 1.0 * margin 0.9 * legality 1.0 * 10 = 9.0.
    assert candidate["sellability"] == 9.0
