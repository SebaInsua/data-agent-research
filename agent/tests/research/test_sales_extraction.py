"""T3 (S2.2): sales/reviews extraction where the page already shows them.

Audit baseline (root cause item 5): `sales_count` is never captured by any
connector — hardcoded None at hotmart.py:227, gumroad.py:170, etsy.py:168,
payhip.py:159, itchio.py:192; hotmart_categories parses rating/totalReviews
already. Rule: real numbers ONLY when actually observed in fetched page
data; nothing fabricated; provenance stays "unavailable" when absent.

Per-connector verdicts pinned here:
- hotmart: product-page fetch parses observed reviews/sales markers.
- hotmart_categories: reviews already mapped; sales absent from the static
  payload (documented) -> stays None.
- gumroad: ratings count -> reviews_count (existing); sales mapped only when
  the discover payload actually exposes it.
- itchio: sales/ratings counts parsed when the search cells show them.
- etsy/payhip: documented-unavailable (blocked scrapers; no fetch infra);
  commercial numbers stay None.
"""
import html as html_lib
import json

from app.services.research.connectors import hotmart as hotmart_module
from app.services.research.connectors.etsy import EtsyConnector
from app.services.research.connectors.gumroad import GumroadProvider
from app.services.research.connectors.hotmart import HotmartConnector
from app.services.research.connectors.hotmart_categories import (
    HotmartCategoriesProvider,
)
from app.services.research.connectors.itchio import ItchioConnector
from app.services.research.connectors.payhip import PayhipConnector


def _search_hit(url, title):
    return {"url": url, "title": title}


def _seed_searxng(monkeypatch, cls, hits):
    monkeypatch.setattr(cls, "_search_searxng", lambda self, query: list(hits))


class _FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        return None


def _fake_get(html_text):
    return lambda *args, **kwargs: _FakeResponse(html_text)


# ---------------------------------------------------------------------------
# Rule 1: hotmart product page — observed reviews/sales are mapped
# ---------------------------------------------------------------------------

def test_hotmart_fetch_product_maps_observed_reviews_and_sales(monkeypatch):
    payload = {
        "props": {"pageProps": {"product": {
            "name": "Curso X", "totalReviews": 495, "salesCount": 1200,
        }},
        },
    }
    html = (
        "<html><body><title>Curso X</title>"
        '<script id="__NEXT_DATA__" type="application/json">'
        + json.dumps(payload)
        + "</script></body></html>"
    )
    monkeypatch.setattr(hotmart_module.requests, "get", _fake_get(html))
    page = HotmartConnector()._fetch_product(
        "https://www.hotmart.com/product/curso-x/REF1"
    )
    assert page["reviews_count"] == 495
    assert page["sales_count"] == 1200


def test_hotmart_visible_review_text_observed(monkeypatch):
    html = (
        "<html><body><title>Curso Y</title>"
        "<div>4.8 (1.234 valoraciones)</div></body></html>"
    )
    monkeypatch.setattr(hotmart_module.requests, "get", _fake_get(html))
    page = HotmartConnector()._fetch_product("https://www.hotmart.com/product/y")
    assert page["reviews_count"] == 1234
    assert page["sales_count"] is None  # no sales marker observed


def test_hotmart_absent_numbers_stay_none(monkeypatch):
    # Nothing fabricated: a page without reviews/sales markers keeps None.
    html = "<html><body><title>Curso Z</title><p>sin datos comerciales</p></body></html>"
    monkeypatch.setattr(hotmart_module.requests, "get", _fake_get(html))
    page = HotmartConnector()._fetch_product("https://www.hotmart.com/product/z")
    assert page["sales_count"] is None
    assert page["reviews_count"] is None


def test_hotmart_seed_item_maps_page_commercial(monkeypatch):
    _seed_searxng(monkeypatch, HotmartConnector, [
        _search_hit("https://www.hotmart.com/product/one", "Curso uno"),
    ])
    monkeypatch.setattr(
        HotmartConnector, "_fetch_product",
        lambda self, url: {"title": "Curso uno", "price": 29.9,
                           "currency": "BRL", "sales_count": 300,
                           "reviews_count": 42},
    )
    item = HotmartConnector().collect("demand", target_segment="repostería")[0]
    commercial = item["source_metadata"]["commercial"]
    assert commercial["sales_count"] == 300
    assert commercial["reviews_count"] == 42
    assert "300" in item["observation"]
    assert "42" in item["observation"]


def test_hotmart_seed_item_tolerates_legacy_page_dict(monkeypatch):
    # Existing mocks return {title, price, currency} only — the mapping must
    # not KeyError on the absent keys (additive fields only).
    _seed_searxng(monkeypatch, HotmartConnector, [
        _search_hit("https://www.hotmart.com/product/one", "Curso uno"),
    ])
    monkeypatch.setattr(
        HotmartConnector, "_fetch_product",
        lambda self, url: {"title": "Curso uno", "price": 29.9,
                           "currency": "BRL"},
    )
    item = HotmartConnector().collect("demand", target_segment="repostería")[0]
    commercial = item["source_metadata"]["commercial"]
    assert commercial["sales_count"] is None
    assert commercial["reviews_count"] is None


# ---------------------------------------------------------------------------
# Rule 2: hotmart_categories — reviews already mapped, sales absent from the
# static payload (documented dead end) -> stays None
# ---------------------------------------------------------------------------

def _category_page(products):
    payload = {
        "props": {"pageProps": {
            "resultsData": {"requestData": {"results": products}},
        }},
    }
    return (
        '<html><body><script id="__NEXT_DATA__" type="application/json">'
        + json.dumps(payload)
        + "</script></body></html>"
    )


def test_hotmart_categories_reviews_mapped_sales_unavailable():
    product = {
        "title": "Curso de Electricidad Residencial",
        "slug": "curso-electricidad",
        "producerReferenceCode": "Q12345678X",
        "rating": 4.9,
        "totalReviews": 495,
        "description": "Instalaciones electricas",
        "tags": ["electricidad"],
    }
    provider = HotmartCategoriesProvider()
    provider._fetch_category = lambda slug: _category_page([product])
    items = provider._collect("demand", market="electricistas")
    assert len(items) == 1
    commercial = items[0]["source_metadata"]["commercial"]
    assert commercial["reviews_count"] == 495  # observed in the payload
    assert commercial["sales_count"] is None   # not in the static payload


# ---------------------------------------------------------------------------
# Rule 3: gumroad — ratings count -> reviews_count; sales only when the
# discover payload actually exposes it
# ---------------------------------------------------------------------------

def _gumroad_html(products):
    payload = {"props": {"search_results": {"products": products, "total": None}}}
    escaped = html_lib.escape(json.dumps(payload), quote=True)
    return f'<html><body><div id="app" data-page="{escaped}"></div></body></html>'


def test_gumroad_maps_sales_count_when_payload_exposes_it(monkeypatch):
    products = [{
        "name": "Curso Gumroad",
        "price_cents": 2900,
        "currency_code": "USD",
        "ratings": {"count": 87, "average": 4.6},
        "sales_count": 321,
        "url": "https://gumroad.com/l/curso-gumroad",
    }]
    monkeypatch.setattr(GumroadProvider, "_fetch_html",
                        lambda self, query: _gumroad_html(products))
    item = GumroadProvider().collect("demand", target_segment="curso")[0]
    commercial = item["source_metadata"]["commercial"]
    assert commercial["reviews_count"] == 87
    assert commercial["sales_count"] == 321


def test_gumroad_sales_absent_stays_none(monkeypatch):
    products = [{
        "name": "Curso Gumroad",
        "price_cents": 2900,
        "currency_code": "USD",
        "ratings": {"count": 87, "average": 4.6},
        "url": "https://gumroad.com/l/curso-gumroad",
    }]
    monkeypatch.setattr(GumroadProvider, "_fetch_html",
                        lambda self, query: _gumroad_html(products))
    item = GumroadProvider().collect("demand", target_segment="curso")[0]
    commercial = item["source_metadata"]["commercial"]
    assert commercial["reviews_count"] == 87   # existing behavior preserved
    assert commercial["sales_count"] is None   # payload does not expose it


# ---------------------------------------------------------------------------
# Rule 4: itchio — sales/ratings counts parsed when the search cells show them
# ---------------------------------------------------------------------------

ITCH_WITH_COUNTS = """
<html><body>
<div class="game_cell">
<div class="game_title"><a class="title game_link" href="https://x.itch.io/pack-a">Pack A</a></div>
<div class="price_tag meta_tag"><div class="price_value">$5</div></div>
<span class="meta_tag">1.204 sales</span><span class="meta_tag">87 ratings</span>
<div class="game_author"><a href="https://x.itch.io">Dev A</a></div>
</div>
</body></html>
"""

ITCH_WITHOUT_COUNTS = """
<html><body>
<div class="game_cell">
<div class="game_title"><a class="title game_link" href="https://x.itch.io/pack-b">Pack B</a></div>
<div class="price_tag meta_tag"><div class="price_value">$5</div></div>
<div class="game_author"><a href="https://x.itch.io">Dev B</a></div>
</div>
</body></html>
"""


def test_itchio_maps_sales_and_ratings_when_search_payload_shows_them(monkeypatch):
    monkeypatch.setattr(ItchioConnector, "_fetch_html",
                        lambda self, query: ITCH_WITH_COUNTS)
    item = ItchioConnector().collect("demand", target_segment="assets")[0]
    commercial = item["source_metadata"]["commercial"]
    assert commercial["sales_count"] == 1204
    assert commercial["reviews_count"] == 87


def test_itchio_search_without_counts_stays_none(monkeypatch):
    # Nothing fabricated when the cells carry no counts.
    monkeypatch.setattr(ItchioConnector, "_fetch_html",
                        lambda self, query: ITCH_WITHOUT_COUNTS)
    item = ItchioConnector().collect("demand", target_segment="assets")[0]
    commercial = item["source_metadata"]["commercial"]
    assert commercial["sales_count"] is None
    assert commercial["reviews_count"] is None


# ---------------------------------------------------------------------------
# Rule 5: etsy/payhip — documented-unavailable (blocked scrapers; no fetch
# infra fits). Commercial numbers stay None; Etsy keeps no _fetch_product.
# ---------------------------------------------------------------------------

def test_etsy_and_payhip_commercial_stays_documented_unavailable(monkeypatch):
    _seed_searxng(monkeypatch, EtsyConnector, [
        _search_hit("https://www.etsy.com/listing/1", "Planner"),
    ])
    _seed_searxng(monkeypatch, PayhipConnector, [
        _search_hit("https://payhip.com/b/abc", "Notion template"),
    ])
    etsy_item = EtsyConnector().collect("demand", target_segment="planner")[0]
    payhip_item = PayhipConnector().collect("demand", target_segment="notion")[0]
    for item in (etsy_item, payhip_item):
        commercial = item["source_metadata"]["commercial"]
        assert commercial["price"] is None
        assert commercial["sales_count"] is None
        assert commercial["reviews_count"] is None
    # Etsy serves 403+captcha to scrapers: it must keep NOT fetching pages.
    assert not hasattr(EtsyConnector, "_fetch_product")