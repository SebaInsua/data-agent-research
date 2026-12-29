"""Etsy URL-seeded connector (wave-6 T4 / S2) — best-effort by design.

Etsy blocks direct search scraping with 403+captcha (documented dead end),
so this connector seeds via SearXNG: it queries ``site:etsy.com <terms>`` and,
because the ``site:`` operator returned off-domain junk with the current
engine configuration (live probe, 2026), falls back to the plain
``etsy.com <terms>`` query. Only partial hit coverage is expected — captcha
blocks are the norm, not errors, so no direct page fetch is attempted here.
T3 audit (S2.2): Etsy stays seed-only — the scraper block is documented and
no fetch infra fits, so price/sales/reviews remain documented-unavailable
(None, never fabricated). Items are marked as seeded and the observation
stays honest («seeded from search; product page not yet extracted»).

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


def _in_domain(url: str, domain: str) -> bool:
    """True when the URL hostname is the domain or a subdomain of it."""
    try:
        hostname = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return bool(hostname) and (hostname == domain or hostname.endswith("." + domain))


class EtsyConnector(EvidenceProvider):
    """Etsy URL-seeded connector: SearXNG seeds etsy.com listing URLs.

    Deliberately has no ``_fetch_product``: Etsy serves 403+captcha to
    scrapers, so a direct page fetch would only burn time and produce blocked
    noise. Seeds only.
    """

    name = "etsy"
    evidence_type = "connector"
    source_type = "etsy"
    domain = "etsy.com"
    marketplace = "Etsy"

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
        """Query ladder: listing-path seed, site: form, plain fallback.

        Wave 7 T4 (residual R4): ``site:etsy.com/listing/`` gives SearXNG the
        product URL shape directly (listing pages); the broad and plain forms
        remain as fallthrough.
        """
        terms = cls._search_terms(market, target_segment)
        if not terms:
            return []
        return [
            f"site:{cls.domain}/listing/ {terms}",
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

    def _to_evidence(self, area, query, hits, geography) -> list:
        items = []
        for hit in hits:
            url = str(hit.get("url") or "").strip()
            title = " ".join(str(hit.get("title") or "").split())[:200]
            observation = (
                f"Etsy seed '{query}': '{title}' — seeded from search; "
                f"product page not yet extracted"
            )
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
                        "price": None,
                        "currency": None,
                        "sales_count": None,
                        "reviews_count": None,
                    },
                    "page": None,
                },
            ))
        return items


__all__ = ["EtsyConnector"]