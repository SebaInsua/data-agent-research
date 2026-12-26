"""Wave 2 T1 (S1) — PLATFORM_FEES multi-marketplace documented public fees.

S1 (odd/tasks/research-wave-2.md): PLATFORM_FEES only had Gumroad, so any
candidate priced on Etsy/Hotmart/Kiwify/Payhip received margin_factor 0.0 and
sellability collapsed. Rule under test: public documented fee constants exist
for the four marketplaces (same {rate, fixed} shape/semantics as Gumroad),
economics() marks them "derived" with a non-zero margin reflecting the
documented fee, Gumroad behavior is unchanged, and unknown marketplaces keep
their current fallback semantics (provenance "unavailable", margin 0.0).
"""
import pytest

from app.nodes.research.candidate_scoring import (
    PLATFORM_FEES,
    economics,
    rank_candidates,
    sellability,
)

NEW_MARKETPLACES = ("Etsy", "Hotmart", "Kiwify", "Payhip")


@pytest.mark.parametrize("marketplace", NEW_MARKETPLACES)
def test_platform_fees_documents_public_fees_for_new_marketplaces(marketplace):
    fees = PLATFORM_FEES[marketplace.lower()]
    assert isinstance(fees, dict)
    assert 0.0 < fees["rate"] <= 1.0
    assert fees["fixed"] >= 0.0


@pytest.mark.parametrize("marketplace", NEW_MARKETPLACES)
def test_economics_multi_marketplace_margin_is_derived_not_unavailable(marketplace):
    candidate = {"marketplace": marketplace, "title_stem": "alpha",
                 "price": 50.0, "currency": "USD"}
    result = economics(candidate)
    fees = PLATFORM_FEES[marketplace.lower()]
    # Same shape/semantics as the Gumroad entry: net = price*(1-rate) - fixed.
    net = round(50.0 * (1.0 - fees["rate"]) - fees["fixed"], 2)
    assert result["provenance"] == "derived"
    assert result["platform_fee_rate"] == fees["rate"]
    assert result["net_after_fees"] == net
    assert result["margin"] == pytest.approx(round(net / 50.0, 4))
    # The rule: margin no longer collapses for these marketplaces.
    assert result["margin"] > 0.0


def test_ranked_etsy_candidate_margin_factor_nonzero():
    evidence = [{
        "area": "competitors",
        "source": "etsy.com",
        "url": "https://etsy.com/listing/1",
        "title": "Plantilla notion para freelancers",
        "observation": "evidence body long enough for filtering",
        "source_metadata": {"commercial": {
            "marketplace": "Etsy", "price": 20.0, "currency": "USD",
            "sales_count": 100, "reviews_count": 50,
        }},
    }]
    ranked = rank_candidates(evidence)
    candidate = ranked[0]
    assert candidate["margin_factor"] > 0.0
    assert candidate["economics"]["provenance"] == "derived"
    assert candidate["provenance"]["economics"] == "derived"


def test_gumroad_fee_behavior_unchanged():
    # (b) PRESERVE: Gumroad keeps rate 0.10 / fixed 0.0 and its exact numbers.
    candidate = {"marketplace": "Gumroad", "title_stem": "alpha",
                 "price": 25.0, "currency": "USD"}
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
    sat = {"duplicates_by_stem": {"alpha": 1}}
    full = {"marketplace": "Gumroad", "title_stem": "alpha", "price": 25.0,
            "sales_count": 500, "reviews_count": 2000}
    assert sellability(full, sat) == 9.0


def test_unknown_marketplace_fallback_unchanged():
    # (c) PRESERVE: unknown marketplaces keep today's semantics — nothing
    # fabricated, degraded margin contributes 0.0.
    candidate = {"marketplace": "TiendaDesconocida", "title_stem": "beta",
                 "price": 25.0, "currency": "USD"}
    result = economics(candidate)
    assert result["provenance"] == "unavailable"
    assert result["platform_fee_rate"] is None
    assert result["net_after_fees"] is None
    assert result["margin"] is None
    sat = {"duplicates_by_stem": {"beta": 1}}
    full = {"marketplace": "TiendaDesconocida", "title_stem": "beta",
            "price": 25.0, "sales_count": 500, "reviews_count": 2000}
    assert sellability(full, sat) == 0.0