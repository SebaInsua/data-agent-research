"""Deterministic tests for the Gumroad discover connector (Fase 1 / S1-S3).

All HTTP access is mocked via the ``_fetch_html`` seam so tests never hit the
network. Rules covered:
- real product data (price, rating, seller, competition total) extracted from
  the inlined ``data-page`` JSON,
- any failure (network, missing data-page, invalid JSON, empty products)
  degrades to a provenance-marked note and never raises,
- no query -> no evidence (nothing to search),
- products without a usable name are skipped.
"""
import html as html_lib
import json

import requests

from app.services.research.connectors.gumroad import GumroadProvider


def make_data_page_html(products, total=4):
    """Build a Gumroad-style page with an HTML-escaped Inertia data-page."""
    payload = {"props": {"search_results": {"total": total, "products": products}}}
    escaped = html_lib.escape(json.dumps(payload))
    return (
        "<html><body><div id=\"app\" data-page=\"" + escaped + "\"></div></body></html>"
    )


def sample_product(**overrides):
    product = {
        "id": "W7VT4FTKymR4arLh4URAbQ==",
        "permalink": "xsbyh",
        "name": "Sistema de Gestión para Repostería en Excel",
        "seller": {"name": "Data Design Studio", "is_verified": False},
        "ratings": {"count": 0, "average": 0.0},
        "native_type": "digital",
        "quantity_remaining": None,
        "is_sales_limited": False,
        "price_cents": 3900,
        "currency_code": "usd",
        "is_pay_what_you_want": False,
        "url": "https://datadesignstudio.gumroad.com/l/reposteriapremium",
    }
    product.update(overrides)
    return product


# ---------------------------------------------------------------------------
# S1/S3: real product data extracted from data-page
# ---------------------------------------------------------------------------

def test_gumroad_extracts_real_product_data(monkeypatch):
    def fake_fetch(self, query):
        return make_data_page_html([sample_product()], total=7)

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    result = GumroadProvider().collect(
        "demand", market="gumroad", target_segment="reposteria"
    )
    assert len(result) == 1
    item = result[0]
    assert item["source_type"] == "gumroad"
    assert item["data_mode"] is None  # real data, not degraded
    meta = item["source_metadata"]
    assert meta["is_synthetic"] is False
    assert meta["marketplace_total"] == 7
    product = meta["product"]
    assert product["price"] == 39.0  # 3900 cents -> 39.00
    assert product["currency"] == "usd"
    assert product["rating_count"] == 0
    assert product["seller"] == "Data Design Studio"
    # observation carries the real numbers, not invented ones
    assert "39.0" in item["observation"]
    assert "USD" in item["observation"]
    assert "competition: 7" in item["observation"]


def test_gumroad_formats_rating_with_reviews(monkeypatch):
    def fake_fetch(self, query):
        product = sample_product(ratings={"count": 12, "average": 4.5})
        return make_data_page_html([product], total=3)

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    result = GumroadProvider().collect("demand", target_segment="reposteria")
    assert result[0]["source_metadata"]["product"]["rating_average"] == 4.5
    assert "4.5/5" in result[0]["observation"]
    assert "(12 reviews)" in result[0]["observation"]


def test_gumroad_multiple_products_emit_one_evidence_each(monkeypatch):
    def fake_fetch(self, query):
        products = [
            sample_product(name="Curso A", price_cents=2000),
            sample_product(name="Curso B", price_cents=5000, permalink="ysbyh"),
        ]
        return make_data_page_html(products, total=2)

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    result = GumroadProvider().collect("demand", target_segment="reposteria")
    assert len(result) == 2
    assert {i["source_metadata"]["product"]["price"] for i in result} == {20.0, 50.0}


def test_gumroad_skips_products_without_name(monkeypatch):
    def fake_fetch(self, query):
        products = [sample_product(name=""), sample_product(name="Real")]
        return make_data_page_html(products, total=2)

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    result = GumroadProvider().collect("demand", target_segment="reposteria")
    assert len(result) == 1
    assert result[0]["title"] == "Real"


# ---------------------------------------------------------------------------
# S2: graceful degradation — never raise, provenance-marked note
# ---------------------------------------------------------------------------

def test_gumroad_degrades_on_network_error(monkeypatch):
    def broken_fetch(self, query):
        raise requests.exceptions.HTTPError("403 Client Error for url: gumroad.com")

    monkeypatch.setattr(GumroadProvider, "_fetch_html", broken_fetch)
    result = GumroadProvider().collect("demand", target_segment="reposteria")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert result[0]["source_metadata"]["degraded"] is True
    assert "unavailable" in result[0]["observation"].lower()
    assert "no numbers are reported" in result[0]["observation"]


def test_gumroad_degrades_on_missing_data_page(monkeypatch):
    def fake_fetch(self, query):
        return "<html><body><p>no app div here</p></body></html>"

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    result = GumroadProvider().collect("demand", target_segment="reposteria")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert result[0]["source_metadata"]["reason"].startswith("data_page_")


def test_gumroad_degrades_on_invalid_data_page_json(monkeypatch):
    def fake_fetch(self, query):
        return (
            "<html><body><div id=\"app\" data-page=\"{not-valid-json\"></div></body></html>"
        )

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    result = GumroadProvider().collect("demand", target_segment="reposteria")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"


def test_gumroad_degrades_on_empty_products(monkeypatch):
    def fake_fetch(self, query):
        return make_data_page_html([], total=0)

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    result = GumroadProvider().collect("demand", target_segment="reposteria")
    assert len(result) == 1
    assert result[0]["data_mode"] == "degraded"
    assert result[0]["source_metadata"]["reason"] == "gumroad_no_products"


# ---------------------------------------------------------------------------
# S3: query derivation; no query -> nothing collected (not degraded)
# ---------------------------------------------------------------------------

def test_gumroad_no_query_returns_empty(monkeypatch):
    def fail_fetch(self, query):  # must never be called
        raise AssertionError("_fetch_html should not be called without a query")

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fail_fetch)
    result = GumroadProvider().collect("demand")  # no market/target_segment/area
    assert result == []


def test_gumroad_query_prefers_target_segment(monkeypatch):
    captured = {}

    def fake_fetch(self, query):
        captured["query"] = query
        return make_data_page_html([sample_product()], total=1)

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    GumroadProvider().collect(
        "demand", market="gumroad", target_segment="  repostería  vegana "
    )
    assert captured["query"] == "repostería vegana"


def test_gumroad_query_uses_first_segment_entry(monkeypatch):
    # research-pipeline-quality S4 (T4 probe, 2026): a multi-entry target
    # segment searched verbatim ("a / b / c") returns gumroad_no_products;
    # the first entry is the real product keyword (probe-verified: the first
    # entry returns real products with prices, the full string returns none).
    captured = {}

    def fake_fetch(self, query):
        captured["query"] = query
        return make_data_page_html([sample_product()], total=1)

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    GumroadProvider().collect(
        "demand", market="Gastronomia",
        target_segment="cocineros caseros / food trucks / dueños de restaurantes",
    )
    assert captured["query"] == "cocineros caseros"


# ---------------------------------------------------------------------------
# Fase 3 / S1: real Gumroad numbers feed sellability scoring
# ---------------------------------------------------------------------------

def test_gumroad_emits_commercial_dict_for_scoring(monkeypatch):
    def fake_fetch(self, query):
        product = sample_product(ratings={"count": 12, "average": 4.5},
                                 price_cents=3900)
        return make_data_page_html([product], total=7)

    monkeypatch.setattr(GumroadProvider, "_fetch_html", fake_fetch)
    result = GumroadProvider().collect(
        "demand", market="gumroad", target_segment="reposteria"
    )
    meta = result[0]["source_metadata"]
    commercial = meta["commercial"]
    assert commercial["marketplace"] == "Gumroad"
    assert commercial["price"] == 39.0
    assert commercial["currency"] == "usd"
    # Gumroad exposes no sales count: never fabricate it.
    assert commercial["sales_count"] is None
    # rating_count is the only real demand proxy -> reviews_count.
    assert commercial["reviews_count"] == 12
    # Real-data keys the executor brief depends on remain intact.
    assert meta["product"]["rating_count"] == 12
    assert meta["marketplace_total"] == 7