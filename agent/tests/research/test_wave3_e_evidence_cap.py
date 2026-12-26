"""Wave 3 T7 (S4/D10): deterministic per-area evidence cap before scoring.

Evidence was unbounded (max 10/query, no post truncation) -> noise for broad
markets. The cap lives in aggregate_evidence, which runs before
evaluate_opportunity (graph: worker -> aggregate_evidence ->
evaluate_opportunity), so "before scoring" holds. Ranking: confidence
high>medium>low, then search_score descending, then normalized url key.
"""
from app.nodes.research.aggregator import aggregate_evidence

CAP = 40


def _item(area, url, confidence, score):
    return {
        "area": area,
        "url": url,
        "title": f"titulo {url}",
        "observation": "observacion de prueba con suficientes caracteres.",
        "confidence": confidence,
        "search_score": score,
    }


def test_cap_constant_is_40():
    from app.nodes.research.aggregator import MAX_EVIDENCE_PER_AREA
    assert MAX_EVIDENCE_PER_AREA == CAP


def test_cap_truncates_area_over_limit_keeping_top_ranked():
    # All medium confidence, unique scores 0..44 -> ranking is by score desc;
    # scores 0..4 are the weakest five and must be the ones dropped.
    items = [
        _item("demand", f"https://ex{i:02d}.test/x", "medium", float(i))
        for i in range(45)
    ]
    result = aggregate_evidence({"evidence": items})
    kept_urls = {item["url"] for item in result["evidence"]}
    assert len(result["evidence"]) == CAP
    expected = {f"https://ex{i:02d}.test/x" for i in range(5, 45)}
    assert kept_urls == expected


def test_cap_ranking_confidence_before_score_then_url_key():
    # 51 items in demand. Ranking must keep: 2 high (despite low scores),
    # then 38 of 39 medium, then nothing low — the 10 low items have the
    # HIGHEST scores (0.99) and must still be dropped first (confidence wins).
    # Medium tie (same confidence, same score) breaks by normalized url key:
    # the zero-padded keys sort like numbers, so med38 is the largest and is
    # the one medium dropped.
    items = []
    items += [_item("demand", f"https://low{j}.test/x", "low", 0.99) for j in range(10)]
    items += [_item("demand", f"https://high{j}.test/x", "high", 0.1) for j in range(2)]
    items += [_item("demand", f"https://med{j:02d}.test/x", "medium", 0.5) for j in range(39)]

    result = aggregate_evidence({"evidence": items})
    kept_urls = {item["url"] for item in result["evidence"]}
    assert len(result["evidence"]) == CAP
    assert all(f"https://high{j}.test/x" in kept_urls for j in range(2))
    assert not any(url.startswith("https://low") for url in kept_urls)
    kept_medium = [url for url in kept_urls if "/med" in url]
    assert len(kept_medium) == CAP - 2
    assert "https://med38.test/x" not in kept_medium


def test_cap_under_limit_keeps_everything_in_original_order():
    # 40 demand items (exactly at the cap) + 3 competitors: nothing dropped,
    # and the cap must not reorder what fits under it.
    items = [_item("demand", f"https://d{i:02d}.test/x", "medium", 0.5) for i in range(CAP)]
    items += [_item("competitors", f"https://c{i}.test/x", "high", 0.5) for i in range(3)]
    result = aggregate_evidence({"evidence": items})
    assert [item["url"] for item in result["evidence"]] == [item["url"] for item in items]


def test_cap_applied_per_area_independently():
    # Two broad areas both over the cap: each keeps its own top 40.
    items = [_item("demand", f"https://d{i:02d}.test/x", "medium", float(i)) for i in range(45)]
    items += [_item("competitors", f"https://c{i:02d}.test/x", "low", float(i)) for i in range(45)]
    result = aggregate_evidence({"evidence": items})
    kept = [item["url"] for item in result["evidence"]]
    assert len(kept) == 2 * CAP
    assert not any(u.endswith(f"d{i:02d}.test/x") for u in kept for i in range(5))
    assert not any(u.endswith(f"c{i:02d}.test/x") for u in kept for i in range(5))


def test_cap_does_not_disturb_dedup_and_limitations():
    # Cap interacts with the existing dedup: duplicates collapse first, then
    # the cap counts unique items. Limitations for empty areas still report.
    items = [_item("demand", f"https://d{i:02d}.test/x", "medium", 0.5) for i in range(42)]
    items.append(dict(items[0]))  # exact duplicate -> deduped before the cap
    result = aggregate_evidence({"evidence": items})
    assert len(result["evidence"]) == CAP
    assert any("problems" in limitation for limitation in result["limitations"])