"""Route contract tests for /v1/executor-executions (bearer auth, idempotency, 202/Location, GET, DELETE cancellation).

Uses a lightweight fake store so the HTTP contract is verified without a database. See
odd/tasks/executor-agent.md S4. DELETE cancellation contract: odd/tasks/executor-high-impact.md S2.
"""

import hashlib
import importlib
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.research as research_module
from app.api.routes.executor import executor_execution_router
from app.services.executor_execution_store import compute_idempotency_key_digest


class FakeExecutorStore:
    """In-memory stand-in for ExecutorExecutionStore covering the route's methods."""

    def __init__(self):
        self.executions = {}
        self.by_key_digest = {}

    def check_idempotency_key_exists(self, key_digest):
        return self.by_key_digest.get(key_digest)

    def check_execution_id_exists(self, execution_id):
        return execution_id in self.executions

    def check_job_attempt_collision(self, job_id, attempt_id):
        for row in self.executions.values():
            if row["job_id"] == job_id and row["attempt_id"] == attempt_id:
                return row
        return None

    def create_execution(self, execution_id, job_id, attempt_id, idempotency_key, request_body, deadline_at):
        body_json = json.dumps(request_body, sort_keys=True, separators=(",", ":"))
        request_digest = hashlib.sha256(body_json.encode("utf-8")).hexdigest()
        row = {
            "execution_id": execution_id,
            "job_id": job_id,
            "attempt_id": attempt_id,
            "state": "queued",
            "request_body": request_body,
            "request_digest": request_digest,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "deadline_at": deadline_at.isoformat() if isinstance(deadline_at, datetime) else deadline_at,
            "started_at": None,
            "ended_at": None,
            "result_body": None,
            "error_code": None,
        }
        self.executions[execution_id] = row
        self.by_key_digest[compute_idempotency_key_digest(idempotency_key)] = row
        return row

    def get_execution(self, execution_id):
        return self.executions.get(execution_id)

    def request_cancellation(self, execution_id):
        """Mirror of ExecutorExecutionStore.request_cancellation semantics.

        Returns (False, existing) for terminal states, (True, refreshed) when the
        cancellation is recorded, and raises RuntimeError for unknown executions.
        """
        existing = self.executions.get(execution_id)
        if existing is None:
            raise RuntimeError(f"Executor execution not found: {execution_id}")
        if existing["state"] in ("succeeded", "failed", "cancelled"):
            return False, existing
        existing["state"] = "cancellation_requested"
        existing["cancellation_requested_at"] = datetime.now(timezone.utc).isoformat()
        return True, existing

    def enforce_expiry_and_create_tombstone(self, execution_id, now):
        return self.executions.get(execution_id), False


def _valid_body(execution_id=None, job_id=None, attempt_id=None):
    deadline = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
    return {
        "contract_version": "1.0",
        "execution_id": execution_id or str(uuid.uuid4()),
        "job_id": job_id or str(uuid.uuid4()),
        "attempt_id": attempt_id or str(uuid.uuid4()),
        "deadline_at": deadline,
        "brief": {
            "concept": {"title_stem": "Recetario de cocina peruana"},
            "audience": "Food trucks",
            "objective": "vender",
            "mvp_scope": ["intro"],
        },
    }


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


def _auth(token="test-service-token"):
    return {"Authorization": f"Bearer {token}"}


def test_executor_route_requires_bearer(client):
    response = client.post(
        "/v1/executor-executions",
        json=_valid_body(),
        headers={"Idempotency-Key": "key-1"},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHORIZED"


def test_executor_route_accepts_valid_brief(client):
    request_body = _valid_body()
    response = client.post(
        "/v1/executor-executions",
        json=request_body,
        headers=_auth() | {"Idempotency-Key": "key-1"},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["execution_id"] == request_body["execution_id"]
    assert body["state"] == "queued"
    assert response.headers["location"] == "/v1/executor-executions/" + request_body["execution_id"]


def test_executor_route_rejects_missing_idempotency_key(client):
    response = client.post("/v1/executor-executions", json=_valid_body(), headers=_auth())
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "INVALID_REQUEST"


def test_executor_route_rejects_missing_brief(client):
    body = _valid_body()
    del body["brief"]
    response = client.post(
        "/v1/executor-executions",
        json=body,
        headers=_auth() | {"Idempotency-Key": "key-1"},
    )
    assert response.status_code == 400


def test_executor_route_rejects_invalid_uuid(client):
    body = _valid_body(execution_id="not-a-uuid")
    response = client.post(
        "/v1/executor-executions",
        json=body,
        headers=_auth() | {"Idempotency-Key": "key-1"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "INVALID_REQUEST"


def test_executor_route_rejects_past_deadline(client):
    body = _valid_body()
    body["deadline_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    response = client.post(
        "/v1/executor-executions",
        json=body,
        headers=_auth() | {"Idempotency-Key": "key-1"},
    )
    assert response.status_code == 400


def test_executor_route_accepts_deadline_up_to_90_minutes(client):
    """E2E finding (job daec5951): a full recipe book needs ~28 min of content;
    the backend's 40-min deadline was rejected at claim time by the agent-side
    30-min cap (400 Bad Request, job never started). The cap rose to 60, then
    to 90 for the stabilization feature (S4, odd/tasks/
    executor-quality-stabilization.md): speed no longer matters, only margin."""
    body = _valid_body()
    body["deadline_at"] = (datetime.now(timezone.utc) + timedelta(minutes=85)).isoformat()
    response = client.post(
        "/v1/executor-executions",
        json=body,
        headers=_auth() | {"Idempotency-Key": "key-85min"},
    )
    assert response.status_code == 202


def test_executor_route_rejects_deadline_over_90_minutes(client):
    """The 90-min cap still rejects a runaway deadline."""
    body = _valid_body()
    body["deadline_at"] = (datetime.now(timezone.utc) + timedelta(minutes=91)).isoformat()
    response = client.post(
        "/v1/executor-executions",
        json=body,
        headers=_auth() | {"Idempotency-Key": "key-91min"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "INVALID_REQUEST"


def test_executor_route_idempotent_replay(client):
    headers = _auth() | {"Idempotency-Key": "key-1"}
    body = _valid_body()
    first = client.post("/v1/executor-executions", json=body, headers=headers)
    assert first.status_code == 202
    second = client.post("/v1/executor-executions", json=body, headers=headers)
    assert second.status_code == 202
    assert second.json()["execution_id"] == first.json()["execution_id"]


def test_executor_route_idempotency_conflict(client):
    headers = _auth() | {"Idempotency-Key": "key-1"}
    client.post("/v1/executor-executions", json=_valid_body(), headers=headers)
    different = _valid_body(execution_id=str(uuid.uuid4()))
    response = client.post("/v1/executor-executions", json=different, headers=headers)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_executor_route_execution_id_conflict(client):
    headers = _auth() | {"Idempotency-Key": "key-1"}
    dup_id = str(uuid.uuid4())
    client.post("/v1/executor-executions", json=_valid_body(execution_id=dup_id), headers=headers)
    response = client.post(
        "/v1/executor-executions",
        json=_valid_body(execution_id=dup_id, job_id=str(uuid.uuid4()), attempt_id=str(uuid.uuid4())),
        headers=_auth() | {"Idempotency-Key": "key-2"},
    )
    assert response.status_code == 409


def _seed_execution(store, execution_id, state, **extra):
    row = {
        "execution_id": execution_id,
        "job_id": "job-001",
        "attempt_id": "att-001",
        "state": state,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "deadline_at": (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat(),
        "started_at": None,
        "ended_at": None,
        "result_body": None,
        "error_code": None,
    }
    row.update(extra)
    store.executions[execution_id] = row
    return row


def test_executor_delete_requires_bearer(client):
    response = client.delete("/v1/executor-executions/" + str(uuid.uuid4()))
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHORIZED"


def test_executor_delete_rejects_invalid_uuid(client):
    response = client.delete("/v1/executor-executions/not-a-uuid", headers=_auth())
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "INVALID_REQUEST"


def test_executor_delete_unknown_execution_returns_404(client):
    response = client.delete("/v1/executor-executions/" + str(uuid.uuid4()), headers=_auth())
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NOT_FOUND"


def test_executor_delete_queued_execution_requests_cancellation(client):
    store = client.app.state.executor_execution_store
    execution_id = str(uuid.uuid4())
    _seed_execution(store, execution_id, "queued")

    response = client.delete(f"/v1/executor-executions/{execution_id}", headers=_auth())
    assert response.status_code == 202
    body = response.json()
    assert body["state"] == "cancellation_requested"
    assert body["execution_id"] == execution_id
    # The store row actually carries the cancellation request.
    assert store.executions[execution_id]["state"] == "cancellation_requested"
    assert store.executions[execution_id].get("cancellation_requested_at")


def test_executor_delete_idempotent_re_request_stays_202(client):
    store = client.app.state.executor_execution_store
    execution_id = str(uuid.uuid4())
    _seed_execution(store, execution_id, "cancellation_requested")

    response = client.delete(f"/v1/executor-executions/{execution_id}", headers=_auth())
    assert response.status_code == 202
    assert response.json()["state"] == "cancellation_requested"


def test_executor_delete_terminal_execution_returns_200_unchanged(client):
    store = client.app.state.executor_execution_store
    execution_id = str(uuid.uuid4())
    _seed_execution(store, execution_id, "succeeded", ended_at=datetime.now(timezone.utc).isoformat())

    response = client.delete(f"/v1/executor-executions/{execution_id}", headers=_auth())
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "succeeded"
    # No cancellation side effect on terminal rows.
    assert store.executions[execution_id]["state"] == "succeeded"
    assert "cancellation_requested_at" not in store.executions[execution_id]


def test_executor_route_get_exposes_progress_fields_when_present(client):
    """S3 (odd/tasks/executor-high-impact.md): the GET exposes current_node and
    node_updated_at alongside the existing fields when the row carries them."""
    store = client.app.state.executor_execution_store
    _seed_execution(
        store, "exec-prog", "running",
        current_node="content_generator",
        node_updated_at=datetime.now(timezone.utc).isoformat(),
    )

    response = client.get("/v1/executor-executions/exec-prog", headers=_auth())
    assert response.status_code == 200
    body = response.json()
    assert body["current_node"] == "content_generator"
    assert body["node_updated_at"]


def test_executor_route_get_omits_progress_fields_when_absent(client):
    """S3: fields are exposed only when present in the row — a row without them
    (migration not yet applied, or nothing reported) omits both keys entirely."""
    store = client.app.state.executor_execution_store
    execution_id = str(uuid.uuid4())
    _seed_execution(store, execution_id, "queued")

    response = client.get(f"/v1/executor-executions/{execution_id}", headers=_auth())
    assert response.status_code == 200
    body = response.json()
    assert "current_node" not in body
    assert "node_updated_at" not in body

    # Migration applied but no node has reported yet: values are None -> omitted.
    _seed_execution(store, execution_id, "queued", current_node=None, node_updated_at=None)
    response = client.get(f"/v1/executor-executions/{execution_id}", headers=_auth())
    assert response.status_code == 200
    body = response.json()
    assert "current_node" not in body
    assert "node_updated_at" not in body


def test_executor_route_get_surfaces_persisted_error_message(client):
    """S10 (odd/tasks/executor-quality-wave-2.md): the GET error block sources the
    message from the persisted error_body (canonical JSON {code, message}, as the
    store writes it into the TEXT column), not just the synthesized string."""
    store = client.app.state.executor_execution_store
    _seed_execution(
        store, "exec-err",
        "failed",
        error_code="EXECUTION_FAILED",
        error_body=json.dumps(
            {"code": "EXECUTION_FAILED", "message": "sección 2: timeout del LLM"},
            sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ),
        ended_at=datetime.now(timezone.utc).isoformat(),
    )

    response = client.get("/v1/executor-executions/exec-err", headers=_auth())
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "failed"
    assert body["error"]["code"] == "EXECUTION_FAILED"
    assert body["error"]["message"] == "sección 2: timeout del LLM"


def test_executor_route_get_error_message_falls_back_without_error_body(client):
    """S10 preserve: a failed row without a persisted error_body (pre-change rows,
    or detail-less finalizations) keeps the previous synthesized message."""
    store = client.app.state.executor_execution_store
    _seed_execution(
        store, "exec-err-legacy", "failed",
        error_code="EXECUTION_FAILED",
        error_body=None,
        ended_at=datetime.now(timezone.utc).isoformat(),
    )

    response = client.get("/v1/executor-executions/exec-err-legacy", headers=_auth())
    assert response.status_code == 200
    body = response.json()
    assert body["error"]["code"] == "EXECUTION_FAILED"
    assert body["error"]["message"] == "Execution failed: EXECUTION_FAILED"


def test_executor_route_get_error_message_falls_back_on_unparsable_error_body(client):
    """S10 boundary: a non-JSON error_body never breaks the GET; the synthesized
    message is served instead."""
    store = client.app.state.executor_execution_store
    _seed_execution(
        store, "exec-err-junk", "failed",
        error_code="EXECUTION_FAILED",
        error_body="not-json",
        ended_at=datetime.now(timezone.utc).isoformat(),
    )

    response = client.get("/v1/executor-executions/exec-err-junk", headers=_auth())
    assert response.status_code == 200
    body = response.json()
    assert body["error"]["code"] == "EXECUTION_FAILED"
    assert body["error"]["message"] == "Execution failed: EXECUTION_FAILED"


def test_executor_route_get_not_found(client):
    response = client.get("/v1/executor-executions/unknown-id", headers=_auth())
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NOT_FOUND"


def test_executor_route_get_returns_result_when_succeeded(client):
    store = client.app.state.executor_execution_store
    store.executions["exec-ok"] = {
        "execution_id": "exec-ok",
        "job_id": "job-001",
        "attempt_id": "att-001",
        "state": "succeeded",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "deadline_at": (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat(),
        "started_at": None,
        "ended_at": None,
        "result_body": {"spec": {"concept": "x"}, "content": {"sections": {}}},
        "error_code": None,
    }
    response = client.get("/v1/executor-executions/exec-ok", headers=_auth())
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "succeeded"
    assert body["result"]["spec"]["concept"] == "x"