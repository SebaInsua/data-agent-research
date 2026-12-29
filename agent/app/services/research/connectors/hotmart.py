"""Hotmart URL-seeded connector (wave-6 T4 / S2).

Hotmart has no keyword search (documented dead end B7), but its product
pages are public. This connector seeds via SearXNG: it queries
``site:hotmart.com <terms>`` and, because the ``site:`` operator returned
off-domain junk with the current engine configuration (live probe, 2026),
falls back to the plain ``hotmart.com <terms>`` query (probe-verified to
return hotmart.com URLs). Results are filtered to hotmart.com hostnames and
become evidence items marked as seeded: product-page extraction is T3's
crawler job, so the observation stays honest («seeded from search; product
page not yet extracted»).

A best-effort page fetch (cheap requests + regex strip) may observe a visible
title/price, and (T3 / S2.2) reviews/sales counts when the fetched page
payload actually exposes them — real numbers only, nothing fabricated;
absent markers stay None. Any fetch failure keeps the seed item unchanged.
SearXNG is queried directly with ``requests`` because TrailSearchAdapter is
async-only (httpx.AsyncClient) while the worker calls ``provider.collect``
synchronously.
"""
import os
import re
from urllib.parse import urlparse

import requests

from app.services.research.connectors.base import EvidenceProvider, make_evidence

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)
MAX_ITEMS = 8
_TIMEOUT = (5, 15)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
_PRICE_RE = re.compile(r"(US\$|USD|R\$|BRL|\$|€)\s*([0-9][0-9.,]*)")

# T3 (S2.2): observed commercial counts in the fetched page payload. The
# structured JSON fields win; visible count text is the fallback. Markers
# are conservative so marketing prose never fabricates a number: bare
# «ventas» (sales techniques) is excluded — only «ventas vendidas» counts.
_REVIEWS_JSON_RE = re.compile(r'"(?:totalReviews|ratingCount|reviewCount)"\s*:\s*(\d+)')
_SALES_JSON_RE = re.compile(r'"(?:salesCount|totalSales)"\s*:\s*(\d+)')
_REVIEWS_TEXT_RE = re.compile(
    r"(\d[\d.,]*)\s*(?:reviews?|valoraciones|evaluaciones|opiniones)", re.I
)
_SALES_TEXT_RE = re.compile(
    r"(\d[\d.,]*)\s*(?:sales|sold|vendidos|ventas vendidas)", re.I
)


def _parse_count(raw):
    """Normalize an observed count string ("1.204", "1,204", "495") to int;
    None when nothing numeric is observed. Count separators are thousands
    separators, so every non-digit is dropped."""
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    return int(digits) if digits else None


def _observed_count(json_match, text_match):
    """Structured payload field first, visible text as fallback."""
    if json_match:
        value = _parse_count(json_match.group(1))
        if value is not None:
            return value
    if text_match:
        return _parse_count(text_match.group(1))
    return None


def _in_domain(url: str, domain: str) -> bool:
    """True when the URL hostname is the domain or a subdomain of it."""
    try:
        hostname = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return bool(hostname) and (hostname == domain or hostname.endswith("." + domain))


def _parse_price(raw: str):
    """Normalize a raw amount string to float; last separator group is a
    decimal separator when it has 1-2 digits, else a thousands separator."""
    digits = (raw or "").strip()
    if not digits or not any(ch.isdigit() for ch in digits):
        return None
    sep = max(digits.rfind(","), digits.rfind("."))
    if sep >= 0:
        trailing = digits[sep + 1:]
        if 1 <= len(trailing) <= 2 and trailing.isdigit():
            normalized = digits[:sep].replace(",", "").replace(".", "") + "." + trailing
        else:
            normalized = "".join(ch for ch in digits if ch.isdigit())
    else:
        normalized = digits
    try:
        return float(normalized)
    except ValueError:
        return None


class HotmartConnector(EvidenceProvider):
    """Hotmart URL-seeded connector: SearXNG seeds hotmart.com product URLs."""

    name = "hotmart"
    evidence_type = "connector"
    source_type = "hotmart"
    domain = "hotmart.com"
    marketplace = "Hotmart"

    @staticmethod
    def _search_terms(market, target_segment):
        """First entry of the target segment, then market (gumroad convention:
        multi-entry segments searched verbatim return no useful hits)."""
        for term in (target_segment, market):
            if not term or not str(term).strip():
                continue
            first = str(term).split("/")[0].strip()
            if first:
                return " ".join(first.split())
        return None

    @classmethod
    def build_query(cls, market=None, target_segment=None, geography=None):
        """Primary query: ``site:<domain> <terms>`` (spec S2)."""
        terms = cls._search_terms(market, target_segment)
        return f"site:{cls.domain} {terms}" if terms else None

    @classmethod
    def build_queries(cls, market=None, target_segment=None, geography=None):
        """Query ladder: product-path seed, site: form, plain-domain fallback.

        Wave 7 T4 (residual R4): the plain/broad queries returned marketing
        and help pages; the path-pattern seed gives SearXNG the marketplace
        product URL shape directly (engines without path support return zero
        and the ladder falls through).
        """
        terms = cls._search_terms(market, target_segment)
        if not terms:
            return []
        return [
            f"site:{cls.domain}/es/marketplace/productos/ {terms}",
            f"site:{cls.domain} {terms}",
            f"{cls.domain} {terms}",
        ]

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        queries = self.build_queries(market, target_segment, geography)
        if not queries:
            return []  # nothing to search; not a degraded source
        hits, used_query, errors, queried_ok = [], None, [], 0
        for query in queries:
            try:
                raw = self._search_searxng(query) or []
            except Exception as exc:
                errors.append(f"{type(exc).__name__}: {str(exc)[:150]}")
                continue
            queried_ok += 1
            in_domain = [
                r for r in raw
                if isinstance(r, dict)
                and _in_domain(str(r.get("url") or ""), self.domain)
                and str(r.get("title") or "").strip()
            ][:MAX_ITEMS]
            if in_domain:
                hits, used_query = in_domain, query
                break
        if not hits:
            if queried_ok == 0 and errors:
                return [self.degraded(
                    area,
                    reason=f"{self.name}_searxng_error",
                    detail="; ".join(errors)[:200],
                )]
            return [self.degraded(
                area,
                reason=f"{self.name}_no_results",
                detail=f"no {self.domain} results for the query ladder",
            )]
        return self._to_evidence(area, used_query, hits, geography)

    def _search_searxng(self, query: str) -> list:
        """GET SearXNG JSON search (mockable seam). Returns the results list."""
        response = requests.get(
            os.getenv("TRAILSEARCH_SEARXNG_URL", "http://localhost:8081") + "/search",
            params={"q": query, "format": "json"},
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json() or {}
        return data.get("results") or []

    def _fetch_product(self, url: str) -> dict:
        """Cheap best-effort page fetch: visible title/price plus observed
        reviews/sales counts when the payload exposes them (T3 / S2.2;
        mockable seam). Raises on failure; callers keep the seed item anyway."""
        response = requests.get(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Language": "es-AR,es;q=0.9,en;q=0.5",
            },
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        html_text = response.text or ""
        title = None
        match = _TITLE_RE.search(html_text)
        if match:
            cleaned = " ".join(match.group(1).split())[:200]
            title = cleaned or None
        price = None
        currency = None
        price_match = _PRICE_RE.search(html_text)
        if price_match:
            price = _parse_price(price_match.group(2))
            if price is not None:
                currency = price_match.group(1).upper()
        reviews_count = _observed_count(
            _REVIEWS_JSON_RE.search(html_text),
            _REVIEWS_TEXT_RE.search(html_text),
        )
        sales_count = _observed_count(
            _SALES_JSON_RE.search(html_text),
            _SALES_TEXT_RE.search(html_text),
        )
        return {
            "title": title,
            "price": price,
            "currency": currency,
            "sales_count": sales_count,
            "reviews_count": reviews_count,
        }

    def _to_evidence(self, area, query, hits, geography) -> list:
        items = []
        for hit in hits:
            url = str(hit.get("url") or "").strip()
            title = " ".join(str(hit.get("title") or "").split())[:200]
            page = None
            try:
                page = self._fetch_product(url)
            except Exception:
                page = None  # best-effort: the seed item is emitted anyway
            price = page.get("price") if isinstance(page, dict) else None
            currency = page.get("currency") if isinstance(page, dict) else None
            # T3 (S2.2): additive — legacy page dicts without the keys keep
            # None (nothing fabricated).
            sales_count = page.get("sales_count") if isinstance(page, dict) else None
            reviews_count = page.get("reviews_count") if isinstance(page, dict) else None
            observation = (
                f"Hotmart seed '{query}': '{title}' — seeded from search; "
                f"product page not yet extracted"
            )
            if price is not None:
                observation += (
                    f"; best-effort page fetch observed {price}"
                    + (f" {currency}" if currency else "")
                )
            if reviews_count is not None:
                observation += f"; {reviews_count} reviews observed on the page"
            if sales_count is not None:
                observation += f"; {sales_count} sales observed on the page"
            items.append(make_evidence(
                area,
                source=f"connector:{self.name}",
                url=url,
                title=title,
                observation=observation,
                evidence_type=self.evidence_type,
                source_type=self.source_type,
                confidence="low",  # seeded, not yet extracted (T3 crawls it)
                data_mode=None,
                source_metadata={
                    "provider": self.name,
                    "query": query,
                    "seeded_from": "searxng",
                    "is_synthetic": False,
                    "geography_context": geography,
                    "commercial": {
                        "marketplace": self.marketplace,
                        "price": price,
                        "currency": currency,
                        "sales_count": sales_count,
                        "reviews_count": reviews_count,
                    },
                    "page": page if isinstance(page, dict) else None,
                },
            ))
        return items


__all__ = ["HotmartConnector"]