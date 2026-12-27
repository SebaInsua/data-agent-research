"""Wave 6 T3 (research-wave-6, S1/S2): product page crawl + fact attachment
and the market_validation relevance gate.

Covers: flag gating (both flags default off → zero crawls), facts attached to
marketplace evidence, commercial-metadata merge (existing values win), the
crawl cap, URL dedup, the sacred never-raise rule, connector registration in
the worker, and the evaluator relevance gate (junk marketplace titles drop;
empty terms preserve everything — PRESERVE of the pre-gate behavior).
"""

import pytest

from app.nodes.research.evaluator import evaluate_opportunity
from app.nodes.research.worker import _connector_providers
from app.services.research import product_facts
from app.services.research.product_facts import (
    MAX_PRODUCT_CRAWLS,
    enrich_product_facts,
)


def _marketplace_item(url="https://gumroad.com/l/notion-plantilla", **commercial):
    metadata_commercial = {
        "marketplace": "Gumroad",
        "price": 10,
        "currency": None,
        "sales_count": None,
        "reviews_count": None,
    }
    metadata_commercial.update(commercial)
    return {
        "area": "commercial",
        "source": url,
        "url": url,
        "title": "Pack de plantillas de Notion",
        "observation": "Pack de plantillas de Notion para creadores de contenido.",
        "evidence_type": "commercial",
        "source_metadata": {"commercial": metadata_commercial},
    }


def _wire(monkeypatch, *, fetch_result="texto de la pagina", facts_result=None,
          page_flag="on", fact_flag="on"):
    """Wire fetch/extraction seams and return the fetch call log."""
    monkeypatch.setenv("RESEARCH_PAGE_EXTRACTION", page_flag)
    monkeypatch.setenv("RESEARCH_FACT_EXTRACTION", fact_flag)
    fetch_calls = []

    def _fetch(url):
        fetch_calls.append(url)
        if callable(fetch_result):
            return fetch_result(url)
        return fetch_result

    def _facts(text, market=None):
        if callable(facts_result):
            return facts_result(text, market)
        return facts_result

    monkeypatch.setattr(product_facts, "fetch_page_text", _fetch)
    monkeypatch.setattr(product_facts, "extract_facts", _facts)
    return fetch_calls


# --- flag gating (PRESERVE: flags default off → zero crawls) ----------------


def test_both_flags_off_short_circuits(monkeypatch):
    calls = _wire(monkeypatch, page_flag="", fact_flag="")
    evidence = [_marketplace_item()]
    assert enrich_product_facts(evidence, market="notion") == 0
    assert calls == []
    assert "facts" not in evidence[0]


def test_page_flag_off_skips_crawl(monkeypatch):
    calls = _wire(monkeypatch, page_flag="off", fact_flag="on")
    assert enrich_product_facts([_marketplace_item()], market="notion") == 0
    assert calls == []


def test_fact_flag_off_skips_crawl(monkeypatch):
    calls = _wire(monkeypatch, page_flag="on", fact_flag="off")
    assert enrich_product_facts([_marketplace_item()], market="notion") == 0
    assert calls == []


# --- happy path: facts attached + metadata merge ------------------------------


def test_facts_attached_and_missing_fields_merged(monkeypatch):
    fetch_calls = _wire(monkeypatch, facts_result={
        "price": 12, "currency": "USD", "rating": 4.5, "sales_count": 50,
        "title": "Pack de plantillas de Notion",
    })
    item = _marketplace_item()
    assert enrich_product_facts([item], market="notion") == 1
    assert fetch_calls == ["https://gumroad.com/l/notion-plantilla"]
    assert item["facts"]["rating"] == 4.5
    commercial = item["source_metadata"]["commercial"]
    assert commercial["price"] == 10  # existing value wins, not overwritten
    assert commercial["currency"] == "USD"  # None field filled
    assert commercial["sales_count"] == 50
    assert commercial["reviews_count"] is None  # not in facts → untouched


def test_flat_metadata_bucket_merged(monkeypatch):
    _wire(monkeypatch, facts_result={"currency": "ARS", "price": 99})
    item = _marketplace_item()
    item["source_metadata"] = {  # flat bucket (worker stores commercial flat)
        "marketplace": "Gumroad", "price": None, "currency": None,
    }
    assert enrich_product_facts([item], market="notion") == 1
    assert item["source_metadata"]["currency"] == "ARS"
    assert item["source_metadata"]["price"] == 99


def test_market_passed_to_extractor(monkeypatch):
    seen = {}

    def _facts(text, market=None):
        seen["market"] = market
        return {"price": 5}

    _wire(monkeypatch, facts_result=_facts)
    enrich_product_facts([_marketplace_item()], market="plantillas notion ar")
    assert seen["market"] == "plantillas notion ar"


# --- caps, dedup, skips --------------------------------------------------------


def test_cap_limits_distinct_urls(monkeypatch):
    calls = _wire(monkeypatch, facts_result={"price": 1})
    evidence = [
        _marketplace_item(url=f"https://gumroad.com/l/prod-{i}")
        for i in range(MAX_PRODUCT_CRAWLS + 2)
    ]
    enrich_product_facts(evidence, market="notion")
    assert len(calls) == MAX_PRODUCT_CRAWLS


def test_same_url_crawled_once(monkeypatch):
    calls = _wire(monkeypatch, facts_result={"price": 1})
    item_a = _marketplace_item()
    item_b = _marketplace_item()  # identical normalized URL
    enrich_product_facts([item_a, item_b], market="notion")
    assert len(calls) == 1


def test_non_marketplace_url_skipped(monkeypatch):
    calls = _wire(monkeypatch, facts_result={"price": 1})
    item = _marketplace_item(url="https://blog.ejemplo.com/articulo")
    assert enrich_product_facts([item], market="notion") == 0
    assert calls == []


# --- T6 fix: product targeting + junk-path filter ------------------------------


def test_login_page_not_crawled(monkeypatch):
    calls = _wire(monkeypatch, facts_result={"price": 1})
    item = _marketplace_item(url="https://hotmart.com/login/curso-reposteria")
    assert enrich_product_facts([item], market="notion") == 0
    assert calls == []


def test_root_page_not_crawled(monkeypatch):
    calls = _wire(monkeypatch, facts_result={"price": 1})
    item = _marketplace_item(url="https://hotmart.com/")
    assert enrich_product_facts([item], market="notion") == 0
    assert calls == []


def test_bare_language_prefix_not_crawled(monkeypatch):
    calls = _wire(monkeypatch, facts_result={"price": 1})
    item = _marketplace_item(url="https://hotmart.com/la")
    assert enrich_product_facts([item], market="notion") == 0
    assert calls == []


def test_product_page_crawled(monkeypatch):
    calls = _wire(monkeypatch, facts_result={"price": 1})
    item = _marketplace_item(
        url="https://hotmart.com/productos/curso-reposteria")
    assert enrich_product_facts([item], market="notion") == 1
    assert calls == ["https://hotmart.com/productos/curso-reposteria"]


def test_search_hit_on_marketplace_domain_not_crawled(monkeypatch):
    """Plain search results (evidence_type search_result) are not products."""
    calls = _wire(monkeypatch, facts_result={"price": 1})
    item = _marketplace_item()
    item["evidence_type"] = "search_result"
    item["source"] = "gumroad.com"
    assert enrich_product_facts([item], market="notion") == 0
    assert calls == []


def test_connector_source_crawled_even_without_commercial_type(monkeypatch):
    calls = _wire(monkeypatch, facts_result={"price": 1})
    item = _marketplace_item(url="https://payhip.com/b/abc123")
    item["evidence_type"] = "listing"
    item["source"] = "connector:payhip"
    assert enrich_product_facts([item], market="notion") == 1
    assert calls == ["https://payhip.com/b/abc123"]


def test_connector_evidence_type_crawled(monkeypatch):
    """Live wave 6 diagnosis: the worker tags connector items with
    evidence_type "connector" (not "commercial"), and gumroad items carry
    source "gumroad:discover" — both must still crawl."""
    calls = _wire(monkeypatch, facts_result={"price": 1})
    item = _marketplace_item()
    item["evidence_type"] = "connector"
    item["source"] = "gumroad:discover"
    assert enrich_product_facts([item], market="notion") == 1
    assert calls == ["https://gumroad.com/l/notion-plantilla"]


def test_response_schema_preserves_facts():
    """Wave 6 T6: /research/run serializes through response_model=
    ResearchResponse -> ResearchReport -> ResearchEvidence. Without a facts
    field on the schema model, every extracted fact was attached at runtime
    and stripped at the HTTP boundary (live diagnosis: 0 facts in four
    rounds while a direct in-process enrich attached ten)."""
    from datetime import datetime, timezone

    from app.schemas.research import ResearchEvidence

    item = ResearchEvidence(
        area="demand",
        source="gumroad:discover",
        url="https://gumroad.com/l/x",
        title="T",
        observation="O",
        collected_at=datetime.now(timezone.utc),
        facts={"price": 9.9, "claims": ["a"]},
    )
    dumped = item.model_dump()
    assert dumped["facts"] == {"price": 9.9, "claims": ["a"]}


def test_app_and_help_subdomains_not_crawled(monkeypatch):
    """S2 (research-wave-7): live r2b crawled help.*, app-vlc.*, sso.*,
    club.* and internal-pages.* pages and burned cap slots and fact budget
    on help-center articles and dashboards. App subdomains are never product
    pages regardless of path shape."""
    from app.services.research.product_facts import _is_product_url

    junk_urls = [
        "https://help.hotmart.com/es/section/25851794870285/mi-cuenta",
        "https://app-vlc.hotmart.com/reports",
        "https://sso.hotmart.com/login",
        "https://club.hotmart.com/oauth/login/",
        "https://help.etsy.com/hc/es/articles/115015672808-C%C3%B3mo-abrir",
        "https://internal-pages.hotmart.com/es/productos-digitales/crear-curso-online",
    ]
    for url in junk_urls:
        assert _is_product_url(url) is False, url


def test_marketplace_products_still_pass_after_host_filter(monkeypatch):
    """PRESERVE S2: real product pages on the same marketplaces must keep
    passing (hotmart marketplace path, gumroad creator page, etsy listing,
    itch.io game page, www.etsy.com)."""
    from app.services.research.product_facts import _is_product_url

    product_urls = [
        "https://hotmart.com/es/marketplace/productos/cotiza-tu-trabajo-electrico",
        "https://enigmavfx.gumroad.com/l/vfxblueprint",
        "https://www.etsy.com/listing/1234567890/plantilla-notion",
        "https://maiastudios.itch.io/eletricista-animated-free",
    ]
    for url in product_urls:
        assert _is_product_url(url) is True, url


def test_fetch_none_leaves_item_untouched(monkeypatch):
    _wire(monkeypatch, fetch_result=None)
    item = _marketplace_item()
    assert enrich_product_facts([item], market="notion") == 0
    assert "facts" not in item


# --- sacred never-raise rule ----------------------------------------------------


def test_extractor_exception_swallowed(monkeypatch):
    def _boom(text, market=None):
        raise RuntimeError("strata caido")

    _wire(monkeypatch, facts_result=_boom)
    item = _marketplace_item()
    assert enrich_product_facts([item], market="notion") == 0
    assert "facts" not in item


def test_fetch_exception_swallowed(monkeypatch):
    def _boom(url):
        raise OSError("connection reset")

    _wire(monkeypatch, fetch_result=_boom, facts_result={"price": 1})
    item = _marketplace_item()
    assert enrich_product_facts([item], market="notion") == 0


# --- connector registration (T3 wiring of T4) ----------------------------------


def test_new_connectors_registered_in_worker():
    names = {
        getattr(provider, "name", type(provider).__name__)
        for provider in _connector_providers()
    }
    assert {"hotmart", "etsy", "payhip", "itchio"} <= names


# --- evaluator relevance gate (market_validation path) -------------------------


def _commercial_evidence(marketplace, title, url):
    return {
        "area": "commercial",
        "source": url,
        "url": url,
        "title": title,
        "confidence": "high",
        "evidence_type": "commercial",
        "source_metadata": {
            "commercial": {
                "marketplace": marketplace,
                "price": 25,
                "currency": "USD",
                "sales_count": 100,
                "reviews_count": 10,
            }
        },
    }


def test_gate_drops_unrelated_candidate():
    """A marketplace title sharing no term with market/segment/objective
    never ranks (the r1 live run's 'VFX Blueprint' noise)."""
    evidence = [
        _commercial_evidence(
            "Gumroad", "Pack de plantillas de Notion para creadores",
            "https://gumroad.com/l/notion-pack",
        ),
        _commercial_evidence(
            "Gumroad", "VFX Blueprint Level Up Your CGI",
            "https://gumroad.com/l/vfx-blueprint",
        ),
    ]
    result = evaluate_opportunity({
        "evidence": evidence,
        "market": "plantillas notion para creadores de contenido",
        "target_segment": "creadores de contenido",
        "objective": "Validar la demanda de plantillas de Notion.",
    })
    stems = [candidate["title_stem"] for candidate in result["candidates"]]
    assert any("notion" in stem for stem in stems)
    assert not any("vfx" in stem for stem in stems)


def test_gate_empty_terms_preserve_all_candidates():
    """PRESERVE: without market/segment/objective text every candidate is
    kept (candidate_is_relevant with empty terms), exactly as pre-gate."""
    evidence = [
        _commercial_evidence(
            "Gumroad", "Pack de plantillas de Notion para creadores",
            "https://gumroad.com/l/notion-pack",
        ),
        _commercial_evidence(
            "Gumroad", "VFX Blueprint Level Up Your CGI",
            "https://gumroad.com/l/vfx-blueprint",
        ),
    ]
    result = evaluate_opportunity({"evidence": evidence})
    assert len(result["candidates"]) == 2

# --- Wave 7 T3 (research-wave-7, S3): numeric backfill -----------------------
# Gumroad renders the price server-side (product:price:amount meta tag) but
# trafilatura eats the JS widget, so the LLM sees no price; the connector's
# discover data-page already carries price/ratings in source_metadata. Both
# are deterministic observed values and backfill the LLM's None fields.


def test_meta_price_backfills_when_llm_returns_none(monkeypatch):
    calls = _wire(monkeypatch, facts_result=None)
    monkeypatch.setattr(
        product_facts, "meta_facts_for",
        lambda url: {"price": 79.0, "currency": "USD"},
    )
    evidence = [_marketplace_item()]
    assert enrich_product_facts(evidence) == 1
    assert evidence[0]["facts"]["price"] == 79.0
    assert evidence[0]["facts"]["currency"] == "USD"


def test_connector_metadata_backfills_facts(monkeypatch):
    calls = _wire(monkeypatch, facts_result=None)
    monkeypatch.setattr(product_facts, "meta_facts_for", lambda url: None)
    item = _marketplace_item(price=None, currency=None, reviews_count=12)
    item["source_metadata"]["product"] = {
        "rating_average": 4.8, "rating_count": 12}
    evidence = [item]
    assert enrich_product_facts(evidence) == 1
    facts = evidence[0]["facts"]
    assert facts.get("rating") == 4.8
    assert facts.get("reviews_count") == 12


def test_llm_value_wins_over_meta_backfill(monkeypatch):
    calls = _wire(monkeypatch, facts_result={"price": 10.0})
    monkeypatch.setattr(
        product_facts, "meta_facts_for",
        lambda url: {"price": 79.0, "currency": "USD"},
    )
    evidence = [_marketplace_item()]
    enrich_product_facts(evidence)
    # PRESERVE: existing LLM value wins; only None fields backfill.
    assert evidence[0]["facts"]["price"] == 10.0
    assert evidence[0]["facts"]["currency"] == "USD"


def test_no_numeric_anywhere_attaches_nothing(monkeypatch):
    calls = _wire(monkeypatch, facts_result=None)
    monkeypatch.setattr(product_facts, "meta_facts_for", lambda url: None)
    evidence = [_marketplace_item(price=None, currency=None, reviews_count=None)]
    assert enrich_product_facts(evidence) == 0
    assert "facts" not in evidence[0]


def test_backfilled_price_merges_into_commercial_bucket(monkeypatch):
    calls = _wire(monkeypatch, facts_result=None)
    monkeypatch.setattr(
        product_facts, "meta_facts_for",
        lambda url: {"price": 79.0, "currency": "USD"},
    )
    evidence = [_marketplace_item(price=None, currency=None)]
    enrich_product_facts(evidence)
    bucket = evidence[0]["source_metadata"]["commercial"]
    assert bucket["price"] == 79.0
