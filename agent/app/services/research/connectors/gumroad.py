"""Gumroad discover connector (Fase 1 / S1-S3).

Gumroad has no public products API, but every page inlines its Inertia props
as HTML-escaped JSON in the ``data-page`` attribute of ``<div id="app">``.
``/discover?query=<kw>`` is keyword-searchable and returns real product data
in ``props.search_results``: ``name``, ``price_cents``, ``currency_code``,
``ratings{count,average}``, ``seller``, ``native_type``, ``url``, plus
``total`` (competition count). Ratings ``count`` maps to ``reviews_count``;
``sales_count`` is mapped only when the payload actually exposes it (T3 /
S2.2 — otherwise None, nothing fabricated).

Real numbers only when actually observed; any failure degrades to a
provenance-marked note (``EvidenceProvider.collect`` never raises into the
research run).
"""
import html as html_lib
import json
import re
from urllib.parse import quote

import requests

from app.services.research.connectors.base import EvidenceProvider, make_evidence

GUMROAD_DISCOVER_URL = "https://gumroad.com/discover"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)
MAX_PRODUCTS = 20
_TIMEOUT = (5, 15)

# data-page value is HTML-escaped JSON (quotes become &quot;), so it never
# contains a raw double-quote; the capture stops at the attribute's closing ".
_DATA_PAGE_RE = re.compile(r'<div id="app"[^>]*data-page="(.*?)"', re.S)


class GumroadProvider(EvidenceProvider):
    """Gumroad discover connector: real digital-product data by keyword."""

    name = "gumroad"
    evidence_type = "connector"
    source_type = "gumroad"

    @staticmethod
    def build_query(market=None, target_segment=None):
        """Search keyword: first entry of target segment, then market.

        ``area`` is a research category (demand/competitors/problems), not a
        product keyword, so it is never used as a search query. Multi-entry
        segments ("a / b / c") searched verbatim return no products (T4
        probe, 2026); only the first entry is a real product keyword.
        """
        for term in (target_segment, market):
            if not term or not str(term).strip():
                continue
            first = str(term).split("/")[0].strip()
            if first:
                return " ".join(first.split())
        return None

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        query = self.build_query(market, target_segment)
        if not query:
            return []  # nothing to search; not a degraded source
        try:
            html_text = self._fetch_html(query)
        except Exception as exc:
            return [self.degraded(
                area, reason=type(exc).__name__, detail=str(exc)[:200]
            )]
        try:
            search_results = self._parse_data_page(html_text)
        except Exception as exc:
            return [self.degraded(
                area,
                reason=f"data_page_{type(exc).__name__}",
                detail=str(exc)[:200],
            )]
        products = search_results.get("products") or []
        if not products:
            return [self.degraded(
                area,
                reason="gumroad_no_products",
                detail=f"no Gumroad products for query '{query}'",
            )]
        return self._to_evidence(area, query, products,
                                 search_results.get("total"), geography)

    def _fetch_html(self, query: str) -> str:
        """Live GET of the Gumroad discover page (mockable seam)."""
        url = f"{GUMROAD_DISCOVER_URL}?query={quote(query)}"
        response = requests.get(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Language": "es-AR,es;q=0.9,en;q=0.5",
            },
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        return response.text

    @staticmethod
    def _parse_data_page(html_text: str) -> dict:
        """Extract and parse the Inertia ``data-page`` JSON."""
        match = _DATA_PAGE_RE.search(html_text or "")
        if not match:
            raise ValueError("data-page attribute not found")
        payload = json.loads(html_lib.unescape(match.group(1)))
        search_results = (payload.get("props") or {}).get("search_results")
        if not isinstance(search_results, dict):
            raise ValueError("search_results missing or not an object")
        return search_results

    def _to_evidence(self, area, query, products, total, geography) -> list:
        items = []
        for product in products[:MAX_PRODUCTS]:
            if not isinstance(product, dict):
                continue
            name = str(product.get("name") or "").strip()
            if not name:
                continue
            price_cents = product.get("price_cents")
            price = (
                round(price_cents / 100, 2)
                if isinstance(price_cents, (int, float)) else None
            )
            currency = product.get("currency_code")
            ratings = product.get("ratings") or {}
            rating_count = ratings.get("count")
            rating_average = ratings.get("average")
            # T3 (S2.2): sales only when the discover payload exposes them;
            # non-integer/negative values are not observed numbers.
            sales_raw = product.get("sales_count")
            sales_count = (
                sales_raw
                if isinstance(sales_raw, int) and not isinstance(sales_raw, bool)
                and sales_raw >= 0
                else None
            )
            seller = (product.get("seller") or {}).get("name")
            url = product.get("url") or ""

            price_text = (
                f"{price} {str(currency).upper()}" if price is not None
                else "precio n/d"
            )
            rating_text = (
                f"rating {rating_average}/5 ({rating_count} reviews)"
                if rating_average is not None else "rating n/d"
            )
            observation = (
                f"Gumroad '{query}': '{name}' — {price_text}, {rating_text}"
                + (f", seller {seller}" if seller else "")
            )
            if sales_count is not None:
                observation += f", {sales_count} sales observed"
            if total is not None:
                observation += f" | competition: {total} productos en Gumroad"

            items.append(make_evidence(
                area,
                source=f"{self.name}:discover",
                url=url,
                title=name,
                observation=observation,
                evidence_type=self.evidence_type,
                source_type=self.source_type,
                confidence="medium",
                data_mode=None,
                source_metadata={
                    "provider": self.name,
                    "query": query,
                    "is_synthetic": False,
                    "marketplace_total": total,
                    "geography_context": geography,
                    "commercial": {
                        "marketplace": "Gumroad",
                        "price": price,
                        "currency": currency,
                        "sales_count": sales_count,
                        "reviews_count": rating_count,
                    },
                    "product": {
                        "name": name,
                        "price": price,
                        "currency": currency,
                        "rating_count": rating_count,
                        "rating_average": rating_average,
                        "sales_count": sales_count,
                        "seller": seller,
                        "native_type": product.get("native_type"),
                        "permalink": product.get("permalink"),
                        "is_pay_what_you_want": product.get("is_pay_what_you_want"),
                    },
                },
            ))
        if not items:
            return [self.degraded(
                area,
                reason="gumroad_no_valid_products",
                detail="products present but none had a usable name",
            )]
        return items


__all__ = ["GumroadProvider"]