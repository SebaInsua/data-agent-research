"""Wave 3 T6 (S3/D9): CA/IT/PT/FR sales/review patterns + missing TLDs.

commercial_extraction.py matched only EN/ES sales/review words and missed
.es/.it/.ca marketplace TLDs. These tests cover the new languages and TLDs
through the public ``extract_commercial_info`` interface, and pin the previous
EN/ES behavior that the shared pattern tables still have to keep.
"""
from app.services.research.commercial_extraction import extract_commercial_info

NEUTRAL_URL = "https://example.test/page"


# ---------------------------------------------------------------------------
# New languages (CA / IT / PT / FR)
# ---------------------------------------------------------------------------

def test_catalan_sales_pattern():
    info = extract_commercial_info("El curso suma 1.234 venduts en vendes.", NEUTRAL_URL)
    assert info["sales_count"] == 1234


def test_catalan_reviews_pattern():
    info = extract_commercial_info("87 ressenyes i 12 valoracions de clients.", NEUTRAL_URL)
    assert info["reviews_count"] == 87


def test_italian_sales_pattern():
    info = extract_commercial_info("Il corso conta 1.234 vendite e 900 venduti.", NEUTRAL_URL)
    assert info["sales_count"] == 1234


def test_italian_reviews_pattern():
    info = extract_commercial_info("567 recensioni, 210 valutazioni, 30 opinioni.", NEUTRAL_URL)
    assert info["reviews_count"] == 567


def test_portuguese_sales_pattern():
    info = extract_commercial_info("O curso tem 2.345 vendas e 800 vendidos.", NEUTRAL_URL)
    assert info["sales_count"] == 2345


def test_portuguese_reviews_pattern_accents_stripped():
    # Accented input must match via the existing accent-stripping step.
    info = extract_commercial_info("891 avaliações e 150 opiniões.", NEUTRAL_URL)
    assert info["reviews_count"] == 891


def test_french_sales_pattern():
    info = extract_commercial_info("Le cours affiche 3.456 ventes et 700 vendus.", NEUTRAL_URL)
    assert info["sales_count"] == 3456


def test_french_reviews_pattern():
    info = extract_commercial_info("1.203 avis, 56 évaluations.", NEUTRAL_URL)
    assert info["reviews_count"] == 1203


# ---------------------------------------------------------------------------
# New TLDs / domains (.es / .it / .ca)
# ---------------------------------------------------------------------------

def test_new_tld_marketplace_domains():
    cases = [
        ("https://www.amazon.it/dp/B0XXXX", "Amazon"),
        ("https://www.amazon.es/dp/B0XXXX", "Amazon"),
        ("https://www.amazon.ca/dp/B0XXXX", "Amazon"),
        ("https://www.ebay.it/itm/123", "eBay"),
        ("https://www.ebay.ca/itm/123", "eBay"),
    ]
    for url, expected in cases:
        info = extract_commercial_info("no commercial text here", url)
        assert info["marketplace"] == expected, url


def test_new_tld_match_is_case_and_subdomain_insensitive():
    info = extract_commercial_info("", "https://WWW.Amazon.IT/dp/x")
    assert info["marketplace"] == "Amazon"


# ---------------------------------------------------------------------------
# PRESERVE: previous EN/ES behavior and existing domains still hold
# ---------------------------------------------------------------------------

def test_previous_en_es_patterns_still_extract():
    info = extract_commercial_info("1,234 sales and 89 reviews.", NEUTRAL_URL)
    assert info["sales_count"] == 1234
    assert info["reviews_count"] == 89

    es = extract_commercial_info("5.000 ventas, 200 opiniones, 300 resenas.", NEUTRAL_URL)
    assert es["sales_count"] == 5000
    assert es["reviews_count"] == 200


def test_existing_marketplace_domains_still_match():
    cases = [
        ("https://x.gumroad.com/l/curso", "Gumroad"),
        ("https://articulo.mercadolibre.com.ar/MLA-1", "MercadoLibre"),
        ("https://www.ebay.es/itm/1", "eBay"),
        ("https://myshopify.com/store", "Shopify"),
    ]
    for url, expected in cases:
        info = extract_commercial_info("", url)
        assert info["marketplace"] == expected, url