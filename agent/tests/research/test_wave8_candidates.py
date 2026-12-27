"""Wave 8 T1 (research-wave-8 S1): candidates from observed facts.

`build_candidates` only grouped items with a connector `commercial` bucket, so
markets whose evidence arrived as `connector` items with crawled facts (itch.io:
price 2.0 USD, ratings) produced zero candidates (live wave 7 r2/r3). Facts with
an observed numeric price and a known marketplace host now seed candidates; the
commercial bucket still wins when present, and nothing is fabricated.
"""
from app.nodes.research.candidate_scoring import build_candidates


def _facts_item(url, facts, title="Curso de electricista"):
    return {
        "url": url,
        "title": title,
        "evidence_type": "connector",
        "source": url.split("/")[2],
        "facts": facts,
    }


def test_facts_price_without_commercial_becomes_candidate():
    evidence = [_facts_item(
        "https://maiastudios.itch.io/eletricista-animated-free",
        {"price": 2.0, "currency": "USD"},
    )]
    cands = build_candidates(evidence)
    assert len(cands) == 1
    c = cands[0]
    assert c["marketplace"] == "itch.io"
    assert c["price"] == 2.0
    assert c["currency"] == "USD"
    assert c["evidence_urls"] == [
        "https://maiastudios.itch.io/eletricista-animated-free"
    ]


def test_facts_without_price_is_excluded():
    evidence = [_facts_item("https://maiastudios.itch.io/x", {"rating": 5.0})]
    assert build_candidates(evidence) == []


def test_bool_price_is_excluded():
    evidence = [_facts_item("https://maiastudios.itch.io/x", {"price": True})]
    assert build_candidates(evidence) == []


def test_unknown_host_facts_excluded():
    evidence = [_facts_item(
        "https://example.com/product", {"price": 5.0, "currency": "USD"},
    )]
    assert build_candidates(evidence) == []


def test_marketplace_from_host_known_domains():
    hosts = [
        ("https://enigmavfx.gumroad.com/l/x", "Gumroad"),
        ("https://internal-pages.hotmart.com/es/productos/y", "Hotmart"),
        ("https://www.etsy.com/listing/1/z", "Etsy"),
        ("https://seller.payhip.com/p/z", "Payhip"),
    ]
    for url, expected in hosts:
        evidence = [_facts_item(url, {"price": 10.0})]
        cands = build_candidates(evidence)
        assert len(cands) == 1, url
        assert cands[0]["marketplace"] == expected, url


def test_facts_sales_and_reviews_flow():
    evidence = [_facts_item(
        "https://misticspell.itch.io/fadrio",
        {"price": 2.0, "currency": "EUR", "sales_count": 50, "reviews_count": 7},
    )]
    c = build_candidates(evidence)[0]
    assert c["sales_count"] == 50
    assert c["reviews_count"] == 7


def test_commercial_bucket_unchanged_when_present():
    # PRESERVE wave 1-7 behavior: the commercial bucket seeds the candidate.
    item = {
        "url": "https://gumroad.com/l/x",
        "title": "Plantilla notion",
        "evidence_type": "commercial",
        "source": "gumroad.com",
        "source_metadata": {"commercial": {"marketplace": "Gumroad",
                                           "price": 10.0, "currency": "usd"}},
    }
    c = build_candidates([item])[0]
    assert c["marketplace"] == "Gumroad"
    assert c["price"] == 10.0


def test_commercial_bucket_wins_over_facts():
    item = {
        "url": "https://x.itch.io/y",
        "title": "Juego",
        "evidence_type": "connector",
        "source_metadata": {"commercial": {"marketplace": "itch.io",
                                           "price": 3.0, "currency": "USD"}},
        "facts": {"price": 99.0, "currency": "XXX"},
    }
    c = build_candidates([item])[0]
    assert c["price"] == 3.0
    assert c["currency"] == "USD"


def test_dedup_by_marketplace_and_stem():
    a = _facts_item("https://a.itch.io/juego", {"price": 2.0},
                    title="Juego de electricista")
    b = _facts_item("https://b.itch.io/juego", {"price": 3.0},
                    title="Juego de electricista")
    cands = build_candidates([a, b])
    assert len(cands) == 1
    assert cands[0]["price"] == 3.0  # max observed
    assert len(cands[0]["evidence_urls"]) == 2