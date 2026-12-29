"""T3 (S2.4-cap): per-domain evidence cap, best-N (shared hygiene).

Audit baseline (S1): www.hotmart.com = 30/117 URLs in one run — domain
concentration. Rule: keep the BEST N evidences per domain (confidence
high>medium>low, then search_score desc, then normalized url key), target
10 per S2.4; never truncate in arrival order. Applied in aggregate_evidence
AFTER the per-area cap. Degraded notes without a URL are exempt.
"""
from app.nodes.research.aggregator import (
    MAX_EVIDENCE_PER_AREA,
    MAX_EVIDENCE_PER_DOMAIN,
    _apply_domain_cap,
    aggregate_evidence,
)

CAP = 10


def _item(host, path, confidence="medium", score=0.5, area="demand",
          url=None):
    return {
        "area": area,
        "url": url if url is not None else f"https://{host}{path}",
        "title": f"titulo {host}{path}",
        "observation": "observacion de prueba con suficientes caracteres.",
        "confidence": confidence,
        "search_score": score,
    }


def test_domain_cap_constant_is_10():
    assert MAX_EVIDENCE_PER_DOMAIN == CAP


def test_domain_cap_keeps_best_ten_per_domain():
    # 15 items, one domain, medium confidence, unique scores 0..14 ->
    # ranking is by score desc; scores 0..4 are the weakest five to drop.
    items = [
        _item("shop.test", f"/p{i:02d}", score=float(i)) for i in range(15)
    ]
    result = aggregate_evidence({"evidence": items})
    kept_urls = {item["url"] for item in result["evidence"]}
    assert len(result["evidence"]) == CAP
    expected = {f"https://shop.test/p{i:02d}" for i in range(5, 15)}
    assert kept_urls == expected


def test_domain_cap_ranking_confidence_before_score_then_url():
    # 17 items: 2 high (low scores, must survive), 12 medium (tie at 0.5,
    # url key breaks), 3 low (HIGHEST scores 0.99, must still drop first).
    items = []
    items += [_item("shop.test", f"/high{j}", "high", 0.1) for j in range(2)]
    items += [_item("shop.test", f"/m{i:02d}", "medium", 0.5) for i in range(12)]
    items += [_item("shop.test", f"/low{j}", "low", 0.99) for j in range(3)]
    result = aggregate_evidence({"evidence": items})
    kept_urls = {item["url"] for item in result["evidence"]}
    assert len(result["evidence"]) == CAP
    assert all(f"https://shop.test/high{j}" in kept_urls for j in range(2))
    assert not any(url.startswith("https://shop.test/low") for url in kept_urls)
    kept_medium = sorted(url for url in kept_urls if "/m" in url)
    # Zero-padded keys sort like numbers: m00..m07 survive, m08..m11 drop.
    assert kept_medium == [f"https://shop.test/m{i:02d}" for i in range(8)]


def test_degraded_notes_without_url_are_exempt():
    # Tested at the cap seam: aggregate_evidence's pre-existing dedup already
    # drops empty-URL items before the caps run, so the exemption rule lives
    # in _apply_domain_cap itself.
    degraded = {
        "area": "demand",
        "url": "",
        "title": "hotmart: unavailable",
        "observation": "fuente no disponible; no se reportan numeros.",
        "confidence": "low",
        "search_score": 0.0,
        "data_mode": "degraded",
    }
    items = [degraded] + [
        _item("shop.test", f"/p{i:02d}", score=float(i)) for i in range(12)
    ]
    capped = _apply_domain_cap(items)
    assert any(item["url"] == "" for item in capped)  # exempt, never dropped
    assert len(capped) == CAP + 1


def test_domain_cap_applied_after_area_cap():
    # Area cap (40) runs first: 45 demand items -> top 40 by ranking (scores
    # 5..44 survive); the domain cap then keeps the best 10 of those (35..44).
    items = [
        _item("shop.test", f"/p{i:02d}", score=float(i)) for i in range(45)
    ]
    result = aggregate_evidence({"evidence": items})
    kept_urls = {item["url"] for item in result["evidence"]}
    assert len(result["evidence"]) == CAP
    expected = {f"https://shop.test/p{i:02d}" for i in range(35, 45)}
    assert kept_urls == expected


def test_www_and_bare_domain_count_as_one_domain():
    # 6 items on hotmart.com (scores 0..5) + 6 on www.hotmart.com (6..11):
    # same domain bucket -> best 10 overall; the 2 weakest bare-domain items
    # (a0, a1) drop, everything else survives.
    items = [
        _item("hotmart.com", f"/a{i}", score=float(i)) for i in range(6)
    ]
    items += [
        _item("www.hotmart.com", f"/b{i}", score=float(i + 6)) for i in range(6)
    ]
    result = aggregate_evidence({"evidence": items})
    kept_urls = {item["url"] for item in result["evidence"]}
    assert len(result["evidence"]) == CAP
    assert "https://hotmart.com/a0" not in kept_urls
    assert "https://hotmart.com/a1" not in kept_urls
    assert all(f"https://hotmart.com/a{i}" in kept_urls for i in range(2, 6))
    assert all(f"https://www.hotmart.com/b{i}" in kept_urls for i in range(6))


def test_under_cap_domains_keep_everything_in_original_order():
    items = [_item("shop.test", f"/p{i}", score=float(i)) for i in range(5)]
    items += [_item("other.test", "/q0", confidence="high")]
    result = aggregate_evidence({"evidence": items})
    assert [item["url"] for item in result["evidence"]] == \
           [item["url"] for item in items]


def test_area_cap_still_intact_next_to_domain_cap():
    # The area cap constant is untouched by the new hygiene rule.
    assert MAX_EVIDENCE_PER_AREA == 40