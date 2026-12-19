"""Research continuation (T3): optional prior_research context in the agent.

Covers S2 of odd/tasks/research-continuation.md: the contract-v1 envelope
accepts an optional `prior_research` block, the planner deepens/validates when
it is present, and the report conserves previous findings differentiated from
the new ones. Without `prior_research` the flow is unchanged (backward compat).
"""

from app.main import _map_request_body_to_research_state
from app.nodes.research.planner import build_research_plan
from app.nodes.research.report import generate_report


PRIOR_RESEARCH = {
    "previous_job_id": "11111111-1111-1111-1111-111111111111",
    "executive_summary": "Resumen de la investigación previa.",
    "findings": ["Hallazgo previo A", "Hallazgo previo B"],
    "scores": [{"criterion": "demanda", "score": 5}],
    "limitations": ["Faltan evidencias para las áreas: demand."],
    "evidence_count": 7,
}

_BASE_DOMAIN = {
    "market": "ebooks de finanzas personales",
    "target_segment": "lectores de finanzas personales",
    "objective": "Validar la demanda comercial real de ebooks de finanzas personales.",
    "geography": "Argentina",
    "language": "es",
    "max_results_per_query": 5,
}


def _contract_body(**extra):
    body = {
        "contract_version": "1.0",
        "job_id": "22222222-2222-2222-2222-222222222222",
        "attempt_id": "33333333-3333-3333-3333-333333333333",
        "execution_id": "44444444-4444-4444-4444-444444444444",
        "deadline_at": "2026-12-19T00:00:00+00:00",
    }
    body.update(_BASE_DOMAIN)
    body.update(extra)
    return body


def test_allowlist_accepts_optional_prior_research():
    state = _map_request_body_to_research_state(_contract_body(prior_research=PRIOR_RESEARCH))
    assert state["prior_research"] == PRIOR_RESEARCH


def test_allowlist_without_prior_research_is_unchanged():
    state = _map_request_body_to_research_state(_contract_body())
    assert "prior_research" not in state


def test_planner_deepens_when_prior_research_present():
    base = build_research_plan(dict(_BASE_DOMAIN))
    deep = build_research_plan({**_BASE_DOMAIN, "prior_research": PRIOR_RESEARCH})

    # Same three areas are kept (evidence still lands in scored areas).
    assert [task["area"] for task in deep["research_plan"]] == [
        "demand", "competitors", "problems"
    ]

    base_demand = next(t for t in base["research_plan"] if t["area"] == "demand")
    deep_demand = next(t for t in deep["research_plan"] if t["area"] == "demand")

    # Deepening adds validation queries to the demand area.
    assert len(deep_demand["queries"]) > len(base_demand["queries"])
    assert any("validación" in q for q in deep_demand["queries"])


def test_report_conserves_prior_findings_differentiated():
    result = generate_report({
        "research_id": "r-1",
        "market": _BASE_DOMAIN["market"],
        "target_segment": _BASE_DOMAIN["target_segment"],
        "objective": _BASE_DOMAIN["objective"],
        "evidence": [],
        "scores": [],
        "findings": ["Hallazgo nuevo"],
        "prior_research": PRIOR_RESEARCH,
    })
    report = result["report"]

    # New findings stay separate and unchanged.
    assert report["findings"] == ["Hallazgo nuevo"]
    # Previous findings are conserved and marked as previous.
    assert report["prior_findings"] == PRIOR_RESEARCH["findings"]
    assert report["continuation"]["previous_job_id"] == PRIOR_RESEARCH["previous_job_id"]
    assert report["continuation"]["prior_evidence_count"] == PRIOR_RESEARCH["evidence_count"]


def test_report_without_prior_research_has_no_continuation_fields():
    result = generate_report({
        "research_id": "r-2",
        "market": _BASE_DOMAIN["market"],
        "target_segment": _BASE_DOMAIN["target_segment"],
        "objective": _BASE_DOMAIN["objective"],
        "evidence": [],
        "scores": [],
        "findings": [],
    })
    report = result["report"]
    assert "prior_findings" not in report
    assert "continuation" not in report