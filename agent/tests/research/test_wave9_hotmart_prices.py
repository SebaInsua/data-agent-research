"""Wave-9 T2: hotmart_categories description price extraction (S1).

Live probes (2026-12-27, L5 in odd/tasks/research-wave-9.md) exhausted every
structured price route: checkout/purchase hosts, the internal CHECKOUT_PRICE
and CHECKOUT_LOAD APIs, the public display gateway (500 anonymous), dsp-cdn
campaigns (403 WAF) and browser-rendered product pages — the only visible
prices are the ones sellers write into the product description. This wave
extracts that price honestly: cash amount preferred over installments,
salary claims guarded, currency mapped from the anchor, ambiguous bare ``$``
skipped unless the text says dollars.
"""
import json

from app.services.research.connectors.hotmart_categories import (
    HotmartCategoriesProvider,
)


def _product(**overrides):
    product = {
        "title": "Curso de Electricidad Residencial Paso a Paso",
        "slug": "curso-electricidad-residencial",
        "producerReferenceCode": "Q12345678X",
        "rating": 4.923232,
        "totalReviews": 495,
        "category": "electricidad",
        "description": "Instalaciones electricas residenciales",
        "tags": ["electricidad", "curso"],
    }
    product.update(overrides)
    return product


def _page(products):
    payload = {
        "props": {
            "pageProps": {
                "resultsData": {"requestData": {"results": products}},
            },
        },
    }
    return (
        "<html><body><script id=\"__NEXT_DATA__\" "
        "type=\"application/json\">" + json.dumps(payload) + "</script></body></html>"
    )


class _FetchRecorder:
    """Records fetched category slugs; returns canned pages per slug."""

    def __init__(self, pages):
        self.pages = pages
        self.fetched = []

    def __call__(self, slug):
        self.fetched.append(slug)
        value = self.pages.get(slug, _page([]))
        if isinstance(value, Exception):
            raise value
        return value


def _collect_one(description, **overrides):
    provider = HotmartCategoriesProvider()
    provider._fetch_category = _FetchRecorder(
        {"manutencao-de-equipamentos": _page(
            [_product(description=description, **overrides)])}
    )
    items = provider._collect("area-a", market="electricistas",
                              target_segment="electricistas y plomeros")
    assert len(items) == 1
    return items[0]


# ---------------------------------------------------------------------------
# Extraction rules
# ---------------------------------------------------------------------------

def test_cash_price_preferred_over_installments():
    item = _collect_one(
        "Apenas 12 x de R$ 36,73 no cartão de crédito, ou R$ 377,00 à vista."
    )
    commercial = item["source_metadata"]["commercial"]
    assert commercial["price"] == 377.0
    assert commercial["currency"] == "BRL"
    assert "price observed in the product description" in item["observation"]


def test_cash_price_facts_carry_price_and_currency():
    item = _collect_one(
        "Apenas 12 x de R$ 36,73 no cartão de crédito, ou R$ 377,00 à vista."
    )
    assert item["facts"] == {
        "price": 377.0,
        "currency": "BRL",
        "rating": 4.92,
        "reviews_count": 495,
    }


def test_salary_claim_is_not_a_price():
    item = _collect_one(
        "Curso para electricistas. Salários de até: R$ 3.597,66 al mes."
    )
    commercial = item["source_metadata"]["commercial"]
    assert commercial["price"] is None
    assert commercial["currency"] is None
    assert "not observed" in item["observation"]


def test_plain_cash_price_without_cash_keyword():
    item = _collect_one("Precio del curso: R$ 97,00 pago unico.")
    commercial = item["source_metadata"]["commercial"]
    assert commercial["price"] == 97.0
    assert commercial["currency"] == "BRL"


def test_usd_anchor_maps_to_usd():
    item = _collect_one("Curso completo US$ 49, acceso de por vida.")
    commercial = item["source_metadata"]["commercial"]
    assert commercial["price"] == 49.0
    assert commercial["currency"] == "USD"


def test_mxn_anchor_maps_to_mxn():
    item = _collect_one("Todo el curso MX$ 149, sin mensualidades.")
    commercial = item["source_metadata"]["commercial"]
    assert commercial["price"] == 149.0
    assert commercial["currency"] == "MXN"


def test_bare_dollar_alone_is_ambiguous_and_skipped():
    item = _collect_one("Recetas para emprender. Solo $17 el curso.")
    commercial = item["source_metadata"]["commercial"]
    assert commercial["price"] is None
    assert commercial["currency"] is None


def test_bare_dollar_with_dollars_word_is_usd():
    item = _collect_one("Recetas para emprender. Solo $17 en dólares.")
    commercial = item["source_metadata"]["commercial"]
    assert commercial["price"] == 17.0
    assert commercial["currency"] == "USD"


def test_price_absent_keeps_wave8_behavior():
    item = _collect_one("Instalaciones electricas residenciales paso a paso.")
    commercial = item["source_metadata"]["commercial"]
    assert commercial["price"] is None
    assert commercial["rating"] == 4.92
    assert item["facts"] == {"rating": 4.92, "reviews_count": 495}
    assert "price and sales volume are client-side rendered" in item["observation"]