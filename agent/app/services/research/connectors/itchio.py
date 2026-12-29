"""itch.io search connector (wave-6 T4 / S2).

itch.io exposes a scrapeable keyword search (``https://itch.io/search?q=...``)
and is scraping-friendly (live probe, 2026: HTTP 200, ``game_cell`` markup
with ``game_title`` links, ``price_value`` and ``game_author``). Results are
parsed into evidence items with title, URL, visible price and creator;
anything not visible is None — never fabricated. T3 (S2.2): sales/ratings
counts are parsed from the cell window when the search payload shows them;
when it does not, they stay None.

SearXNG is not involved: itch.io's own search is used directly.
"""
import html as html_lib
import re

import requests

from app.services.research.connectors.base import EvidenceProvider, make_evidence

ITCH_SEARCH_URL = "https://itch.io/search"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)
MAX_ITEMS = 8
_TIMEOUT = (5, 15)

# Heuristic cell parsing (probe-verified markup): each title link opens a
# cell; the window up to the next title link carries that cell's price and
# author blocks. itch.io rotates attribute order between responses (live
# probe, 2026: href sometimes follows data-label/data-action instead of
# class), so every regex here is attribute-order independent: the title
# anchor is matched by its class (contains "title"), and href is extracted
# from the matched tag separately.
_TITLE_RE = re.compile(
    r'<a\b(?=[^>]*\bclass="[^"]*\btitle\b[^"]*")[^>]*>([^<]+)</a>', re.I
)
_HREF_RE = re.compile(r'\bhref="([^"]+)"')
_AUTHOR_RE = re.compile(
    r'<div class="game_author"><a\b[^>]*>([^<]+)</a>', re.I
)
_PRICE_RE = re.compile(r'<div class="price_value">([^<]+)</div>', re.I)

# T3 (S2.2): observed sales/ratings counts in the cell window. Conservative
# markers only — no count is ever inferred from prose without these words.
_SALES_TEXT_RE = re.compile(
    r"(\d[\d.,]*)\s*(?:sales|sold|vendidos|ventas vendidas)", re.I
)
_REVIEWS_TEXT_RE = re.compile(
    r"(\d[\d.,]*)\s*(?:ratings?|reviews?|valoraciones|opiniones)", re.I
)


def _parse_count(raw):
    """Normalize an observed count string ("1.204", "87") to int; None when
    nothing numeric is observed. Count separators are thousands separators,
    so every non-digit is dropped."""
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    return int(digits) if digits else None


def _parse_price(raw: str):
    """Normalize a raw amount string ("$5", "12,99") to float; None when
    unparseable. The symbol is not mapped to a currency code (not fabricated).
    """
    digits = re.sub(r"[^\d.,]", "", raw or "")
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


class ItchioConnector(EvidenceProvider):
    """itch.io search connector: real game/asset data by keyword."""

    name = "itchio"
    evidence_type = "connector"
    source_type = "itchio"

    @staticmethod
    def build_query(market=None, target_segment=None, geography=None):
        """Search keyword: first entry of target segment, then market
        (gumroad convention: multi-entry segments searched verbatim return
        no useful hits). ``geography`` is not used: itch.io is global and
        geography relevance is scored downstream."""
        for term in (target_segment, market):
            if not term or not str(term).strip():
                continue
            first = str(term).split("/")[0].strip()
            if first:
                return " ".join(first.split())
        return None

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        query = self.build_query(market, target_segment, geography)
        if not query:
            return []  # nothing to search; not a degraded source
        try:
            html_text = self._fetch_html(query)
        except Exception as exc:
            return [self.degraded(
                area,
                reason=f"itchio_fetch_{type(exc).__name__}",
                detail=str(exc)[:200],
            )]
        products = self._parse_search(html_text)
        if not products:
            return [self.degraded(
                area,
                reason="itchio_no_results",
                detail=f"no itch.io results for query '{query}'",
            )]
        return self._to_evidence(area, query, products, geography)

    def _fetch_html(self, query: str) -> str:
        """Live GET of the itch.io search page (mockable seam)."""
        response = requests.get(
            ITCH_SEARCH_URL,
            params={"q": query},
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Language": "es-AR,es;q=0.9,en;q=0.5",
            },
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        return response.text or ""

    @staticmethod
    def _parse_search(html_text: str) -> list:
        """Parse game cells: title link opens a cell; the window up to the
        next title link carries the cell's price and author. Deduped by URL,
        capped at MAX_ITEMS."""
        products = []
        seen = set()
        matches = list(_TITLE_RE.finditer(html_text or ""))
        for index, match in enumerate(matches):
            href_match = _HREF_RE.search(match.group(0))
            url = href_match.group(1).strip() if href_match else ""
            # Live titles carry HTML entities (&#039;): unescape to real text.
            title = html_lib.unescape(
                " ".join(match.group(1).split())
            )[:200]
            if not url or not title:
                continue
            key = url.lower().rstrip("/")
            if key in seen:
                continue
            seen.add(key)
            end = (
                matches[index + 1].start()
                if index + 1 < len(matches) else len(html_text)
            )
            window = html_text[match.end():end]
            author_match = _AUTHOR_RE.search(window)
            price_match = _PRICE_RE.search(window)
            sales_match = _SALES_TEXT_RE.search(window)
            reviews_match = _REVIEWS_TEXT_RE.search(window)
            products.append({
                "title": title,
                "url": url,
                "creator": (
                    html_lib.unescape(author_match.group(1).strip())
                    if author_match else None
                ),
                "price": _parse_price(price_match.group(1)) if price_match else None,
                "sales_count": _parse_count(sales_match.group(1)) if sales_match else None,
                "reviews_count": _parse_count(reviews_match.group(1)) if reviews_match else None,
            })
            if len(products) >= MAX_ITEMS:
                break
        return products

    def _to_evidence(self, area, query, products, geography) -> list:
        items = []
        for product in products:
            price = product["price"]
            sales_count = product.get("sales_count")
            reviews_count = product.get("reviews_count")
            price_text = f"{price}" if price is not None else "precio n/d"
            observation = (
                f"itch.io '{query}': '{product['title']}' — {price_text}"
            )
            if product.get("creator"):
                observation += f", creator {product['creator']}"
            if sales_count is not None:
                observation += f", {sales_count} sales observed"
            if reviews_count is not None:
                observation += f", {reviews_count} ratings observed"
            items.append(make_evidence(
                area,
                source=f"connector:{self.name}",
                url=product["url"],
                title=product["title"],
                observation=observation,
                evidence_type=self.evidence_type,
                source_type=self.source_type,
                confidence="medium",  # parsed from the live search page
                data_mode=None,
                source_metadata={
                    "provider": self.name,
                    "query": query,
                    "is_synthetic": False,
                    "geography_context": geography,
                    "commercial": {
                        "marketplace": "itch.io",
                        "price": price,
                        "currency": None,
                        "sales_count": sales_count,
                        "reviews_count": reviews_count,
                    },
                    "product": {
                        "name": product["title"],
                        "price": price,
                        "creator": product.get("creator"),
                        "sales_count": sales_count,
                        "reviews_count": reviews_count,
                    },
                },
            ))
        return items


__all__ = ["ItchioConnector"]