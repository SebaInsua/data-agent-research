"""T3/S4: R7 validation-loop read path — evaluator annotation + continuation parsing.

Covers odd/tasks/research-fase5-dimensions.md T3 (frozen contract): the dispatch
payload field `validation_outcomes` is a list of dicts
{marketplace, title_stem, outcome_sales, outcome_revenue, recorded_at},
newest-first, capped at 20, conversation-scoped, present only on continuation
runs (PUSH precedent of prior_decisions).

- main.py parses the additive `validation_outcomes` field into state when present
  (absent for first runs).
- evaluate_opportunity annotates candidates matching a stored outcome on
  normalized (marketplace, title_stem) (case/accent-insensitive):
  outcome_sales present and > 0 -> validation_feedback
  {recorded_sales, recorded_revenue, signal: "validated_demand", provenance: "real"};
  outcome_sales == 0 -> {signal: "no_observed_demand", provenance: "real"}.
- ANNOTATION-ONLY: the sellability formula and ranking are untouched (no pinned
  number shifts); absent/empty outcomes leave candidates identical
  (backward compatible, deterministic).
- ResearchState declares the key so LangGraph delivers it through compiled graphs.
- Candidate.validation_feedback defaults to None (additive schema).

Declared boundary: outcomes are conversation-scoped and only on continuation
runs; cross-conversation/cross-run matching is out of scope.
"""

from app.main import _map_request_body_to_research_state
from app.nodes.research.evaluator import evaluate_opportunity
from app.schemas.research import Candidate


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


def _candidate_by_marketplace(candidates, marketplace):
    return next(candidate for candidate in candidates if candidate["marketplace"] == marketplace)


def _sellabilities(candidates):
    return [candidate["sellability"] for candidate in candidates]


# --- main.py continuation parsing -------------------------------------------------

def test_allowlist_accepts_validation_outcomes():
    """validation_outcomes present in the request body is parsed into state."""
    outcomes = [
        {"marketplace": "Gumroad", "title_stem": "guia de finanzas personales",
         "outcome_sales": 12, "outcome_revenue": 299.9, "recorded_at": "2026-01-15T12:00:00Z"},
        {"marketplace": "Hotmart", "title_stem": "curso de inversion",
         "outcome_sales": None, "outcome_revenue": None, "recorded_at": None},
    ]
    state = _map_request_body_to_research_state(_contract_body(validation_outcomes=outcomes))
    assert state["validation_outcomes"] == outcomes


def test_allowlist_without_validation_outcomes_omits_key():
    """First runs (no previous_job_id) carry no validation_outcomes key."""
    state = _map_request_body_to_research_state(_contract_body())
    assert "validation_outcomes" not in state


# --- evaluator annotation ----------------------------------------------------------

def test_validated_demand_outcome_annotates_matching_candidate_exact_dict():
    """An outcome with outcome_sales > 0 annotates the matching candidate with
    the frozen validation_feedback dict (case/accent-insensitive match)."""
    outcomes = [
        {"marketplace": "gumroad", "title_stem": "GUÍA DE FINANZAS PERSONALES 2026",
         "outcome_sales": 12, "outcome_revenue": 299.9, "recorded_at": "2026-01-15T12:00:00Z"},
    ]

    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "validation_outcomes": outcomes,
    })

    gumroad = _candidate_by_marketplace(result["candidates"], "Gumroad")
    assert gumroad["validation_feedback"] == {
        "recorded_sales": 12,
        "recorded_revenue": 299.9,
        "signal": "validated_demand",
        "provenance": "real",
    }, f"Expected the frozen validated_demand dict, got {gumroad.get('validation_feedback')}"

    # The unmatched candidate is untouched.
    hotmart = _candidate_by_marketplace(result["candidates"], "Hotmart")
    assert "validation_feedback" not in hotmart


def test_zero_sales_outcome_annotates_no_observed_demand():
    """outcome_sales == 0 annotates the frozen no_observed_demand dict."""
    outcomes = [
        {"marketplace": "Hotmart", "title_stem": "curso de inversion para principiantes",
         "outcome_sales": 0, "outcome_revenue": 0.0, "recorded_at": "2026-01-10T09:00:00Z"},
    ]

    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "validation_outcomes": outcomes,
    })

    hotmart = _candidate_by_marketplace(result["candidates"], "Hotmart")
    assert hotmart["validation_feedback"] == {
        "signal": "no_observed_demand",
        "provenance": "real",
    }, f"Expected the frozen no_observed_demand dict, got {hotmart.get('validation_feedback')}"

    gumroad = _candidate_by_marketplace(result["candidates"], "Gumroad")
    assert "validation_feedback" not in gumroad


def test_null_sales_outcome_adds_no_annotation():
    """An outcome recorded before any sales observation (outcome_sales None)
    carries no signal: no annotation, candidates identical to baseline."""
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})
    outcomes = [
        {"marketplace": "Gumroad", "title_stem": "guia de finanzas personales 2026",
         "outcome_sales": None, "outcome_revenue": None, "recorded_at": None},
    ]

    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "validation_outcomes": outcomes,
    })

    assert result["candidates"] == baseline["candidates"]


def test_matching_requires_both_marketplace_and_title_stem():
    """No cross-matching: a matching title_stem under another marketplace (or a
    matching marketplace with another stem) annotates nothing."""
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})

    wrong_marketplace = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "validation_outcomes": [
            {"marketplace": "Etsy", "title_stem": "guia de finanzas personales 2026",
             "outcome_sales": 5, "outcome_revenue": 100.0, "recorded_at": None},
        ],
    })
    assert wrong_marketplace["candidates"] == baseline["candidates"]

    wrong_stem = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "validation_outcomes": [
            {"marketplace": "Gumroad", "title_stem": "otro producto completamente distinto",
             "outcome_sales": 5, "outcome_revenue": 100.0, "recorded_at": None},
        ],
    })
    assert wrong_stem["candidates"] == baseline["candidates"]

    # Blank marketplace/stem outcomes are ignored (no fabricated matching).
    blank_fields = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "validation_outcomes": [
            {"marketplace": "", "title_stem": "", "outcome_sales": 9,
             "outcome_revenue": None, "recorded_at": None},
        ],
    })
    assert blank_fields["candidates"] == baseline["candidates"]


def test_sellability_and_ranking_untouched_annotation_only():
    """ANNOTATION-ONLY guarantee: with outcomes present, every candidate's
    sellability, components, and ordering are identical to the baseline; the
    only difference is the additive validation_feedback key."""
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})
    outcomes = [
        {"marketplace": "Gumroad", "title_stem": "guia de finanzas personales 2026",
         "outcome_sales": 12, "outcome_revenue": 299.9, "recorded_at": "2026-01-15T12:00:00Z"},
        {"marketplace": "Hotmart", "title_stem": "curso de inversion para principiantes",
         "outcome_sales": 0, "outcome_revenue": 0.0, "recorded_at": "2026-01-10T09:00:00Z"},
    ]

    result = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "validation_outcomes": outcomes,
    })

    assert _sellabilities(result["candidates"]) == _sellabilities(baseline["candidates"])
    assert [c["title_stem"] for c in result["candidates"]] == \
        [c["title_stem"] for c in baseline["candidates"]]
    for annotated, base in zip(result["candidates"], baseline["candidates"]):
        without_annotation = {
            key: value for key, value in annotated.items() if key != "validation_feedback"
        }
        assert without_annotation == base, \
            f"Candidate must differ from baseline only by validation_feedback: {annotated}"


def test_absent_or_empty_outcomes_is_noop_identical_behavior():
    """No validation_outcomes key (or empty list): identical, deterministic
    candidates (backward compatible)."""
    baseline = evaluate_opportunity({"evidence": _fixture_evidence()})

    absent = evaluate_opportunity({"evidence": _fixture_evidence()})
    assert absent["candidates"] == baseline["candidates"]
    assert all("validation_feedback" not in candidate for candidate in absent["candidates"])

    empty = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "validation_outcomes": [],
    })
    assert empty["candidates"] == baseline["candidates"]

    # Deterministic: identical runs produce identical candidates.
    again = evaluate_opportunity({"evidence": _fixture_evidence()})
    assert again == absent


# --- graph input delivery (compiled graph) ----------------------------------------

def test_graph_input_delivers_validation_outcomes_end_to_end():
    """End-to-end delivery proof (no DB/network): ResearchState declares
    validation_outcomes, so LangGraph does not filter it out of the graph
    input, and evaluate_opportunity consumes it inside a real compiled graph
    node (wire field -> mapped state -> graph input -> evaluator annotation)."""
    from langgraph.graph import END, StateGraph

    from app.graph.research.state import ResearchState

    # The key must be declared, or LangGraph filters it out of the input.
    assert "validation_outcomes" in ResearchState.__annotations__, \
        "ResearchState must declare validation_outcomes for graph input delivery"

    outcomes = [
        {"marketplace": "Gumroad", "title_stem": "guia de finanzas personales 2026",
         "outcome_sales": 12, "outcome_revenue": 299.9, "recorded_at": "2026-01-15T12:00:00Z"},
    ]

    # Reference: direct evaluator call (no graph).
    direct = evaluate_opportunity({
        "evidence": _fixture_evidence(),
        "validation_outcomes": outcomes,
    })
    direct_feedback = _candidate_by_marketplace(direct["candidates"], "Gumroad")["validation_feedback"]
    # Sanity: the fixture outcome actually matches (test is not vacuous).
    assert direct_feedback["signal"] == "validated_demand"

    graph = StateGraph(ResearchState)
    graph.add_node("evaluate", evaluate_opportunity)
    graph.set_entry_point("evaluate")
    graph.add_edge("evaluate", END)
    compiled = graph.compile()

    result = compiled.invoke({
        "evidence": _fixture_evidence(),
        "validation_outcomes": outcomes,
    })

    graph_feedback = _candidate_by_marketplace(result["candidates"], "Gumroad")["validation_feedback"]
    assert graph_feedback == direct_feedback, \
        "Graph-delivered validation_outcomes must produce the same annotation as a direct call"
    assert "validation_outcomes" not in result or result.get("validation_outcomes") == outcomes


# --- schema additive default ------------------------------------------------------

def test_candidate_schema_validation_feedback_defaults_to_none():
    """Candidate.validation_feedback is additive: defaults to None, keeps an
    explicit dict, and existing fields keep their behavior."""
    plain = Candidate(marketplace="Gumroad", title_stem="guia", sellability=5.0)
    assert plain.validation_feedback is None

    annotated = Candidate(
        marketplace="Gumroad", title_stem="guia", sellability=5.0,
        validation_feedback={
            "recorded_sales": 12, "recorded_revenue": 299.9,
            "signal": "validated_demand", "provenance": "real",
        },
    )
    assert annotated.validation_feedback["signal"] == "validated_demand"
    assert annotated.validation_feedback["recorded_sales"] == 12