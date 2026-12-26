"""Full-page enrichment connector (T3 / S1, S2; wave 3 T5 / S2).

For evidence URLs on known marketplace domains, fetch the actual page
(short timeout, browser-like User-Agent) and run ``extract_commercial_info``
over the FULL page text (not the search snippet) to fill price / sales /
reviews / marketplace. Wave 3 T5 (S2/D8) additionally extends the same
full-text extraction to the top-N non-marketplace evidence items ranked by
search_score, bounded so fetches never grow unbounded. Fetch failures or
pages without commercial data return nothing extra — no fabrication.
"""
from app.services.research.url_dedup import normalized_url_key
from app.services.research.commercial_extraction import (
    _extract_marketplace,
    extract_commercial_info,
)
from app.services.research.connectors.base import EvidenceProvider, make_evidence

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
REQUEST_TIMEOUT = 6
MAX_URLS = 8
# Wave 3 T5 (S2/D8): bounded top-N non-marketplace enrichment. Rationale for 5:
# a moderate extension that keeps total fetches per run bounded at
# MAX_URLS + 5 (<=13) while still reaching the strongest non-marketplace
# evidence. Ranking is deterministic (search_score desc, then normalized url
# key); no crawling beyond the evidence URLs is ever performed.
MAX_NON_MARKETPLACE_URLS = 5

COMMERCIAL_FIELDS = ("marketplace", "price", "currency", "sales_count", "reviews_count")
NUMERIC_FIELDS = ("price", "sales_count", "reviews_count")


def _http_get(url, headers=None, timeout=REQUEST_TIMEOUT):
    """Single HTTP seam so tests can monkeypatch it deterministically."""
    import requests
    return requests.get(url, headers=headers, timeout=timeout)


def _html_to_text(html: str) -> str:
    """Strip markup so extraction runs over the full page text."""
    from bs4 import BeautifulSoup
    return BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)


def _evidence_score(item) -> float:
    """Numeric search_score for deterministic ranking; 0.0 when absent/invalid."""
    try:
        return float(item.get("search_score") or 0)
    except (TypeError, ValueError):
        return 0.0


class PageEnrichmentProvider(EvidenceProvider):
    """Fetch marketplace pages and extract commercial data from full content."""

    name = "page_enrichment"
    evidence_type = "enriched_page"
    source_type = "enriched_page"

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        results = []
        seen = set()
        non_marketplace = []
        for item in (evidence or []):
            url = item.get("url") or ""
            if not url:
                continue
            if _extract_marketplace(url) is None:
                # Wave 3 T5 (S2/D8): candidate for the bounded top-N pass.
                # Shared normalized key, same as worker/aggregator dedup.
                key = normalized_url_key(url)
                if key not in seen:
                    non_marketplace.append((key, item))
                continue
            key = url.lower().split("?")[0].rstrip("/")
            if key in seen:
                continue
            seen.add(key)
            if len(seen) > MAX_URLS:
                # Marketplace budget exhausted (same fetch bound as before);
                # keep scanning so non-marketplace candidates are still collected.
                continue
            enriched = self._enrich(area, item, url)
            if enriched:
                results.append(enriched)

        # Wave 3 T5 (S2/D8): bounded top-N non-marketplace pass. Deterministic
        # ranking — search_score desc, then normalized url key asc — and a hard
        # cap of MAX_NON_MARKETPLACE_URLS fetches; no crawling beyond evidence.
        non_marketplace.sort(key=lambda pair: (-_evidence_score(pair[1]), pair[0]))
        for key, item in non_marketplace[:MAX_NON_MARKETPLACE_URLS]:
            if key in seen:
                continue
            seen.add(key)
            enriched = self._enrich(area, item, item.get("url"))
            if enriched:
                results.append(enriched)
        return results

    def _enrich(self, area, item, url):
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
        try:
            response = _http_get(url, headers=headers, timeout=REQUEST_TIMEOUT)
        except Exception:
            return None  # fetch failure: no extra evidence, no fabrication
        if getattr(response, "status_code", None) != 200:
            return None
        try:
            html = getattr(response, "text", "") or ""
        except Exception:
            return None
        text = _html_to_text(html)
        if not text.strip():
            return None
        commercial = extract_commercial_info(text, url)
        if not any(commercial.get(field) is not None for field in NUMERIC_FIELDS):
            return None  # no commercial data on the page: return nothing extra
        title = str(item.get("title") or "").strip() or url
        return make_evidence(
            area,
            source=url,
            url=url,
            title=title,
            observation=self._describe(commercial),
            evidence_type=self.evidence_type,
            source_type=self.source_type,
            confidence="medium",
            data_mode=None,
            source_metadata={
                "provider": self.name,
                "enrichment": commercial,
                "provenance": {
                    "method": "full_page_fetch",
                    "fetched_url": url,
                    "text_chars": len(text),
                    "note": "commercial fields extracted from full page content, not the search snippet",
                },
            },
        )

    @staticmethod
    def _describe(commercial) -> str:
        parts = []
        if commercial.get("marketplace"):
            parts.append(f"marketplace {commercial['marketplace']}")
        if commercial.get("price") is not None:
            currency = commercial.get("currency") or ""
            parts.append(f"price {commercial['price']:g} {currency}".strip())
        if commercial.get("sales_count") is not None:
            parts.append(f"{commercial['sales_count']} sales")
        if commercial.get("reviews_count") is not None:
            parts.append(f"{commercial['reviews_count']} reviews")
        return "Full page content shows: " + ", ".join(parts)


__all__ = ["PageEnrichmentProvider", "USER_AGENT"]