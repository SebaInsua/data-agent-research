"""Product page crawl with LLM fact extraction (wave 6 T3, S1/S2).

Downgrades the research evidence from "links + snippets" to extracted facts:
for every marketplace product URL already present in the evidence list, the
page is fetched (:func:`page_content.fetch_page_text`) and read by the local
LLM (:func:`fact_extraction.extract_facts`), which returns structured facts
(price, currency, rating, reviews_count, sales_count, title, pain_points,
claims). Facts attach to the evidence item under a new ``facts`` key and the
numeric commercial fields merge into ``source_metadata`` when absent.

Gating (both flags must be on; defaults off so the regression suite stays
green without Strata and without network crawls):

- ``RESEARCH_PAGE_EXTRACTION`` — opt-in (``1``/``true``/``yes``/``on``):
  enables the page fetch layer.
- ``RESEARCH_FACT_EXTRACTION`` — opt-in: enables the LLM fact extraction
  (read through :func:`fact_extraction._fact_enabled`).

Sacred rule: ``enrich_product_facts`` never raises. A failing fetch or a
failing extraction skips that item (warning log); the evidence list is only
ever enriched, never damaged.
"""

from __future__ import annotations

import logging
import os
from urllib.parse import urlparse

from app.services.research.url_dedup import normalized_url_key
from app.services.research.commercial_extraction import _extract_marketplace
from app.services.research.fact_extraction import _fact_enabled, extract_facts
from app.services.research.page_content import fetch_page_text, meta_facts_for

LOGGER = logging.getLogger(__name__)

# Upper bound of product pages crawled per research run (each crawl is one
# HTTP fetch plus, when enabled, one local LLM call).
MAX_PRODUCT_CRAWLS = 10

# Path segments that mark a marketplace URL as a non-product page (live wave 6
# diagnosis: the SearXNG site: ladder seeds homepages, logins, help sections
# and dashboards; crawling them wastes the cap on nav junk or 403 walls).
_JUNK_PATH_SEGMENTS = frozenset({
    "login", "signin", "sign-in", "signup", "log-in", "logout",
    "help", "support", "faq", "dashboard", "home", "auth", "oauth", "sso",
    "accounts", "account", "about", "blog", "category", "categories",
    "search", "pricing", "mi-cuenta", "ayuda", "reports", "perfil",
    "settings",
})

# S2 (research-wave-7): app subdomains are never product pages regardless of
# path shape (live r2b burned cap slots on help.*, app-vlc.*, sso.*, club.*
# and internal-pages.* pages). Checked against the lowercased hostname.
_JUNK_HOST_PREFIXES = (
    "help.", "app.", "app-vlc.", "sso.", "club.", "accounts.", "account.",
    "support.", "internal-pages.", "status.", "blog.", "careers.",
    "developers.", "docs.", "api.",
)


def _is_product_url(url: str) -> bool:
    """True when the marketplace URL looks like a product page.

    Rejects app/help subdomains, root/home pages (empty path), pages whose
    path contains a known junk segment (login/help/dashboard/...), and paths
    with no segment of at least 3 characters (bare language prefixes like
    /la, /es).
    """
    hostname = (urlparse(url).hostname or "").lower()
    if hostname.startswith(_JUNK_HOST_PREFIXES):
        return False
    path = (urlparse(url).path or "").strip("/")
    if not path:
        return False
    segments = [segment for segment in path.split("/") if segment]
    lowered = {segment.lower() for segment in segments}
    if lowered & _JUNK_PATH_SEGMENTS:
        return False
    return any(len(segment) >= 3 for segment in segments)

# Numeric/textual commercial fields merged into source_metadata when the
# item does not already carry a value (existing values win; nothing is
# overwritten or fabricated).
_FACT_MERGE_FIELDS = ("price", "currency", "sales_count", "reviews_count", "rating")


def _page_extraction_enabled() -> bool:
    """RESEARCH_PAGE_EXTRACTION opt-in: enabled only for the truthy set."""
    return os.getenv("RESEARCH_PAGE_EXTRACTION", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def _connector_numeric_facts(item: dict) -> dict:
    """Numeric facts the connector already observed (gumroad data-page).

    The Gumroad discover data-page carries ``price_cents`` and
    ``ratings{count,average}`` in ``source_metadata``; when the product-page
    crawl (LLM + meta tags) yields no value, these observed numbers backfill
    the facts dict (research-wave-7 S3).
    """
    metadata = item.get("source_metadata")
    if not isinstance(metadata, dict):
        return {}
    commercial = metadata.get("commercial")
    if not isinstance(commercial, dict):
        commercial = {}
    product = metadata.get("product")
    if not isinstance(product, dict):
        product = {}
    candidates = {
        "price": (commercial.get("price"), product.get("price")),
        "currency": (commercial.get("currency"), product.get("currency")),
        "rating": (product.get("rating_average"),),
        "reviews_count": (
            commercial.get("reviews_count"), product.get("rating_count"),
        ),
        "sales_count": (commercial.get("sales_count"),),
    }
    facts: dict = {}
    for field, values in candidates.items():
        for value in values:
            if value is not None:
                facts[field] = value
                break
    return facts


def _commercial_bucket(item: dict) -> dict | None:
    """The commercial dict of an evidence item (nested or flat), or None.

    Mirrors ``candidate_scoring._commercial_metadata``: the worker stores the
    adapter's commercial dict either nested under ``commercial`` or flat as
    ``source_metadata``.
    """
    metadata = item.get("source_metadata")
    if not isinstance(metadata, dict):
        return None
    nested = metadata.get("commercial")
    if isinstance(nested, dict):
        return nested
    if "marketplace" in metadata:
        return metadata
    return None


def enrich_product_facts(evidence: list, market: str | None = None) -> int:
    """Crawl marketplace product pages and attach extracted facts in place.

    Returns the number of evidence items that received a ``facts`` dict.
    Items are skipped (never raised on) when: a flag is off (whole call
    short-circuits), the URL is not a known marketplace, the URL was already
    crawled in this call, the fetch returns no text, the extraction returns
    None, or any unexpected exception escapes. The crawl cap is
    ``MAX_PRODUCT_CRAWLS`` distinct marketplace URLs per call.
    """
    if not (_page_extraction_enabled() and _fact_enabled()):
        return 0

    attached = 0
    crawled = 0
    seen: set[str] = set()

    for item in evidence:
        if crawled >= MAX_PRODUCT_CRAWLS:
            break
        # Wave 6 T6 fix: only commercial/connector evidence is a product
        # candidate — plain search hits on marketplace domains (homepages,
        # login walls, help sections) are not products and wasted the cap.
        # evidence_type is "connector" for connector-sourced items (the
        # worker's tag), "commercial" for the commercial bucket.
        is_product_evidence = (
            item.get("evidence_type") in ("commercial", "connector")
            or str(item.get("source") or "").startswith("connector:")
        )
        if not is_product_evidence:
            continue
        url = item.get("url") or ""
        if not url or _extract_marketplace(url) is None:
            continue
        if not _is_product_url(url):
            continue
        key = normalized_url_key(url)
        if not key or key in seen:
            continue
        seen.add(key)
        crawled += 1
        try:
            text = fetch_page_text(url)
            if not text:
                continue
            facts = extract_facts(text, market=market) or {}
            # Wave 7 T3: deterministic backfill — meta tags first (the real
            # product page), then connector data-page metadata; existing LLM
            # values always win (merge-only-when-None).
            meta = meta_facts_for(url) or {}
            connector = _connector_numeric_facts(item)
            for field in ("price", "currency", "rating", "reviews_count",
                          "sales_count"):
                if facts.get(field) is None:
                    value = meta.get(field)
                    if value is None:
                        value = connector.get(field)
                    if value is not None:
                        facts[field] = value
            if not facts:
                continue
            item["facts"] = facts
            bucket = _commercial_bucket(item)
            if bucket is not None:
                for field in _FACT_MERGE_FIELDS:
                    if facts.get(field) is not None and bucket.get(field) is None:
                        bucket[field] = facts[field]
            attached += 1
        except Exception as exc:  # sacred: a bad page never kills the run
            LOGGER.warning(
                "product crawl failed for %s: %s: %s",
                url, type(exc).__name__, str(exc)[:150],
            )

    if crawled:
        LOGGER.info(
            "product facts: %d attached of %d crawled marketplace pages",
            attached, crawled,
        )
    return attached