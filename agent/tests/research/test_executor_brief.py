"""Deterministic tests for the executor handoff brief (Fase 4 / R2 / S1-S5).

The brief turns a research report into a build-ready handoff for the executor
agent. Measured fields (price band, competition, demand) carry provenance
(real/derived/unavailable) and are never invented; advisory fields
(differentiation, mvp_scope, success_criteria) are explicitly marked as
recommendations, not measured data.
"""
from app.services.research.executor_brief import (
    build_executor_brief,
    render_brief_markdown,
)


def gumroad_evidence(price, total, rating_avg, rating_count, name):
    return {
        "area": "demand",
        "source": "gumroad:discover",
        "url": f"https://example.gumroad.com/l/{name}",
        "title": name,
        "observation": f"Gumroad: {name}",
        "collected_at": "2026-12-20T00:00:00Z",
        "confidence": "medium",
        "source_type": "gumroad",
        "evidence_type": "connector",
        "data_mode": None,
        "source_metadata": {
            "provider": "gumroad",
            "is_synthetic": False,
            "marketplace_total": total,
            "product": {
                "price": price,
                "currency": "usd",
                "rating_average": rating_avg,
                "rating_count": rating_count,
                "name": name,
            },
        },
    }


def demand_signal_evidence():
    return {
        "area": "demand",
        "source": "search",
        "url": "https://reddit.com/r/reposteria",
        "title": "foro reposteria",
        "observation": "muchos preguntan cómo costear tortas",
        "collected_at": "2026-12-20T00:00:00Z",
        "confidence": "medium",
        "source_type": "demand_signal",
    }


def candidate(marketplace, title_stem, price, currency, sellability, reviews_count=0):
    return {
        "marketplace": marketplace,
        "title_stem": title_stem,
        "price": price,
        "currency": currency,
        "sales_count": None,
        "reviews_count": reviews_count,
        "sellability": sellability,
        "evidence_urls": ["https://example.gumroad.com/l/x"],
        "source_count": 1,
        "demand": 5,
        "competition_factor": 0.5,
        "margin_factor": 0.8,
        "legality": 1.0,
        "validated_marketplaces": 1,
        "multi_marketplace_validated": False,
    }


def rich_report():
    return {
        "research_id": "r1",
        "market": "gumroad",
        "target_segment": "reposteria",
        "objective": "encontrar un producto digital de reposteria",
        "status": "completed",
        "evidence_count": 3,
        "scores": [],
        "findings": [],
        "limitations": [],
        "candidates": [candidate("gumroad", "sistema_costeo_reposteria", 39.0, "usd", 7.2)],
        "evidence": [
            gumroad_evidence(39.0, 4, 0.0, 0, "SistemaCosteo"),
            gumroad_evidence(97.0, 4, 5.0, 1, "TallerCostos"),
            demand_signal_evidence(),
        ],
    }


# ---------------------------------------------------------------------------
# S1: measured fields with provenance, never invented
# ---------------------------------------------------------------------------

def test_price_band_from_real_gumroad_prices():
    brief = build_executor_brief(rich_report())
    band = brief["price_band"]
    assert band["provenance"] == "real"
    assert band["min"] == 39.0
    assert band["max"] == 97.0
    assert band["currency"] == "usd"
    assert band["sample_count"] == 2
    # median of [39.0, 97.0]
    assert band["median"] == 68.0


def test_competition_from_gumroad_marketplace_total():
    brief = build_executor_brief(rich_report())
    comp = brief["competition"]
    assert comp["provenance"] == "real"
    assert comp["gumroad_products"] == 4
    assert comp["candidate_count"] == 1


def test_demand_signals_collected_from_evidence():
    brief = build_executor_brief(rich_report())
    signals = brief["demand_signals"]
    assert isinstance(signals, list) and signals
    # the demand_signal evidence observation must appear
    assert any("costear tortas" in s for s in signals)


def test_concept_and_sellability_from_top_candidate():
    brief = build_executor_brief(rich_report())
    assert brief["concept"]["title_stem"] == "sistema_costeo_reposteria"
    assert brief["concept"]["marketplace"] == "gumroad"
    assert brief["concept"]["niche"] == "reposteria"
    assert brief["audience"] == "reposteria"
    assert brief["sellability"] == 7.2


# ---------------------------------------------------------------------------
# S2: advisory fields explicitly marked, not presented as data
# ---------------------------------------------------------------------------

def test_advisory_fields_present_and_marked():
    brief = build_executor_brief(rich_report())
    assert isinstance(brief["differentiation"], list) and brief["differentiation"]
    assert isinstance(brief["mvp_scope"], dict) and brief["mvp_scope"]
    assert isinstance(brief["success_criteria"], list) and brief["success_criteria"]
    # an explicit advisory note distinguishes recommendations from measured data
    note = brief["provenance"]["advisory_note"]
    assert "advisory" in note.lower() or "recomendaci" in note.lower()


# ---------------------------------------------------------------------------
# S5: no candidates / no commercial evidence -> unavailable, never invented
# ---------------------------------------------------------------------------

def test_no_candidates_marks_price_unavailable():
    report = rich_report()
    report["candidates"] = []
    report["evidence"] = []  # no gumroad, no demand signal
    brief = build_executor_brief(report)
    assert brief["price_band"]["provenance"] == "unavailable"
    assert brief["price_band"]["min"] is None
    assert brief["price_band"]["max"] is None
    assert brief["competition"]["provenance"] != "real"
    assert brief["sellability"] is None
    # advisory sections still present (guidance is not data)
    assert brief["differentiation"]


def test_empty_report_does_not_crash():
    brief = build_executor_brief({})
    assert brief["price_band"]["provenance"] == "unavailable"
    assert brief["concept"]["niche"] == ""


# ---------------------------------------------------------------------------
# Phase 5 T1 (S3 / R6): audience_channel advisory section, derived provenance
# ---------------------------------------------------------------------------

def test_audience_channel_section_is_advisory_and_derived():
    brief = build_executor_brief(rich_report())
    section = brief["audience_channel"]
    # The rich_report evidence mentions reddit (url) and a forum (title).
    assert section["provenance"] == "derived"
    names = [channel["name"] for channel in section["channels"]]
    assert "reddit" in names
    assert "forums" in names
    assert section["total_mentions"] >= 2
    assert section["top_channels"] == [c["name"] for c in section["channels"]][:3]
    # Advisory marker: the section is a recommendation, not measured data.
    assert "derivado" in section["advisory"].lower()


def test_audience_channel_without_signals_is_empty_not_fabricated():
    report = rich_report()
    report["evidence"] = [
        {"area": "demand", "url": "https://shop.example/p/1",
         "title": "Producto", "observation": "sin senal de canal"},
    ]
    brief = build_executor_brief(report)
    section = brief["audience_channel"]
    assert section["channels"] == []
    assert section["total_mentions"] == 0
    assert section["provenance"] == "derived"


def test_audience_channel_markdown_rendering_is_present():
    brief = build_executor_brief(rich_report())
    md = render_brief_markdown(brief)
    assert "audiencia" in md.lower()
    assert "reddit" in md.lower()


# ---------------------------------------------------------------------------
# S3: markdown rendering for the executor agent
# ---------------------------------------------------------------------------

def test_render_brief_markdown_includes_key_sections():
    brief = build_executor_brief(rich_report())
    md = render_brief_markdown(brief)
    assert isinstance(md, str) and md
    assert "reposteria" in md
    assert "39" in md  # a real price appears in the rendered brief
    # rendered brief must not fabricate a price band when unavailable
    md_empty = render_brief_markdown(build_executor_brief({"candidates": [], "evidence": []}))
    assert "unavailable" in md_empty.lower() or "no disponible" in md_empty.lower()


# ---------------------------------------------------------------------------
# Wave 1 T4 (S1): relevance-filtered concept pick with fallback + warning
# ---------------------------------------------------------------------------

RELEVANCE_FALLBACK_WARNING = (
    "ningún candidate coincidió con los términos de relevancia; "
    "fallback al top sin filtrar"
)


def gastronomy_report():
    """Gastronomy request whose TOP global candidate is an irrelevant
    Catalan marketplace item (observed failure, job 137551c9). The second
    candidate is relevant to the request."""
    return {
        "research_id": "r-g1",
        "market": "Gastronomia",
        "target_segment": "cocineros caseros",
        "objective": "producto digital para cocineros caseros",
        "limitations": [],
        "candidates": [
            candidate("MercadoLibre", "mercat de sant jordi barcelona", 15.0, "eur", 8.0),
            candidate("Gumroad", "menu semanal para cocineros caseros", 20.0, "usd", 6.5),
        ],
        "evidence": [],
    }


def test_brief_concept_from_relevant_candidate_when_top_is_irrelevant():
    report = gastronomy_report()
    brief = build_executor_brief(report)
    # Concept/sellability come from the top RELEVANT candidate, not the
    # unfiltered global top.
    assert brief["concept"]["title_stem"] == "menu semanal para cocineros caseros"
    assert brief["concept"]["marketplace"] == "Gumroad"
    assert brief["concept"]["niche"] == "cocineros caseros"
    assert brief["sellability"] == 6.5
    # No fallback warning when a relevant candidate exists.
    assert brief["warnings"] == []
    # The report's candidates list is never modified: the filter is
    # brief-side only (ranking already filters internally).
    assert report["candidates"][0]["title_stem"] == "mercat de sant jordi barcelona"
    assert len(report["candidates"]) == 2


def test_brief_falls_back_to_unfiltered_top_with_warning_when_all_irrelevant():
    report = gastronomy_report()
    report["candidates"] = [
        candidate("MercadoLibre", "mercat de sant jordi barcelona", 15.0, "eur", 8.0),
        candidate("eBay", "cartas de presentacion para recursos humanos", 5.0, "eur", 7.0),
    ]
    brief = build_executor_brief(report)
    # R3-001 escape hatch: the filter never dead-ends — fall back to the
    # unfiltered top and say so in the warnings.
    assert brief["concept"]["title_stem"] == "mercat de sant jordi barcelona"
    assert brief["sellability"] == 8.0
    assert brief["warnings"] == [RELEVANCE_FALLBACK_WARNING]


def test_brief_without_candidates_emits_no_relevance_warning():
    report = gastronomy_report()
    report["candidates"] = []
    brief = build_executor_brief(report)
    # Nothing to filter: no warning, concept stays empty (honest).
    assert brief["warnings"] == []
    assert brief["concept"]["title_stem"] == ""
    assert brief["concept"]["niche"] == "cocineros caseros"