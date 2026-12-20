"""Wiring tests for use_data_connectors (end-to-end flag flow).

The worker gates real-data connectors on ``state['use_data_connectors']``. For
the flag to reach the worker it must (a) be accepted by the request schemas and
(b) be declared in ResearchState, because LangGraph drops undeclared input keys.
"""
from app.graph.research.state import ResearchState
from app.schemas.research import ResearchExecutionRequest, ResearchRequest


def _request(**overrides):
    base = dict(
        research_id="r1", thread_id="t1", market="gumroad",
        target_segment="reposteria", objective="encontrar producto digital",
    )
    base.update(overrides)
    return ResearchRequest(**base)


def test_research_request_use_data_connectors_defaults_true():
    req = _request()
    assert req.use_data_connectors is True
    assert req.model_dump()["use_data_connectors"] is True


def test_execution_request_use_data_connectors_defaults_true():
    req = ResearchExecutionRequest(
        contract_version="1.0", job_id="j", attempt_id="a", execution_id="e",
        deadline_at="2026-12-20T00:00:00Z", market="gumroad",
        target_segment="reposteria", objective="encontrar producto digital",
    )
    assert req.use_data_connectors is True
    assert req.model_dump()["use_data_connectors"] is True


def test_research_request_accepts_use_data_connectors_true():
    req = _request(use_data_connectors=True)
    assert req.model_dump()["use_data_connectors"] is True


def test_research_state_declares_use_data_connectors():
    # LangGraph drops undeclared input keys; the field must be in the state schema.
    assert "use_data_connectors" in ResearchState.__annotations__


def test_execution_request_accepts_use_data_connectors():
    req = ResearchExecutionRequest(
        contract_version="1.0", job_id="j", attempt_id="a", execution_id="e",
        deadline_at="2026-12-20T00:00:00Z", market="gumroad",
        target_segment="reposteria", objective="encontrar producto digital",
        use_data_connectors=True,
    )
    assert req.use_data_connectors is True


def test_execution_mapping_applies_use_data_connectors_default():
    """The contract-v1 execution path maps the raw request body directly, which
    bypasses pydantic field defaults. It must still apply the research schema's
    default so real-data connectors run unless the caller explicitly disables
    them (use_data_connectors=false)."""
    from app.main import _map_request_body_to_research_state

    body = {
        "contract_version": "1.0",
        "job_id": "j",
        "attempt_id": "a",
        "execution_id": "e",
        "deadline_at": "2026-12-20T00:00:00Z",
        "market": "plantillas de notion",
        "target_segment": "freelancers",
        "objective": "encontrar demanda",
    }
    state = _map_request_body_to_research_state(body)
    assert state["use_data_connectors"] is True


def test_execution_mapping_respects_explicit_false():
    """An explicit use_data_connectors=false in the body must be honored (the
    schema default only fills an absent field)."""
    from app.main import _map_request_body_to_research_state

    body = {
        "contract_version": "1.0",
        "job_id": "j",
        "attempt_id": "a",
        "execution_id": "e",
        "deadline_at": "2026-12-20T00:00:00Z",
        "market": "plantillas de notion",
        "target_segment": "freelancers",
        "objective": "encontrar demanda",
        "use_data_connectors": False,
    }
    state = _map_request_body_to_research_state(body)
    assert state["use_data_connectors"] is False