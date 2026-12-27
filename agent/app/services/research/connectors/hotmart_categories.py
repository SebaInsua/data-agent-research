"""Hotmart marketplace category connector (wave-8 T2 / research-wave-8 S1).

Live probes (2026-12-26, Firefox UA) established the static surface of the
Hotmart marketplace:

- Search is client-side only (``?searchTerm=`` is ignored; the ``site:``
  operator returns nothing usable through the current SearXNG engines), so
  URL-seeding cannot reach product pages.
- Category pages ARE server-rendered: ``__NEXT_DATA__`` carries
  ``resultsData.requestData.results`` with 24 products per category
  (``allProducts`` on some locales).
- Each product carries title, slug, producerReferenceCode, rating and
  totalReviews. Price and sales volume are NOT in the static payload
  (``offer`` is an opaque code; both render client-side) — they stay None
  instead of being fabricated.

This connector fetches the relevant categories (keyword map over the market
terms, else a deterministic default list, capped at MAX_CATEGORIES fetches)
and emits one ``commercial`` evidence item per matching product: marketplace
Hotmart, observed rating/reviews in ``source_metadata.commercial`` and in
``facts``. Product URLs follow the observed ``www.hotmart.com/product/<slug>/
<producerReferenceCode>`` pattern.

SearXNG is bypassed entirely: category pages are fetched with ``requests``
using the Firefox fallback User-Agent (wave-7 T5: hotmart's WAF fingerprinted
Chrome/124 with a 403 on internal pages).

Wave-9 T2 (research-wave-9 S1): probes L5 exhausted every structured price
route (checkout/purchase hosts, internal CHECKOUT_PRICE/CHECKOUT_LOAD APIs,
the public display gateway, dsp-cdn campaigns, browser-rendered pages) — the
only honest price source is the seller-written description. ``_description_
price`` extracts it with guards: cash preferred over installments, salary
claims skipped, currency mapped from the anchor, ambiguous bare ``$`` skipped
unless the text says dollars.
"""
import json
import re
import unicodedata
from urllib.parse import urlparse

import requests

from app.services.research.connectors.base import EvidenceProvider, make_evidence
from app.services.research.connectors.hotmart import _parse_price

# Wave 7 T5 fallback UA: hotmart's WAF 403'd Chrome/124 and served 200 to
# Firefox/126 on internal-pages (live probe, 2026-12-26).
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 "
    "Firefox/126.0"
)
MARKETPLACE_BASE = "https://hotmart.com/es/marketplace"
_TIMEOUT = (5, 20)
MAX_CATEGORIES = 6
MAX_PRODUCTS = 30
_NEXT_DATA_RE = re.compile(
    r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S
)

# Wave-9 T2 description-price rules (probes L5). Anchor order matters:
# US$/MX$/CA$/A$ must precede the bare \$ alternative.
_PRICE_ANCHOR_RE = re.compile(r"(R\$|US\$|MX\$|CA\$|A\$|\$|€)\s*([0-9][0-9.,]*)")
_CASH_RE = re.compile(
    r"(a vista|a la vista|al contado|contado|pago unico|one[- ]payment"
    r"|single payment|cash)", re.I,
)
_INSTALLMENT_RE = re.compile(
    r"(\b\d+\s*x(\s|\.)|\bx\s+(de|hasta)\b|cuota|cuotas|parcela|parcelas"
    r"|mensualidad|mensualidades)", re.I,
)
_SALARY_RE = re.compile(
    r"(salari|sueldo|ingreso|remunera|faturamento|facturado|facturacion"
    r"|gananci|ganhos|earnings|sueldos)", re.I,
)
_DOLLARS_WORD_RE = re.compile(r"(dolares|dollars|\busd\b)", re.I)
_CURRENCY_BY_ANCHOR = {
    "R$": "BRL", "US$": "USD", "MX$": "MXN", "CA$": "CAD", "A$": "AUD",
    "€": "EUR", "$": "USD",
}


def _normalize(text):
    """Lowercase, strip diacritics, collapse whitespace (relevance matching)."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFD", str(text))
    stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    return " ".join(stripped.lower().split())


def _description_price(product):
    """Extract ``(price, currency)`` from the seller-written title/description.

    Rules (wave-9 probes, L5): installment amounts (``12 x de R$ 36,73``) are
    skipped; a cash amount (``ou R$ 377,00 à vista``) wins over any other
    accepted amount; salary/income claims (``Salários de até: R$ 3.597,66``)
    are guarded; a bare ``$`` is ambiguous and skipped unless the text says
    dollars. Returns ``(None, None)`` when nothing honest is observed.
    """
    text = " ".join(
        str(product.get(key) or "") for key in ("title", "description")
    )
    dollars_word = bool(_DOLLARS_WORD_RE.search(_normalize(text)))
    first = None
    for match in _PRICE_ANCHOR_RE.finditer(text):
        anchor, raw = match.group(1), match.group(2)
        before = _normalize(text[max(0, match.start() - 45):match.start()])
        if _SALARY_RE.search(before):
            continue
        if _INSTALLMENT_RE.search(before[-25:]):
            continue
        if anchor == "$" and not dollars_word:
            continue
        price = _parse_price(raw)
        if price is None:
            continue
        currency = _CURRENCY_BY_ANCHOR.get(anchor)
        after = _normalize(text[match.end():match.end() + 30])
        if _CASH_RE.search(after):
            return price, currency
        if first is None:
            first = (price, currency)
    return first if first is not None else (None, None)


def _facts_of(price, currency, rating, reviews):
    """Observed-facts dict for a category product; None when nothing observed.

    Wave-8 shape (rating/reviews) preserved; wave-9 adds the description
    price and its currency when observed. Absent fields stay out — nothing
    fabricated.
    """
    facts = {}
    if price is not None:
        facts["price"] = price
        facts["currency"] = currency
    if rating is not None:
        facts["rating"] = rating
    if reviews is not None:
        facts["reviews_count"] = reviews
    return facts or None


# Keyword map: market/segment terms -> marketplace category slugs (the hotmart
# taxonomy is language-agnostic pt-BR slugs; the ES locale serves the same).
_CATEGORY_KEYWORDS = {
    "manutencao-de-equipamentos": (
        "electric", "eletricista", "electricista", "plomero", "plomer",
        "fontanero", "herramienta", "reparacion", "mantenimiento", "solder",
        "mecanico", "instalacion",
    ),
    "engenharia-e-arquitetura": (
        "construccion", "obra", "arquitec", "ingenier", "autocad", "cad",
        "proyecto",
    ),
    "finanzas-e-negocios": (
        "negocio", "finanza", "inversion", "emprend", "factura", "contab",
        "impuesto", "presupuesto",
    ),
    "carreira-e-desenvolvimento-pessoal": (
        "capacitacion", "empleo", "productividad", "habilidades", "cv",
    ),
    "tecnologia-e-desenvolvimento-de-software": (
        "programa", "software", "python", "javascript", "notion", "excel",
        "hojas de calculo", "inteligencia artificial",
    ),
    "marketing-e-vendas": (
        "marketing", "redes", "instagram", "tiktok", "copywriting", "embudo",
        "contenido", "plantilla",
    ),
    "culinaria-e-gastronomia": (
        "receta", "cocina", "gastronomia", "panader", "pasteler", "menu",
    ),
    "saude-e-esportes": (
        "salud", "fitness", "ejercicio", "yoga", "nutricion", "entrenamiento",
    ),
    "diseno-e-fotografia": (
        "diseno", "foto", "canva", "photoshop", "illustrator", "lightroom",
    ),
    "educacion-infantil-e-familia": (
        "ninos", "infantil", "familia", "maestra", "docente", "aula",
    ),
}

# Deterministic default when no keyword matches (fetch order, capped).
DEFAULT_CATEGORIES = (
    "marketing-e-vendas",
    "tecnologia-e-desenvolvimento-de-software",
    "finanzas-e-negocios",
    "carreira-e-desenvolvimento-pessoal",
    "culinaria-e-gastronomia",
    "saude-e-esportes",
)


class HotmartCategoriesProvider(EvidenceProvider):
    """Server-rendered Hotmart marketplace categories -> commercial evidence."""

    name = "hotmart_categories"
    evidence_type = "commercial"
    source_type = "hotmart"
    marketplace = "Hotmart"

    @staticmethod
    def _terms(market, target_segment):
        """Market/segment words for relevance matching (>= 4 normalized chars)."""
        words = []
        for term in (target_segment, market):
            if not term:
                continue
            for word in _normalize(term).split():
                if len(word) >= 4 and word not in words:
                    words.append(word)
        return words

    @classmethod
    def _selected_categories(cls, market, target_segment):
        """Keyword-matched categories first, then the deterministic defaults,
        deduplicated and capped at MAX_CATEGORIES."""
        words = cls._terms(market, target_segment)
        matched = []
        if words:
            for slug, keywords in _CATEGORY_KEYWORDS.items():
                if any(kw in words or any(w.startswith(kw) for w in words)
                       for kw in keywords):
                    matched.append(slug)
        selected = []
        for slug in matched + list(DEFAULT_CATEGORIES):
            if slug not in selected:
                selected.append(slug)
            if len(selected) >= MAX_CATEGORIES:
                break
        return selected

    @staticmethod
    def _category_url(slug):
        return f"{MARKETPLACE_BASE}/categorias/{slug}"

    def _fetch_category(self, slug):
        """GET one category page (mockable seam). Returns the HTML text."""
        response = requests.get(
            self._category_url(slug),
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Language": "es-AR,es;q=0.9,en;q=0.5",
            },
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        return response.text or ""

    @staticmethod
    def _parse_products(html):
        """Extract the product list from a category page's __NEXT_DATA__.

        Accepts ``resultsData`` or ``allProducts`` page props. Never raises:
        missing/malformed payload yields an empty list.
        """
        match = _NEXT_DATA_RE.search(html or "")
        if not match:
            return []
        try:
            data = json.loads(match.group(1))
            page_props = data["props"]["pageProps"]
            for key in ("resultsData", "allProducts"):
                block = page_props.get(key)
                if isinstance(block, dict):
                    results = (block.get("requestData") or {}).get("results")
                    if isinstance(results, list):
                        return [r for r in results if isinstance(r, dict)]
        except (ValueError, KeyError, TypeError):
            return []
        return []

    @staticmethod
    def _product_url(product):
        slug = str(product.get("slug") or "").strip()
        refcode = str(product.get("producerReferenceCode") or "").strip()
        if not slug:
            return ""
        if refcode:
            return f"https://www.hotmart.com/product/{slug}/{refcode}"
        return f"{MARKETPLACE_BASE}/productos/{slug}"

    @staticmethod
    def _relevant(product, words):
        """True when any market word appears in title/description/tags."""
        if not words:
            return True
        haystack = _normalize(" ".join(
            str(product.get(key) or "")
            for key in ("title", "description", "tags")
        ))
        for word in words:
            if word in haystack:
                return True
            # Spanish inflection: «electricistas» must match «electricidad».
            if len(word) > 6 and word[:6] in haystack:
                return True
        return False

    def _to_evidence(self, area, products, geography, slug):
        items = []
        for product in products[:MAX_PRODUCTS]:
            url = self._product_url(product)
            title = " ".join(str(product.get("title") or "").split())[:200]
            if not url or not title:
                continue
            rating = product.get("rating")
            rating = round(float(rating), 2) if isinstance(rating, (int, float)) \
                and not isinstance(rating, bool) else None
            reviews = product.get("totalReviews")
            reviews = int(reviews) if isinstance(reviews, int) and reviews >= 0 \
                else None
            observation = (
                f"Hotmart marketplace category '{slug}': '{title}' — observed "
                f"server-side in the category payload"
            )
            if rating is not None:
                observation += f"; rating {rating}"
            if reviews is not None:
                observation += f", {reviews} reviews"
            price, currency = _description_price(product)
            if price is not None:
                observation += (
                    f"; price observed in the product description: {price:g}"
                    + (f" {currency}" if currency else "")
                )
            else:
                observation += (
                    "; price and sales volume are client-side rendered and were "
                    "not observed"
                )
            items.append(make_evidence(
                area,
                source=f"connector:{self.name}",
                url=url,
                title=title,
                observation=observation,
                evidence_type=self.evidence_type,
                source_type=self.source_type,
                confidence="medium",
                data_mode=None,
                source_metadata={
                    "provider": self.name,
                    "category": slug,
                    "marketplace": self.marketplace,
                    "is_synthetic": False,
                    "geography_context": geography,
                    "commercial": {
                        "marketplace": self.marketplace,
                        "price": price,
                        "currency": currency,
                        "sales_count": None,
                        "reviews_count": reviews,
                        "rating": rating,
                    },
                    "product": {
                        "slug": product.get("slug"),
                        "producer_reference_code":
                            product.get("producerReferenceCode"),
                        "category": product.get("category"),
                    },
                },
                facts=_facts_of(price, currency, rating, reviews),
            ))
        return items

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        words = self._terms(market, target_segment)
        categories = self._selected_categories(market, target_segment)
        if not categories:
            return []
        items, errors, fetched_ok = [], [], 0
        seen_urls = set()
        for slug in categories:
            if len(items) >= MAX_PRODUCTS:
                break
            try:
                html = self._fetch_category(slug)
            except Exception as exc:
                errors.append(f"{slug}: {type(exc).__name__}")
                continue
            fetched_ok += 1
            products = self._parse_products(html)
            matching = [p for p in products if self._relevant(p, words)]
            for item in self._to_evidence(area, matching, geography, slug):
                if item["url"] not in seen_urls:
                    seen_urls.add(item["url"])
                    items.append(item)
        if not items and fetched_ok == 0 and errors:
            return [self.degraded(
                area,
                reason=f"{self.name}_fetch_error",
                detail="; ".join(errors)[:200],
            )]
        return items[:MAX_PRODUCTS]


__all__ = ["HotmartCategoriesProvider"]