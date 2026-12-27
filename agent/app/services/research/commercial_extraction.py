"""Structured commercial extraction from search result content (S1 / B1).

Turns raw search results into 'opportunities' by extracting marketplace,
price, currency and sales/review counts from the result URL and content.
All fields are optional: anything not confidently found is None.
"""
import re
import unicodedata
from urllib.parse import urlparse

# Suffix-matched marketplace domains (case-insensitive).
MARKETPLACE_DOMAINS = {
    "gumroad.com": "Gumroad",
    "etsy.com": "Etsy",
    "hotmart.com": "Hotmart",
    "mercadolibre.com": "MercadoLibre",
    "mercadolibre.com.ar": "MercadoLibre",
    "mercadolivre.com": "MercadoLibre",
    "appsumo.com": "AppSumo",
    "ebay.com": "eBay",
    "ebay.es": "eBay",
    "ebay.it": "eBay",
    "ebay.ca": "eBay",
    "ebay.com.ar": "eBay",
    "amazon.com": "Amazon",
    "amazon.es": "Amazon",
    "amazon.it": "Amazon",
    "amazon.ca": "Amazon",
    "amazon.com.ar": "Amazon",
    "amazon.com.mx": "Amazon",
    "amazon.com.br": "Amazon",
    "myshopify.com": "Shopify",
    "kiwify.com": "Kiwify",
    "payhip.com": "Payhip",
    "itch.io": "itch.io",
}

# Currency-anchored amounts. Longer anchors first so "US$" is not split,
# and "R$" before "$". An optional "$" between anchor and digits covers
# forms like "ARS $5000".
_AMOUNT_RE = re.compile(
    r"(US\$|USD|ARS|R\$|\$|€)\s*(\$)?\s*([0-9][0-9.,]*)",
    re.IGNORECASE,
)

# Sales/reviews hints, matched against accent-stripped lowercase text so
# "reseñas" matches as "resenas". Wave 3 T6 (S3/D9): CA/IT/PT/FR forms added
# alongside the original EN/ES ones; all alternatives are accent-free and
# digits-anchored, mirroring the existing pattern style.
_SALES_RE = re.compile(
    r"(\d[\d.,]*)\s*(?:"
    r"sales|sold|ventas|vendidos"
    r"|vendes|venuts|venduts|vendudes"
    r"|vendite|venduti|vendute|venduto"
    r"|vendas|vendidas"
    r"|ventes|vendus|vendues)"
)
_REVIEWS_RE = re.compile(
    r"(\d[\d.,]*)\s*(?:"
    r"reviews|resenas|opiniones|ratings|calificaciones"
    r"|ressenyes|valoracions|opinions"
    r"|recensioni|valutazioni|opinioni"
    r"|avaliacoes|opinioes"
    r"|avis|evaluations)"
)


def _strip_accents(text: str) -> str:
    """Lowercase and strip accents for case/accent-insensitive matching."""
    decomposed = unicodedata.normalize("NFD", text)
    without_marks = "".join(c for c in decomposed if not unicodedata.combining(c))
    return without_marks.lower()


def _extract_marketplace(url: str) -> str | None:
    """Map the URL hostname to a marketplace via case-insensitive suffix match."""
    try:
        hostname = (urlparse(url).hostname or "").lower()
    except ValueError:
        return None
    if not hostname:
        return None
    for domain, marketplace in MARKETPLACE_DOMAINS.items():
        if hostname == domain or hostname.endswith("." + domain):
            return marketplace
    return None


def _parse_amount(raw: str) -> float | None:
    """Normalize a raw amount string to a float.

    The last separator group is a decimal separator when it has 1-2 digits;
    otherwise separators are thousands separators. Ambiguous or unparseable
    input returns None.
    """
    digits = raw.strip()
    if not digits or not any(ch.isdigit() for ch in digits):
        return None

    sep_index = max(digits.rfind(","), digits.rfind("."))
    if sep_index >= 0:
        trailing = digits[sep_index + 1:]
        if not trailing or not trailing.isdigit():
            return None
        if 1 <= len(trailing) <= 2:
            # Last separator is decimal; the others are thousands separators.
            integer_part = digits[:sep_index]
            for sep in ",.":
                integer_part = integer_part.replace(sep, "")
            if not integer_part.isdigit():
                return None
            normalized = f"{integer_part}.{trailing}"
        else:
            # Last separator is a thousands separator.
            normalized = "".join(
                ch for ch in digits if ch.isdigit()
            )
            if not normalized:
                return None
    else:
        if not digits.isdigit():
            return None
        normalized = digits

    try:
        return float(normalized)
    except ValueError:
        return None


def _parse_count(raw: str) -> int | None:
    """Parse a sales/reviews count conservatively; None when unparseable."""
    amount = _parse_amount(raw)
    if amount is None:
        return None
    return int(amount)


def _extract_price(text: str) -> tuple[float | None, str | None]:
    """Extract the first parseable currency-anchored amount."""
    for match in _AMOUNT_RE.finditer(text):
        anchor, _, raw = match.group(1), match.group(2), match.group(3)
        amount = _parse_amount(raw)
        if amount is None:
            # First anchored amount is ambiguous: be conservative.
            return None, None
        currency = anchor.upper() if anchor.upper() in ("USD", "ARS") else anchor
        return amount, currency
    return None, None


def extract_commercial_info(text: str, url: str) -> dict:
    """Extract commercial signals from result content and URL.

    Returns exactly: marketplace, price (float), currency (str),
    sales_count (int), reviews_count (int) — None when not found.
    """
    text = text or ""
    normalized = _strip_accents(text)

    price, currency = _extract_price(text)

    sales_match = _SALES_RE.search(normalized)
    sales_count = _parse_count(sales_match.group(1)) if sales_match else None

    reviews_match = _REVIEWS_RE.search(normalized)
    reviews_count = _parse_count(reviews_match.group(1)) if reviews_match else None

    return {
        "marketplace": _extract_marketplace(url),
        "price": price,
        "currency": currency,
        "sales_count": sales_count,
        "reviews_count": reviews_count,
    }