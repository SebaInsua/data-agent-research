"""Independent verifier probes for odd/tasks/executor-quality-stabilization.md (wave 1).

Derived from the spec's rules, not from the writer's tests:
- S4: exactly 90 min accepted (boundary the writer's 85-min test does not pin);
  90 min + 1 s rejected with the route's exact error text.
- S1: partial set (temperature set, seed unset) -> temperature present, seed omitted.
- S2+S3 interaction (parent-requested case): partial sections that are ALSO short
  of recipes at the deadline -> the gate fires ONE directed re-draft carrying the
  corrective hint (getattr default True path), and the worker salvages the
  partial product as succeeded with the assembler's honest shortfall warning.
"""

import pytest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.research as research_module
from app.api.routes.executor import executor_execution_router
from tests.test_executor_routes import FakeExecutorStore, _valid_body, _auth
from app.graph.executor.graph import build_executor_graph
from tests.test_executor_worker import _run_worker
from tests.test_executor_salvage import _store_with_deadline_passing, _plain_settings


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DATA_AGENT_SERVICE_BEARER_TOKEN", "test-service-token")
    research_module._SERVICE_BEARER_TOKEN = None
    research_module._SERVICE_BEARER_TOKEN_BYTES = None
    app = FastAPI()
    app.include_router(executor_execution_router)
    app.state.executor_execution_store = FakeExecutorStore()
    with TestClient(app) as test_client:
        yield test_client


def test_probe_s4_exactly_90_minutes_accepted(client):
    """S4 boundary: deadline exactly 90 min ahead is accepted (cap is > comparison)."""
    body = _valid_body()
    body["deadline_at"] = (datetime.now(timezone.utc) + timedelta(minutes=90)).isoformat()
    response = client.post(
        "/v1/executor-executions",
        json=body,
        headers=_auth() | {"Idempotency-Key": "probe-exact-90"},
    )
    assert response.status_code == 202


def test_probe_s4_just_over_90_rejected_with_exact_text(client):
    """S4 boundary: 90 min + 1 s is rejected, INVALID_REQUEST, 'maximum of 90 minutes'."""
    body = _valid_body()
    body["deadline_at"] = (datetime.now(timezone.utc) + timedelta(minutes=90, seconds=1)).isoformat()
    response = client.post(
        "/v1/executor-executions",
        json=body,
        headers=_auth() | {"Idempotency-Key": "probe-90-plus-1s"},
    )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "INVALID_REQUEST"
    assert "maximum of 90 minutes" in detail["detail"]


def test_probe_s1_temperature_only_seed_omitted():
    """S1 partial case: temperature set, seed unset -> temperature in payload, seed omitted."""
    from app.services import executor_llm_service

    settings = SimpleNamespace(
        EXECUTOR_LLM_BASE_URL="http://127.0.0.1:8080/v1",
        EXECUTOR_LLM_API_KEY="test-key",
        EXECUTOR_LLM_MODEL="qwen4-35b-a3b-gsq-rco-iq3_xxs",
        EXECUTOR_LLM_TIMEOUT_SECONDS=300,
        EXECUTOR_LLM_MAX_TOKENS=6144,
        EXECUTOR_LLM_TEMPERATURE=0.7,
        EXECUTOR_LLM_SEED=None,
    )
    with patch.object(executor_llm_service, "get_settings", return_value=settings), \
         patch("app.services.executor_llm_service.requests.post") as mock_post:
        mock_post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        executor_llm_service.call_executor_model([{"role": "user", "content": "ping"}])
        payload = mock_post.call_args.kwargs["json"]
        assert payload["temperature"] == 0.7
        assert "seed" not in payload


RECIPE_BODY = (
    "## R-01. Guiso de la casa\n"
    "Ingredientes y preparacion paso a paso: cociendo la cebolla con aceite a fuego "
    "medio hasta que transparente, agregando el ajo picado y los demas ingredientes "
    "hasta que la mezcla espese y quede lista para servir en platos hondos.\n\n"
    "## R-02. Tamal oaxaqueno\n"
    "Ingredientes y preparacion paso a paso: la masa se mezcla con el caldo y se "
    "envuelve en hojas de maiz y se cocina al vapor hasta que firme al tacto.\n\n"
    "## R-03. Chicha morada\n"
    "Ingredientes y preparacion paso a paso: el maiz morado se hierve con canela y "
    "pinia, se cuela y se azucar al gusto antes de enfriar bien en la nevera."
)


@patch("app.nodes.executor.content_generator.call_executor_model")
@patch("app.nodes.executor.product_planner.call_executor_model",
       return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_probe_gate_and_salvage_interaction(_planner, _generator, monkeypatch):
    """S2+S3 interaction: deadline passes after 1 section; that section declares 3
    headers vs 25 promised -> the gate fires ONE targeted re-draft carrying the
    corrective hint (getattr default True path), and the worker salvages the
    partial product as succeeded with the assembler's honest shortfall warning."""
    from app.nodes.executor import content_generator as cg

    prompts = []

    def fake(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return RECIPE_BODY

    _generator.side_effect = fake
    monkeypatch.setattr(cg, "get_settings", _plain_settings)

    store = _store_with_deadline_passing(pass_after_read=3)
    graph = build_executor_graph()

    ok, state, result = _run_worker(store, graph)

    assert ok is True
    assert state == "succeeded"
    assert store.row["state"] == "succeeded"
    call = store.finalize_calls[0]
    assert call["state"] == "succeeded"
    assert call["deadline_exceeded"] is False
    assert call["error_code"] is None

    product = store.result_bodies[0]
    assert product["metadata"]["salvaged"] is True
    assert len(product["content"]) == 1
    # ONE directed re-draft only: initial draft + gate pass = 2 calls, never a loop.
    assert _generator.call_count == 2
    # The re-draft prompt carries the corrective completeness hint demanding the count.
    hint_prompts = [p for p in prompts if "Hint correctivo de completitud" in p]
    assert len(hint_prompts) == 1
    assert "25" in hint_prompts[0]
    # The re-drafted section still declares 3 headers -> honest degradation warning
    # from the assembler flows into the salvaged product.
    assert any("el contenido declara 3 recetas numeradas" in w
               and "el brief promete 25" in w for w in product["warnings"])
    # Outline sections without content still warned (salvage honesty).
    assert any("Recetas" in w and "no tiene contenido generado" in w for w in product["warnings"])