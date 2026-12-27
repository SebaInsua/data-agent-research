"""Deterministic tests for the wave-6 marketplace connectors (T4 / S2).

Covers the four new commercial sources feeding the same evidence pipeline:
- HotmartConnector / EtsyConnector / PayhipConnector: URL-seeded via SearXNG
  (Hotmart has no keyword search — dead end B7; Etsy blocks direct search
  with 403+captcha; Payhip's discover page returns 403, probed live 2026),
- ItchioConnector: search-based (itch.io search is scrapeable),
- MARKETPLACE_DOMAINS additions in commercial_extraction.

All network access is mocked via the per-connector seams
(`_search_searxng`, `_fetch_html`, `_fetch_product`) so tests never hit the
network. Rules covered: evidence item shape, built queries (site: primary +
plain-domain fallback), cap of 8 items, isolated failures (a broken seam
degrades to a provenance-marked note and never raises), honest observations
("seeded from search; product page not yet extracted"), and no fabricated
numbers.
"""
from app.services.research.commercial_extraction import (
    MARKETPLACE_DOMAINS,
    extract_commercial_info,
)
from app.services.research.connectors.etsy import EtsyConnector
from app.services.research.connectors.hotmart import HotmartConnector
from app.services.research.connectors.itchio import ItchioConnector
from app.services.research.connectors.payhip import PayhipConnector


def sr_result(url, title="Producto de ejemplo", content=""):
    """One SearXNG JSON result entry (same shape the adapter parses)."""
    return {"url": url, "title": title, "content": content, "score": 1.0}


def seed_provider(provider_cls):
    """A seeder whose SearXNG seam returns two in-domain hits plus noise."""
    def fake_search(self, query):
        return [
            sr_result(f"https://www.{provider_cls.domain}/product/one",
                      title=f"Curso uno de {provider_cls.name}"),
            sr_result("https://www.youtube.com/watch?v=noise",
                      title="ruido fuera de dominio"),
            sr_result(f"https://{provider_cls.domain}/product/two",
                      title=f"Producto dos de {provider_cls.name}"),
        ]
    return fake_search


# ---------------------------------------------------------------------------
# S2: query construction for the URL-seeded connectors
# ---------------------------------------------------------------------------

def test_hotmart_query_is_site_scoped_with_segment_first():
    queries = HotmartConnector.build_queries(
        market="Emprendedores digitales", target_segment="repostería / panaderos"
    )
    assert queries[0] == "site:hotmart.com/es/marketplace/productos/ repostería"
    assert queries[1] == "site:hotmart.com repostería"
    assert queries[2] == "hotmart.com repostería"  # plain fallback (site: broke in live probe)


def test_hotmart_query_falls_back_to_market():
    queries = HotmartConnector.build_queries(market="gaming", target_segment=None)
    assert queries[0] == "site:hotmart.com/es/marketplace/productos/ gaming"


def test_etsy_and_payhip_queries_are_site_scoped():
    assert EtsyConnector.build_queries(
        market=None, target_segment="planner digital"
    )[0] == "site:etsy.com/listing/ planner digital"
    assert PayhipConnector.build_queries(
        market=None, target_segment="notion templates"
    )[0] == "site:payhip.com notion templates"


def test_seeders_without_terms_return_no_queries(monkeypatch):
    def fail_search(self, query):
        raise AssertionError("_search_searxng must not be called without terms")

    monkeypatch.setattr(HotmartConnector, "_search_searxng", fail_search)
    assert HotmartConnector().collect("demand") == []


# ---------------------------------------------------------------------------
# S2: evidence shape for the seeded connectors
# ---------------------------------------------------------------------------

def test_hotmart_seed_evidence_shape(monkeypatch):
    monkeypatch.setattr(HotmartConnector, "_search_searxng",
                        seed_provider(HotmartConnector))
    result = HotmartConnector().collect(
        "demand", market="repostería", target_segment="repostería"
    )
    assert len(result) == 2  # noise URL filtered out
    item = result[0]
    assert item["source"] == "connector:hotmart"
    assert item["source_type"] == "hotmart"
    assert item["evidence_type"] == "connector"
    assert item["data_mode"] is None  # real seed, not degraded
    assert item["url"] == "https://www.hotmart.com/product/one"
    assert item["title"] == "Curso uno de hotmart"
    meta = item["source_metadata"]
    assert meta["provider"] == "hotmart"
    assert meta["is_synthetic"] is False
    assert meta["seeded_from"] == "searxng"
    assert meta["commercial"]["marketplace"] == "Hotmart"
    # honest observation: page not extracted yet, no invented numbers
    assert "seeded from search" in item["observation"]
    assert "product page not yet extracted" in item["observation"]


def test_seeders_cap_at_eight_items(monkeypatch):
    for cls in (HotmartConnector, EtsyConnector, PayhipConnector):
        def fake_search(self, query, _cls=cls):
            return [
                sr_result(f"https://www.{_cls.domain}/p/{i}", title=f"Item {_cls.name} {i}")
                for i in range(12)
            ]

        monkeypatch.setattr(cls, "_search_searxng", fake_search)
        result = cls().collect("demand", target_segment="term")
        assert len(result) == 8


def test_hotmart_retries_with_plain_query_when_site_returns_nothing(monkeypatch):
    captured = []

    def fake_search(self, query):
        captured.append(query)
        if query.startswith("site:"):
            return []  # live probe 2026: site: operator returned off-domain junk
        return [sr_result("https://hotmart.com/curso-x", title="Curso X")]

    monkeypatch.setattr(HotmartConnector, "_search_searxng", fake_search)
    result = HotmartConnector().collect("demand", target_segment="repostería")
    assert captured == [
        "site:hotmart.com/es/marketplace/productos/ repostería",
        "site:hotmart.com repostería",
        "hotmart.com repostería",
    ]
    assert len(result) == 1
    assert result[0]["data_mode"] is None


def test_seeders_degrade_when_searxng_fails(monkeypatch):
    def broken_search(self, query):
        raise RuntimeError("SearXNG unreachable")

    monkeypatch.setattr(HotmartConnector, "_search_searxng", broken_search)
    result = HotmartConnector().collect("demand", target_segment="repostería")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert result[0]["source_metadata"]["degraded"] is True
    assert "no numbers are reported" in result[0]["observation"]


def test_seeders_degrade_when_no_in_domain_hits(monkeypatch):
    def off_domain_search(self, query):
        return [sr_result("https://example.com/whatever", title="ajeno")]

    monkeypatch.setattr(PayhipConnector, "_search_searxng", off_domain_search)
    result = PayhipConnector().collect("demand", target_segment="notion")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert result[0]["source_metadata"]["reason"] == "payhip_no_results"


# ---------------------------------------------------------------------------
# S2: Hotmart optional best-effort page fetch (cheap; failures keep the seed)
# ---------------------------------------------------------------------------

def test_hotmart_page_fetch_enriches_observed_price(monkeypatch):
    monkeypatch.setattr(HotmartConnector, "_search_searxng",
                        seed_provider(HotmartConnector))
    monkeypatch.setattr(
        HotmartConnector, "_fetch_product",
        lambda self, url: {"title": "Curso uno de hotmart", "price": 29.9,
                           "currency": "BRL"},
    )
    result = HotmartConnector().collect("demand", target_segment="repostería")
    item = result[0]
    assert item["source_metadata"]["commercial"]["price"] == 29.9
    assert "29.9" in item["observation"]


def test_hotmart_page_fetch_failure_keeps_seed_item(monkeypatch):
    monkeypatch.setattr(HotmartConnector, "_search_searxng",
                        seed_provider(HotmartConnector))

    def broken_fetch(self, url):
        raise RuntimeError("403 Client Error")

    monkeypatch.setattr(HotmartConnector, "_fetch_product", broken_fetch)
    result = HotmartConnector().collect("demand", target_segment="repostería")
    assert len(result) == 2  # seed items survive the fetch failure
    assert result[0]["data_mode"] is None
    assert result[0]["source_metadata"]["commercial"]["price"] is None


def test_etsy_never_fetches_product_pages(monkeypatch):
    # Etsy serves 403+captcha to scrapers (documented dead end): seeds only.
    monkeypatch.setattr(EtsyConnector, "_search_searxng",
                        seed_provider(EtsyConnector))
    assert not hasattr(EtsyConnector, "_fetch_product")
    result = EtsyConnector().collect("demand", target_segment="planner")
    assert len(result) == 2
    assert result[0]["source_metadata"]["commercial"]["marketplace"] == "Etsy"


# ---------------------------------------------------------------------------
# S2: itch.io search-based connector
# ---------------------------------------------------------------------------

ITCH_FIXTURE = """
<html><body>
<div data-game_id="1" class="game_cell"><div class="game_cell_data">
<div class="game_title"><a class="title game_link" href="https://centralgames.itch.io/asset-pack-1">Asset Pack 1</a><div class="price_tag meta_tag" title="Pay $5 or more"><div class="price_value">$5</div></div></div>
<div class="game_author"><a href="https://centralgames.itch.io">Central Games</a></div>
</div></div>
<div data-game_id="2" class="game_cell"><div class="game_cell_data">
<div class="game_title"><a class="title game_link" href="https://indie.itch.io/free-ui">Free UI Kit</a></div>
<div class="game_author"><a href="https://indie.itch.io">Indie Dev</a></div>
</div></div>
</body></html>
"""


def test_itchio_parses_search_results(monkeypatch):
    monkeypatch.setattr(ItchioConnector, "_fetch_html",
                        lambda self, query: ITCH_FIXTURE)
    result = ItchioConnector().collect("demand", target_segment="rpg assets")
    assert len(result) == 2
    item = result[0]
    assert item["source"] == "connector:itchio"
    assert item["source_type"] == "itchio"
    assert item["data_mode"] is None
    assert item["title"] == "Asset Pack 1"
    assert item["url"] == "https://centralgames.itch.io/asset-pack-1"
    meta = item["source_metadata"]
    assert meta["commercial"]["marketplace"] == "itch.io"
    assert meta["commercial"]["price"] == 5.0
    assert meta["product"]["creator"] == "Central Games"
    # second item has no price: never fabricate one
    assert result[1]["source_metadata"]["commercial"]["price"] is None


def test_itchio_query_uses_first_segment_entry(monkeypatch):
    captured = {}

    def fake_fetch(self, query):
        captured["query"] = query
        return ITCH_FIXTURE

    monkeypatch.setattr(ItchioConnector, "_fetch_html", fake_fetch)
    ItchioConnector().collect(
        "demand", market="gaming",
        target_segment="cocineros caseros / food trucks / dueños de restaurantes",
    )
    assert captured["query"] == "cocineros caseros"


def test_itchio_parses_reordered_attributes(monkeypatch):
    # Live probe (2026): itch.io rotates attribute order between responses —
    # sometimes href follows data-label/data-action instead of class. The
    # parser must not depend on attribute order.
    fixture = (
        '<html><body><div data-game_id="9" class="game_cell">'
        '<div class="game_cell_data">'
        '<div class="game_title"><a class="title game_link" '
        'data-label="game:9:title" data-action="game_grid" '
        'href="https://x.itch.io/pack">Rotated Pack</a>'
        '<div class="price_tag meta_tag" title="Pay $7 or more">'
        '<div class="price_value">$7</div></div></div>'
        '<div class="game_author"><a href="https://x.itch.io" '
        'data-label="user:9">X Dev</a></div>'
        '</div></div></body></html>'
    )
    monkeypatch.setattr(ItchioConnector, "_fetch_html",
                        lambda self, query: fixture)
    result = ItchioConnector().collect("demand", target_segment="assets")
    assert len(result) == 1
    assert result[0]["title"] == "Rotated Pack"
    assert result[0]["url"] == "https://x.itch.io/pack"
    assert result[0]["source_metadata"]["commercial"]["price"] == 7.0
    assert result[0]["source_metadata"]["product"]["creator"] == "X Dev"


def test_itchio_unescapes_title_entities(monkeypatch):
    # Live probe (2026): itch.io titles carry HTML entities (&#039;);
    # evidence titles must show the real text, not raw entities.
    fixture = (
        '<html><body><div class="game_cell"><div class="game_cell_data">'
        '<div class="game_title"><a class="title game_link" '
        'href="https://x.itch.io/p">RPG Pack &#039;Castle&#039;</a></div>'
        '</div></div></body></html>'
    )
    monkeypatch.setattr(ItchioConnector, "_fetch_html",
                        lambda self, query: fixture)
    result = ItchioConnector().collect("demand", target_segment="assets")
    assert result[0]["title"] == "RPG Pack 'Castle'"


def test_itchio_caps_at_eight_items(monkeypatch):
    cells = "".join(
        f'<div data-game_id="{i}" class="game_cell"><div class="game_cell_data">'
        f'<div class="game_title"><a class="title game_link" '
        f'href="https://x{i}.itch.io/game-{i}">Game {i}</a></div>'
        f'<div class="game_author"><a href="https://x{i}.itch.io">Creator {i}</a></div>'
        f'</div></div>'
        for i in range(12)
    )
    monkeypatch.setattr(ItchioConnector, "_fetch_html",
                        lambda self, query: f"<html><body>{cells}</body></html>")
    result = ItchioConnector().collect("demand", target_segment="assets")
    assert len(result) == 8


def test_itchio_degrades_on_network_error(monkeypatch):
    def broken_fetch(self, query):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(ItchioConnector, "_fetch_html", broken_fetch)
    result = ItchioConnector().collect("demand", target_segment="assets")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert "no numbers are reported" in result[0]["observation"]


def test_itchio_degrades_on_empty_results(monkeypatch):
    monkeypatch.setattr(ItchioConnector, "_fetch_html",
                        lambda self, query: "<html><body><p>sin resultados</p></body></html>")
    result = ItchioConnector().collect("demand", target_segment="assets")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert result[0]["source_metadata"]["reason"] == "itchio_no_results"


def test_itchio_no_query_returns_empty(monkeypatch):
    def fail_fetch(self, query):
        raise AssertionError("_fetch_html should not be called without terms")

    monkeypatch.setattr(ItchioConnector, "_fetch_html", fail_fetch)
    assert ItchioConnector().collect("demand") == []


# ---------------------------------------------------------------------------
# S2: MARKETPLACE_DOMAINS additions (only additions; existing entries intact)
# ---------------------------------------------------------------------------

def test_marketplace_domains_wave6_additions():
    assert MARKETPLACE_DOMAINS["hotmart.com"] == "Hotmart"
    assert MARKETPLACE_DOMAINS["etsy.com"] == "Etsy"
    assert MARKETPLACE_DOMAINS["payhip.com"] == "Payhip"
    assert MARKETPLACE_DOMAINS["itch.io"] == "itch.io"


def test_marketplace_extraction_recovers_new_domains():
    assert extract_commercial_info("", "https://itch.io/game/asset-pack")["marketplace"] == "itch.io"
    assert extract_commercial_info("", "https://payhip.com/b/abc123")["marketplace"] == "Payhip"
    assert extract_commercial_info("", "https://product.hotmart.com/checkout/x")["marketplace"] == "Hotmart"
    # PRESERVE: pre-existing mapping untouched
    assert MARKETPLACE_DOMAINS["gumroad.com"] == "Gumroad"
    assert extract_commercial_info(
        "", "https://datadesignstudio.gumroad.com/l/x")["marketplace"] == "Gumroad"

# --- Wave 7 T4 (research-wave-7, S4): product-path seed queries --------------
# Residual R4: the `site:hotmart.com <terms>` ladder returned marketing and
# help pages instead of marketplace products. A path-pattern seed
# (site:hotmart.com/es/marketplace/productos/, site:etsy.com/listing/) gives
# SearXNG the product URL shape directly; engines without path support return
# zero and the ladder falls through.


def test_hotmart_ladder_leads_with_product_path_seed():
    queries = HotmartConnector.build_queries(
        market="hojas de calculo y facturas", target_segment="electricistas")
    assert queries, "ladder vacía"
    assert queries[0].startswith("site:hotmart.com/es/marketplace/productos/")
    # PRESERVE: broad site: form and plain-domain fallback still present.
    assert any(q.startswith("site:hotmart.com ") for q in queries)
    assert any(q.startswith("hotmart.com ") for q in queries)


def test_etsy_ladder_leads_with_listing_seed():
    queries = EtsyConnector.build_queries(
        market="plantillas de facturas", target_segment="plomeros")
    assert queries, "ladder vacía"
    assert queries[0].startswith("site:etsy.com/listing/")
    # PRESERVE: broad site: form and plain-domain fallback still present.
    assert any(q.startswith("site:etsy.com ") for q in queries)
    assert any(q.startswith("etsy.com ") for q in queries)


def test_marketplace_connectors_ladder_empty_without_terms():
    assert HotmartConnector.build_queries(market="", target_segment="") == []
    assert EtsyConnector.build_queries(market="", target_segment="") == []
