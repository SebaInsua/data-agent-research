"""T3/B6b: evaluator re-weighting from prior decisions + continuation parsing.

Covers odd/tasks/candidate-history.md T3:
- main.py parses the additive `prior_decisions` field into state when present
  (absent for first runs).
- evaluate_opportunity penalizes candidates matching a rejected decision's
  market token (title_stem containment or marketplace match, case/accent
  insensitive): sellability × 0.7 per matching rejected decision, rounded to
  0.1, clamped 0-10, with the additive rationale clause
  "penalizado por rechazo previo: <market>" on the vendabilidad entry.
- Approved decisions add no penalty; absent prior_decisions leave behavior
  identical to the previous evaluator (backward compatible, deterministic).
"""

from app.main import _map_request_body_to_research_state
from app.nodes.research.evaluator import evaluate_opportunity


def _contract_body(**extra):
    body = {
        "contract_version": "1.0",
        "job_id": "22222222-2222-2222-2222-222222222222",
        "attempt_id": "33333333-3333-3333-3333-333333333333",
        "execution_id": "44444444-4444-4444-4444-444444444444",
        "deadline_at": "2026-12-19T00:00:00+00:00",
        "market": "ebooks de finanzas personales",
        "target_segment": "lectores de finanzas personales",
        "objective": "Validar la demanda comercial real de ebooks de finanzas personales.",
        "geography": "Argentina",
        "language": "es",
        "max_results_per_query": 5,
    }
    body.update(extra)
    return body


def _commercial_evidence(marketplace, title, price, sales, reviews, url, source):
    return {
        "area": "demand",
        "source": source,
        "url": url,
        "title": title,
        "confidence": "high",
        "geo_relevance": "target_market",
        "evidence_type": "commercial",
        "source_metadata": {
            "commercial": {
                "marketplace": marketplace,
                "price": price,
                "currency": "USD",
                "sales_count": sales,
                "reviews_count": reviews,
            }
        },
    }


def _fixture_evidence():
    return [
        _commercial_evidence("Gumroad", "Guía de finanzas personales 2026", 25, 300, 100,
                             "https://gumroad.com/finanzas", "gumroad.com"),
        _commercial_evidence("Hotmart", "Curso de inversión para principiantes", 40, 200, 50,
                             "https://hotmart.com/inversion", "hotmart.com"),
    ]


def _vendability(scores):
    return next(score for score in scores if score["criterion"] == "vendabilidad")


def _candidate_by_marketplace(candidates, marketplace):
    return next(candidate for candidate in candidates if candidate["marketplace"] == marketplace)


def _sellabilities(candidates):
    return [candidate["sellability"] for candidate in candidates]


# --- main.py continuation parsing -------------------------------------------------

def test_allowlist_accepts_prior_decisions():
    """prior_decisions present in the request body is parsed into state."""
    decisions = [
        {"decision": "rejected", "market": "fintech"},
        {"decision": "approved", "market": None},
    ]
    state = _map_request_body_to_research_state(_contract_body(prior_decisions=decisions))
    assert state["prior_decisions"] == decisions


def test_allowlist_without_prior_decisions_omits_key():
    """First runs (no previous_job_id) carry no prior_decisions key."""
    state = _map_request_body_to_research_state(_contract_body())
    assert "prior_decisions" not in state


# --- evaluator re-weighting -------------------------------------------------------

def test_rejected_decision_penalizes_matching_title_stem_case_accent_insensitive():
    """A rejected market token contained in title_stem (case/accent-insensitive)
    reduces that candidate's sellability × 0.7 and adds the rationale clause."""
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})
    base = _candidate_by_marketplace(baseline["candidates"], "Gumroad")["sellability"]

    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "prior_decisions": [{"decision": "rejected", "market": "GUÍA DE FINANZAS"}],
    })

    penalized = _candidate_by_marketplace(result["candidates"], "Gumroad")["sellability"]
    expected = round(max(0.0, min(10.0, base * 0.7)), 1)
    assert penalized == expected, f"Expected {expected}, got {penalized}"

    # The unmatched candidate is untouched.
    assert _candidate_by_marketplace(result["candidates"], "Hotmart")["sellability"] == \
        _candidate_by_marketplace(baseline["candidates"], "Hotmart")["sellability"]

    # Additive rationale clause on the vendabilidad entry (exact spec string).
    assert "penalizado por rechazo previo: GUÍA DE FINANZAS" in _vendability(result["scores"])["rationale"]


def test_rejected_decision_penalizes_matching_marketplace():
    """A rejected decision whose market equals a candidate marketplace penalizes it."""
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})
    base = _candidate_by_marketplace(baseline["candidates"], "Hotmart")["sellability"]

    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "prior_decisions": [{"decision": "rejected", "market": "hotmart"}],
    })

    penalized = _candidate_by_marketplace(result["candidates"], "Hotmart")["sellability"]
    expected = round(max(0.0, min(10.0, base * 0.7)), 1)
    assert penalized == expected, f"Expected {expected}, got {penalized}"

    assert _candidate_by_marketplace(result["candidates"], "Gumroad")["sellability"] == \
        _candidate_by_marketplace(baseline["candidates"], "Gumroad")["sellability"]
    assert "penalizado por rechazo previo: hotmart" in _vendability(result["scores"])["rationale"]


def test_approved_decision_adds_no_penalty():
    """Approved decisions never penalize, even when their market matches."""
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})

    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "prior_decisions": [{"decision": "approved", "market": "GUÍA DE FINANZAS"}],
    })

    assert _sellabilities(result["candidates"]) == _sellabilities(baseline["candidates"])
    assert "penalizado por rechazo previo" not in _vendability(result["scores"])["rationale"]


def test_prior_decisions_absent_is_identical_behavior():
    """No prior_decisions key: identical, deterministic behavior (backward compat)."""
    state = {"evidence": _fixture_evidence()}
    first = evaluate_opportunity(dict(state))
    second = evaluate_opportunity(dict(state))

    assert first == second
    assert "penalizado por rechazo previo" not in _vendability(first["scores"])["rationale"]


def test_rejected_null_or_blank_market_is_ignored():
    """Rejected decisions with null/blank market carry no token: no penalty, no clause."""
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})

    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "prior_decisions": [
            {"decision": "rejected", "market": None},
            {"decision": "rejected", "market": "   "},
        ],
    })

    assert _sellabilities(result["candidates"]) == _sellabilities(baseline["candidates"])
    assert "penalizado por rechazo previo" not in _vendability(result["scores"])["rationale"]


def test_multiple_matching_rejections_compound_and_clamp():
    """Each matching rejected decision applies its own × 0.7 (rounded to 0.1,
    clamped 0-10); the clause lists all matched markets once, in decision order."""
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})
    base = _candidate_by_marketplace(baseline["candidates"], "Gumroad")["sellability"]

    # Sequential per-decision application: round/clamp after each × 0.7.
    first = round(max(0.0, min(10.0, base * 0.7)), 1)
    expected = round(max(0.0, min(10.0, first * 0.7)), 1)

    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "prior_decisions": [
            {"decision": "rejected", "market": "guia de finanzas"},
            {"decision": "rejected", "market": "GUÍA DE FINANZAS PERSONALES"},
        ],
    })

    penalized = _candidate_by_marketplace(result["candidates"], "Gumroad")["sellability"]
    assert penalized == expected, f"Expected {expected}, got {penalized}"
    assert 0 <= penalized <= 10

    # Deterministic: identical runs produce identical candidates.
    again = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "prior_decisions": [
            {"decision": "rejected", "market": "guia de finanzas"},
            {"decision": "rejected", "market": "GUÍA DE FINANZAS PERSONALES"},
        ],
    })
    assert again["candidates"] == result["candidates"]

    rationale = _vendability(result["scores"])["rationale"]
    assert "penalizado por rechazo previo: guia de finanzas, GUÍA DE FINANZAS PERSONALES" in rationale


def test_vendabilidad_score_reflects_penalized_candidates():
    """The vendabilidad score is recomputed from penalized sellabilities and the
    ranking is re-sorted deterministically (sellability desc, title_stem asc)."""
    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "prior_decisions": [{"decision": "rejected", "market": "GUÍA DE FINANZAS"}],
    })

    candidates = result["candidates"]
    top_scores = [candidate["sellability"] for candidate in candidates[:3]]
    expected_score = round(sum(top_scores) / len(top_scores), 1)
    assert _vendability(result["scores"])["score"] == expected_score

    # Under the real-economics margin (R4/S2): Gumroad baseline 5.9 penalized
    # ×0.7 -> 4.1 still tops the ranking. Hotmart now carries a documented
    # public platform fee (wave 2 T1/S1, rate 0.099): demand 0.425 × margin
    # 0.901 -> 3.8 (was 0.0 while its fee was undocumented). Ordering follows
    # the penalized sellabilities (desc, title_stem asc).
    assert candidates[0]["marketplace"] == "Gumroad"
    assert candidates[0]["sellability"] == 4.1
    assert candidates[1]["marketplace"] == "Hotmart"
    assert candidates[1]["sellability"] == 3.8
    assert all(candidate["sellability"] <= 10.0 for candidate in candidates)


def test_graph_input_delivers_prior_decisions_to_evaluator_end_to_end():
    """End-to-end delivery proof (no DB/network): ResearchState declares
    prior_decisions, so LangGraph does not filter it out of the graph input,
    and evaluate_opportunity consumes it inside a real compiled graph node.

    Without the declared key, LangGraph drops it from the input and the
    evaluator would run unpunished; this test pins the full delivery chain
    (wire field -> mapped state -> graph input -> evaluator re-weighting).
    """
    from langgraph.graph import END, StateGraph

    from app.graph.research.state import ResearchState

    # The key must be declared, or LangGraph filters it out of the input.
    assert "prior_decisions" in ResearchState.__annotations__, \
        "ResearchState must declare prior_decisions for graph input delivery"

    decisions = [{"decision": "rejected", "market": "GUÍA DE FINANZAS"}]

    # Reference: direct evaluator call (no graph) — baseline vs penalized.
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})
    direct = evaluate_opportunity(
        {"evidence": _fixture_evidence(), "prior_decisions": decisions}
    )
    base_gumroad = _candidate_by_marketplace(baseline["candidates"], "Gumroad")["sellability"]
    penalized_gumroad = _candidate_by_marketplace(direct["candidates"], "Gumroad")["sellability"]
    # Sanity: the fixture market token actually matches (test is not vacuous).
    assert penalized_gumroad < base_gumroad, \
        "Fixture rejected market must penalize the Gumroad candidate"

    # End-to-end: run the real evaluator node inside a compiled graph whose
    # schema is ResearchState, with prior_decisions supplied via graph input.
    graph = StateGraph(ResearchState)
    graph.add_node("evaluate", evaluate_opportunity)
    graph.set_entry_point("evaluate")
    graph.add_edge("evaluate", END)
    compiled = graph.compile()

    result = compiled.invoke({"evidence": _fixture_evidence(), "prior_decisions": decisions})

    graph_gumroad = _candidate_by_marketplace(result["candidates"], "Gumroad")["sellability"]
    assert graph_gumroad == penalized_gumroad, \
        "Graph-delivered prior_decisions must produce the same penalty as a direct call"
    assert graph_gumroad < base_gumroad, \
        "prior_decisions must reach the evaluator through the compiled graph, not be dropped"