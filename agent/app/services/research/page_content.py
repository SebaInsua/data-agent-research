"""Deep-scraping page text layer (research-wave-6 T1 / S1).

Turns an evidence URL into clean page text so downstream extraction runs over
real content instead of regex-stripped HTML snippets. ``fetch_page_text``
fetches with a browser-like User-Agent and a short timeout, extracts clean
text via ``trafilatura.extract`` (``output_format="markdown"``), and falls
back to requests + tag stripping (same pattern as
``connectors/page_enrichment.py::_html_to_text``) when trafilatura fails or
returns nothing. The result is capped and cached per URL within the run.

Cache choice (documented): a MODULE-LEVEL dict ``_RUN_CACHE`` keyed by
``(url, timeout)``. One research run lives in one process, so the module dict
gives exactly the "cache per URL within the run" semantics without threading
state through callers; callers that need isolated scoping may pass an explicit
``cache`` dict instead. Only SUCCESSFUL fetches are cached — failures are
retried on the next call. The cached value reflects the ``max_chars`` cap of
the first fetch (the key does not include ``max_chars``).

Sacred rule: ANY network failure returns ``None`` — nothing in this module
raises into the caller.
"""
import logging
import re

_LOGGER = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
# Wave 7 T5: some WAFs fingerprint the exact browser UA (live probe 2026:
# internal-pages.hotmart.com → 403 for Chrome/124, 200 for Firefox/126).
FALLBACK_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) "
    "Gecko/20100101 Firefox/126.0"
)
DEFAULT_TIMEOUT = 15
DEFAULT_MAX_CHARS = 12000

# Module-level per-run cache: key (url, timeout) -> capped text. Successful
# fetches only; see the module docstring for the documented choice.
_RUN_CACHE: dict = {}

# Wave 7 T3: deterministic meta-tag facts (price/currency) observed during
# each successful fetch, keyed by URL. Gumroad renders product:price:amount
# server-side; trafilatura eats the JS widget, so the LLM never sees it.
_META_CACHE: dict = {}


def _http_get(url, headers=None, timeout=DEFAULT_TIMEOUT):
    """Single HTTP seam so tests can monkeypatch it deterministically
    (same pattern as connectors/page_enrichment._http_get)."""
    import requests
    return requests.get(url, headers=headers, timeout=timeout)


def _html_to_text(html: str) -> str:
    """Strip markup so extraction runs over the page text (same pattern as
    connectors/page_enrichment._html_to_text)."""
    from bs4 import BeautifulSoup
    return BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)


def _extract_text(html: str) -> str | None:
    """Clean text extraction: trafilatura markdown first, tag-strip fallback.
    Never raises."""
    try:
        import trafilatura
        extracted = trafilatura.extract(
            html,
            output_format="markdown",
            include_links=False,
            include_images=False,
        )
        if isinstance(extracted, str) and extracted.strip():
            return extracted
    except Exception as exc:
        _LOGGER.warning(
            "page_content: trafilatura failed (%s: %s); using html fallback",
            type(exc).__name__, exc,
        )
    try:
        text = _html_to_text(html)
    except Exception as exc:
        _LOGGER.warning(
            "page_content: html fallback failed (%s: %s)",
            type(exc).__name__, exc,
        )
        return None
    return text.strip() or None


def extract_meta_facts(html: str) -> dict | None:
    """Deterministic numeric facts from meta tags (never raises).

    Reads ``product:price:amount``/``product:price:currency`` (Gumroad) with
    an ``og:price:*`` fallback (other marketplaces). Returns
    ``{"price": float, "currency": str | None}`` or None when no parsable
    price is present.
    """
    try:
        text = html or ""
        amount = None
        currency = None
        for prop in ("product:price:amount", "og:price:amount"):
            match = re.search(
                r'<meta[^>]*\b' + prop + r'[^>]*\bcontent="([^"]+)"',
                text, re.IGNORECASE,
            ) or re.search(
                r'<meta[^>]*\bcontent="([^"]+)"[^>]*\b' + prop,
                text, re.IGNORECASE,
            )
            if match:
                amount = match.group(1)
                break
        for prop in ("product:price:currency", "og:price:currency"):
            match = re.search(
                r'<meta[^>]*\b' + prop + r'[^>]*\bcontent="([^"]+)"',
                text, re.IGNORECASE,
            )
            if match:
                currency = match.group(1).strip().upper()
                break
        price = float(str(amount).strip()) if amount else None
        if price is None:
            return None
        return {"price": price, "currency": currency}
    except Exception:
        return None


def meta_facts_for(url: str) -> dict | None:
    """Meta-tag facts cached during the last successful fetch of ``url``."""
    return _META_CACHE.get(url)


def fetch_page_text(
    url: str,
    timeout: int = DEFAULT_TIMEOUT,
    max_chars: int = DEFAULT_MAX_CHARS,
    cache: dict | None = None,
) -> str | None:
    """Clean text for ``url``, or ``None`` on ANY failure (never raises).

    ``cache`` defaults to the module-level ``_RUN_CACHE`` (keyed
    ``(url, timeout)``); pass an explicit dict for isolated scoping. Only
    successful fetches are cached. The returned text is capped to
    ``max_chars``.
    """
    store = _RUN_CACHE if cache is None else cache
    key = (url, timeout)
    if key in store:
        return store[key]

    headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
    try:
        response = _http_get(url, headers=headers, timeout=timeout)
    except Exception as exc:
        _LOGGER.warning(
            "page_content: fetch %s failed (%s: %s)",
            url, type(exc).__name__, exc,
        )
        return None
    status_code = getattr(response, "status_code", None)
    # Wave 7 T5: one best-effort retry with the fallback UA on 403 (never
    # raised; a second failure or error is still None).
    if status_code == 403:
        try:
            response = _http_get(
                url,
                headers={
                    "User-Agent": FALLBACK_USER_AGENT,
                    "Accept": "text/html",
                },
                timeout=timeout,
            )
        except Exception as exc:
            _LOGGER.warning(
                "page_content: 403 retry %s failed (%s: %s)",
                url, type(exc).__name__, exc,
            )
            return None
        status_code = getattr(response, "status_code", None)
    if status_code != 200:
        _LOGGER.warning("page_content: fetch %s -> HTTP %s", url, status_code)
        return None
    try:
        html = getattr(response, "text", "") or ""
    except Exception as exc:
        _LOGGER.warning("page_content: unreadable body for %s (%s)", url, exc)
        return None

    # Wave 7 T3: cache deterministic meta facts before text extraction —
    # they survive even when the page text is empty or trafilatura fails.
    if url not in _META_CACHE:
        _META_CACHE[url] = extract_meta_facts(html)

    text = _extract_text(html)
    if not text:
        return None
    result = text[:max_chars]
    store[key] = result
    return result