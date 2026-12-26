"""Wave-8 T2: Hotmart marketplace category connector (research-wave-8 S1).

Fixture shape mirrors the live probe (2026-12-26): category pages are
server-rendered with __NEXT_DATA__ carrying resultsData.requestData.results;
products carry title/slug/producerReferenceCode/rating/totalReviews and no
static price or sales volume.
"""
import json

from app.services.research.connectors.hotmart_categories import (
    DEFAULT_CATEGORIES,
    HotmartCategoriesProvider,
    _CATEGORY_KEYWORDS,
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
        self.pages = pages  # slug -> html (or Exception)
        self.fetched = []

    def __call__(self, slug):
        self.fetched.append(slug)
        value = self.pages.get(slug, _page([]))
        if isinstance(value, Exception):
            raise value
        return value


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def test_parses_products_into_commercial_evidence():
    provider = HotmartCategoriesProvider()
    provider._fetch_category = _FetchRecorder(
        {"manutencao-de-equipamentos": _page([_product()])}
    )
    items = provider._collect("area-a", market="electricistas",
                              target_segment="electricistas y plomeros")
    assert len(items) == 1
    item = items[0]
    assert item["source"] == "connector:hotmart_categories"
    assert item["evidence_type"] == "commercial"
    assert item["title"].startswith("Curso de Electricidad")
    commercial = item["source_metadata"]["commercial"]
    assert commercial["marketplace"] == "Hotmart"
    assert commercial["rating"] == 4.92
    assert commercial["reviews_count"] == 495
    assert commercial["price"] is None  # observed as absent, not fabricated
    assert commercial["sales_count"] is None
    assert item["facts"] == {"rating": 4.92, "reviews_count": 495}
    assert "not observed" in item["observation"]


def test_product_url_uses_slug_and_refcode():
    provider = HotmartCategoriesProvider()
    url = provider._product_url(_product())
    assert url == ("https://www.hotmart.com/product/"
                   "curso-electricidad-residencial/Q12345678X")
    assert provider._product_url({"slug": "solo-slug"}) == \
        "https://hotmart.com/es/marketplace/productos/solo-slug"
    assert provider._product_url({"producerReferenceCode": "X"}) == ""


def test_parse_products_handles_missing_or_broken_payload():
    provider = HotmartCategoriesProvider()
    assert provider._parse_products("<html>sin datos</html>") == []
    assert provider._parse_products("") == []
    broken = (
        "<script id=\"__NEXT_DATA__\" type=\"application/json\">"
        "{not json}</script>"
    )
    assert provider._parse_products(broken) == []
    # allProducts variant is accepted too
    all_products = (
        "<script id=\"__NEXT_DATA__\" type=\"application/json\">"
        + json.dumps({"props": {"pageProps": {
            "allProducts": {"requestData": {"results": [_product()]}}}}})
        + "</script>"
    )
    parsed = provider._parse_products(all_products)
    assert len(parsed) == 1


def test_rating_and_reviews_absent_stay_none():
    provider = HotmartCategoriesProvider()
    provider._fetch_category = _FetchRecorder(
        {"manutencao-de-equipamentos": _page([_product(
            rating=None, totalReviews=None)])}
    )
    items = provider._collect("area-a", market="electricistas")
    commercial = items[0]["source_metadata"]["commercial"]
    assert commercial["rating"] is None
    assert commercial["reviews_count"] is None
    assert items[0]["facts"] is None


# ---------------------------------------------------------------------------
# Category selection and relevance
# ---------------------------------------------------------------------------

def test_keyword_map_selects_relevant_category_first():
    provider = HotmartCategoriesProvider()
    selected = provider._selected_categories("electricistas y plomeros", None)
    assert selected[0] == "manutencao-de-equipamentos"
    assert len(selected) <= 6


def test_default_categories_when_no_keyword_match():
    provider = HotmartCategoriesProvider()
    selected = provider._selected_categories("maracuyá artesanal", None)
    assert selected[:len(DEFAULT_CATEGORIES)] == list(DEFAULT_CATEGORIES)


def test_relevance_filter_keeps_matching_products_only():
    pages = _page([
        _product(),  # electricity course -> matches "electricistas"
        _product(title="Pasteleria Canina y Felina",
                 slug="pasteleria-canina",
                 producerReferenceCode="Q99999999Y",
                 description="Galletas para perros",
                 tags=["mascotas"]),
    ])
    provider = HotmartCategoriesProvider()
    provider._fetch_category = _FetchRecorder(
        {"manutencao-de-equipamentos": pages}
    )
    items = provider._collect("area-a", market="electricistas")
    assert len(items) == 1
    assert items[0]["title"].startswith("Curso de Electricidad")


def test_one_category_error_does_not_kill_the_others():
    provider = HotmartCategoriesProvider()
    provider._fetch_category = _FetchRecorder({
        "manutencao-de-equipamentos": ConnectionError("boom"),
    })
    # maintenance fails; the default categories still serve (no matches there
    # for the default fixture, so at least no exception escapes)
    items = provider._collect("area-a", market="electricistas")
    assert isinstance(items, list)
    assert all(i.get("data_mode") != "degraded" for i in items)


def test_all_categories_failing_degrades():
    provider = HotmartCategoriesProvider()
    recorder = _FetchRecorder(
        {slug: ConnectionError("down") for slug in _CATEGORY_KEYWORDS}
    )
    provider._fetch_category = recorder
    items = provider._collect("area-a", market="electricistas")
    assert len(items) == 1
    assert items[0]["data_mode"] == "degraded"
    assert items[0]["source_metadata"]["degraded"] is True


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------

def test_provider_registered_in_worker():
    from app.nodes.research.worker import _connector_providers
    names = {p.name for p in _connector_providers()}
    assert "hotmart_categories" in names