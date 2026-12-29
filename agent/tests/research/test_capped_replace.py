"""S1 (research-followups F1): capped evidence REPLACEMENT.

The evidence caps (area 40 best-N, domain 10 best-N) computed inside
aggregate_evidence never took effect: the ``evidence`` state key carries the
merge_evidence reducer, so the capped subset merged back into the full
uncapped worker list (job 4d6bb2de: hotmart 38 items, demand 106 > cap 40).

Rule pinned here: after the aggregate node runs, state["evidence"] must equal
EXACTLY the deduped + area-capped + domain-capped list. The worker's
incremental per-task appends keep the merge/dedupe semantics (regression
test at the bottom). Caps apply to BOTH research types by design.
"""
from app.graph.research.graph import build_research_graph
from app.graph.research.state import merge_evidence
from app.nodes.research.aggregator import aggregate_evidence


def _item(area, url, confidence="medium", score=0.5):
    return {
        "area": area,
        "url": url,
        "title": f"titulo {url}",
        "observation": "observacion de prueba con suficientes caracteres.",
        "confidence": confidence,
        "search_score": score,
    }


def _run_reducer_path(state):
    """Run the aggregate node and apply the ``evidence`` reducer exactly as
    the compiled graph applies the node's update: merge_evidence(existing,
    incoming). This is the node/graph boundary where the bug lived."""
    node_out = aggregate_evidence(state)
    existing = list(state.get("evidence", []))
    return merge_evidence(existing, node_out["evidence"])


def test_area_cap_replacement_state_equals_capped_list():
    # 45 demand items (cap 40) + 5 problems items. All medium confidence at
    # score 0.5, so the documented ranking breaks ties by normalized url key
    # ascending: d00..d39 survive, d40..d44 are dropped.
    items = [_item("demand", f"https://d{i:02d}.test/item") for i in range(45)]
    items += [_item("problems", f"https://p{i:02d}.test/item") for i in range(5)]

    merged = _run_reducer_path({"evidence": items})

    # Post-aggregate state evidence MUST equal the capped list exactly.
    expected = items[:40] + items[45:]
    assert len(merged) == 45
    assert merged == expected
    kept_urls = {item["url"] for item in merged}
    assert all(f"https://d{i:02d}.test/item" in kept_urls for i in range(40))
    assert not any(f"https://d{i:02d}.test/item" in kept_urls for i in range(40, 45))


def test_domain_cap_replacement_state_equals_capped_list():
    # 15 items on www.hotmart.com (same domain bucket as hotmart.com) + 3 on
    # etsy.com, all demand (under the area cap). Domain cap keeps best 10:
    # all ties at medium/0.5 -> normalized url key ascending -> p00..p09.
    items = [
        _item("demand", f"https://www.hotmart.com/product/p{i:02d}")
        for i in range(15)
    ]
    items += [_item("demand", f"https://etsy.com/item/e{i:02d}") for i in range(3)]

    merged = _run_reducer_path({"evidence": items})

    expected_urls = (
        [f"https://www.hotmart.com/product/p{i:02d}" for i in range(10)]
        + [f"https://etsy.com/item/e{i:02d}" for i in range(3)]
    )
    assert [item["url"] for item in merged] == expected_urls
    assert not any("p10" in item["url"] or "p11" in item["url"] for item in merged)


def test_caps_replacement_applies_to_niche_discovery_too():
    # S1 item 3: caps apply to BOTH research types by design (shared hygiene).
    items = [_item("demand", f"https://d{i:02d}.test/item") for i in range(45)]
    merged = _run_reducer_path(
        {"evidence": items, "research_type": "niche_discovery"}
    )
    assert len(merged) == 40
    kept_urls = {item["url"] for item in merged}
    assert not any(f"https://d{i:02d}.test/item" in kept_urls
                   for i in range(40, 45))


def test_aggregate_node_output_stays_a_plain_evidence_list_for_direct_callers():
    # C:/tmp/diff_pipeline.py merges node outputs directly (no reducer).
    # The node output must keep behaving as an ordinary evidence list.
    items = [_item("demand", f"https://d{i:02d}.test/item") for i in range(45)]
    node_out = aggregate_evidence({"evidence": items})
    evidence = node_out["evidence"]
    assert isinstance(evidence, list)
    assert len(evidence) == 40
    assert {item["url"] for item in evidence} == {
        f"https://d{i:02d}.test/item" for i in range(40)
    }


def test_graph_state_evidence_is_capped_after_aggregate_node():
    # Observable effect through the full graph boundary: worker (fake) ->
    # aggregate_evidence -> evaluate_opportunity -> generate_report.
    def fake_worker(state):
        area = state["current_task"]["area"]
        if area == "demand":
            items = [_item("demand", f"https://d{i:02d}.test/item")
                     for i in range(45)]
        elif area == "competitors":
            items = [_item("competitors", f"https://c{i:02d}.test/item")
                     for i in range(3)]
        else:
            items = [_item("problems", f"https://p{i:02d}.test/item")
                     for i in range(3)]
        return {"evidence": items, "errors": []}

    graph = build_research_graph(worker=fake_worker)
    result = graph.invoke(
        {
            "research_id": "research-capped-replace",
            "thread_id": "thread-capped-replace",
            "market": "digital products",
            "target_segment": "home bakery",
            "objective": "Find digital product opportunities",
            "max_results_per_query": 2,
        },
        config={
            "configurable": {
                "thread_id": "thread-capped-replace",
                "checkpoint_ns": "research",
            }
        },
    )

    evidence = result["evidence"]
    # 45 demand -> capped 40, plus 3 competitors + 3 problems = 46.
    assert len(evidence) == 46
    kept_urls = {item["url"] for item in evidence}
    assert not any(f"https://d{i:02d}.test/item" in kept_urls
                   for i in range(40, 45))
    assert all(f"https://c{i:02d}.test/item" in kept_urls for i in range(3))
    assert all(f"https://p{i:02d}.test/item" in kept_urls for i in range(3))

    # The report (downstream consumer of state evidence) sees the same list.
    assert result["report"]["evidence_count"] == 46
    assert len(result["report"]["evidence"]) == 46


def test_worker_incremental_merge_still_dedupes_and_keeps_items():
    # REGRESSION (PRESERVE): the worker appends evidence task-by-task BEFORE
    # aggregation; that path must keep merge/dedupe semantics: first-wins on
    # the normalized URL key (scheme/www/query/fragment variants collapse),
    # items not in the incoming batch are kept, order preserved.
    a = _item("demand", "https://shop.test/a")
    b = _item("demand", "https://shop.test/b")
    c = _item("demand", "https://shop.test/c")
    a_variant = dict(a, url="https://shop.test/a?utm=x#frag",
                     title="otro titulo", observation="otra observacion larga")

    merged = merge_evidence([a, b], [a_variant, c])
    assert [item["url"] for item in merged] == [
        "https://shop.test/a", "https://shop.test/b", "https://shop.test/c",
    ]
    assert merged[0] is a  # first-wins keeps the original object

    # Empty/None existing keeps the incoming batch intact.
    assert [item["url"] for item in merge_evidence(None, [c])] == [c["url"]]