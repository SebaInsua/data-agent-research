"""TDD tests for the ExecutorFlow job service (F2 T5).

Mirrors the ResearchFlow dispatch / sync / polling contract, adapted to the
executor domain:

- Job status ``executing`` replaces ``researching``; there is no
  ``needs_clarification`` (the executor does not converse).
- The attempt column is ``agent_execution_id``.
- The artifact content column is ``product_jsonb`` and ``report_status`` only
  allows ``completed`` / ``completed_with_warnings``.
- An accepted dispatch starts a bounded daemon poller (5.0s x 240 polls) that
  persists the product via ``sync_executor_job_with_agent``.
"""
import json
from hashlib import sha256
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest

from app.core.exceptions import ResourceNotFoundError
from app.services import executor_job_service
from app.services.data_agent_client import DataAgentConfigurationError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

EXECUTOR_BRIEF = {
    "concept": {"title_stem": "Recetario food trucks"},
    "mvp_scope": {"format": "pdf", "first_version": "25 recetas"},
}

# Outcome -> job target state, matching record_initial_agent_dispatch.
_JOB_STATUS_BY_OUTCOME = {
    "accepted": "executing",
    "rejected": "failed",
    "unknown": "reconciliation_required",
}


def _accepted_response(payload):
    """Build the Agent 202 response the executor route actually returns."""
    return httpx.Response(
        202,
        json={
            "contract_version": "1.0",
            "execution_id": payload["execution_id"],
            "job_id": payload["job_id"],
            "attempt_id": payload["attempt_id"],
            "state": "queued",
        },
        headers={"Location": f"/v1/executor-executions/{payload['execution_id']}"},
    )


def _status_error(code):
    request = httpx.Request("POST", "http://agent.test/v1/executor-executions")
    return httpx.HTTPStatusError(
        "dispatch failed", request=request, response=httpx.Response(code)
    )


def _patch_dispatch(monkeypatch):
    """Patch every repository function the dispatch path touches."""
    job_id = uuid4()
    job = {
        "id": job_id,
        "conversation_id": uuid4(),
        "request_json": {},
        "status": "submitted",
        "current_version": None,
    }
    created = {}

    monkeypatch.setattr(
        executor_job_service, "get_conversation",
        lambda pool, conversation_id, user_id: {"id": conversation_id},
    )
    monkeypatch.setattr(executor_job_service, "create_executor_job", lambda **kwargs: job)

    def _create_attempt(pool, attempt_id, job_id, attempt_no, agent_execution_id, request_digest):
        created.update(
            attempt_id=attempt_id,
            agent_execution_id=agent_execution_id,
            request_digest=request_digest,
        )
        return {"id": attempt_id, "status": "prepared"}

    monkeypatch.setattr(executor_job_service, "create_executor_job_attempt", _create_attempt)

    recorded = {}

    def _record(pool, job_id, attempt_id, outcome, error_message=None):
        recorded["outcome"] = outcome
        recorded["error_message"] = error_message
        recorded["job_status"] = _JOB_STATUS_BY_OUTCOME[outcome]
        return {"attempt_status": recorded["job_status"], "job_status": recorded["job_status"]}

    monkeypatch.setattr(executor_job_service, "record_initial_agent_dispatch", _record)

    polls = []
    monkeypatch.setattr(
        executor_job_service, "start_executor_polling",
        lambda db_pool, data_agent_client, job_id: polls.append(job_id),
    )
    return {"job": job, "created": created, "recorded": recorded, "polls": polls, "job_id": job_id}


def _dispatch(monkeypatch, submit):
    """Run the dispatch with a given submit behaviour and return (job, state, client)."""
    state = _patch_dispatch(monkeypatch)
    client = MagicMock()
    client.submit_executor_execution = MagicMock(side_effect=submit)
    job = executor_job_service.create_executor_job_from_initial_request(
        db_pool=object(),
        data_agent_client=client,
        conversation_id=uuid4(),
        user_id=uuid4(),
        executor_brief=EXECUTOR_BRIEF,
    )
    return job, state, client


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

class TestExecutorDispatch:
    def test_accepted_dispatch_marks_executing_and_starts_polling(self, monkeypatch):
        recorded_payloads = []
        recorded_keys = []

        def _submit(payload, idempotency_key):
            recorded_payloads.append(payload)
            recorded_keys.append(idempotency_key)
            return _accepted_response(payload)

        job, state, client = _dispatch(monkeypatch, _submit)

        assert job["status"] == "executing"
        assert state["recorded"]["outcome"] == "accepted"
        assert state["polls"] == [state["job_id"]]

        payload = recorded_payloads[0]
        assert payload["contract_version"] == "1.0"
        assert payload["brief"] == EXECUTOR_BRIEF
        assert payload["job_id"] == str(state["job_id"])
        assert payload["attempt_id"] == str(state["created"]["attempt_id"])
        assert payload["execution_id"]
        assert payload["deadline_at"].endswith("Z")

        # Idempotency-Key is the pre-generated execution UUID.
        assert recorded_keys[0] == payload["execution_id"]
        client.submit_executor_execution.assert_called_once()
        client.ensure_service_auth_configured.assert_called_once()

    def test_dispatch_digest_matches_canonical_payload(self, monkeypatch):
        recorded = {}

        def _submit(payload, idempotency_key):
            recorded["payload"] = payload
            return _accepted_response(payload)

        _, state, _ = _dispatch(monkeypatch, _submit)
        canonical = json.dumps(recorded["payload"], sort_keys=True, separators=(",", ":"))
        assert state["created"]["request_digest"] == sha256(canonical.encode("utf-8")).hexdigest()

    def test_missing_conversation_raises_not_found(self, monkeypatch):
        _patch_dispatch(monkeypatch)
        monkeypatch.setattr(
            executor_job_service, "get_conversation",
            lambda pool, conversation_id, user_id: None,
        )
        client = MagicMock()
        with pytest.raises(ResourceNotFoundError):
            executor_job_service.create_executor_job_from_initial_request(
                db_pool=object(),
                data_agent_client=client,
                conversation_id=uuid4(),
                user_id=uuid4(),
                executor_brief=EXECUTOR_BRIEF,
            )

    def test_missing_client_raises_configuration_error(self, monkeypatch):
        _patch_dispatch(monkeypatch)
        with pytest.raises(DataAgentConfigurationError):
            executor_job_service.create_executor_job_from_initial_request(
                db_pool=object(),
                data_agent_client=None,
                conversation_id=uuid4(),
                user_id=uuid4(),
                executor_brief=EXECUTOR_BRIEF,
            )

    @pytest.mark.parametrize(
        "dispatch_error, expected_outcome, expected_job_status",
        [
            (httpx.ReadTimeout("timeout"), "unknown", "reconciliation_required"),
            (_status_error(409), "unknown", "reconciliation_required"),
            (_status_error(500), "unknown", "reconciliation_required"),
            (_status_error(400), "rejected", "failed"),
        ],
    )
    def test_dispatch_errors_persist_truthful_state(
        self, monkeypatch, dispatch_error, expected_outcome, expected_job_status
    ):
        def _submit(payload, idempotency_key):
            raise dispatch_error

        job, state, client = _dispatch(monkeypatch, _submit)

        assert job["status"] == expected_job_status
        assert state["recorded"]["outcome"] == expected_outcome
        assert state["recorded"]["error_message"]
        # Only an accepted dispatch starts the background poller.
        assert state["polls"] == []
        client.submit_executor_execution.assert_called_once()

    def test_invalid_accepted_body_maps_to_unknown(self, monkeypatch):
        def _submit(payload, idempotency_key):
            # 202 but the identity echo is missing -> not a confirmed submission.
            return httpx.Response(
                202,
                json={"contract_version": "1.0", "state": "queued"},
                headers={"Location": "/v1/executor-executions/whatever"},
            )

        job, state, _ = _dispatch(monkeypatch, _submit)
        assert job["status"] == "reconciliation_required"
        assert state["recorded"]["outcome"] == "unknown"


# ---------------------------------------------------------------------------
# Sync (single poll)
# ---------------------------------------------------------------------------

def _patch_sync(monkeypatch, job_status, attempt_status, execution_id):
    job = {"id": uuid4(), "status": job_status, "current_version": None, "conversation_id": uuid4()}
    attempt = {"id": uuid4(), "status": attempt_status, "agent_execution_id": execution_id}
    monkeypatch.setattr(executor_job_service, "get_executor_job_by_id", lambda pool, job_id: job)
    monkeypatch.setattr(
        executor_job_service, "get_latest_executor_job_attempt", lambda pool, job_id: attempt
    )
    return job, attempt


class TestExecutorSync:
    def test_sync_404_marks_reconciliation(self, monkeypatch):
        execution_id = str(uuid4())
        job, attempt = _patch_sync(monkeypatch, "executing", "running", execution_id)
        recorded = {}
        monkeypatch.setattr(
            executor_job_service, "transition_attempt_to_reconciliation",
            lambda pool, attempt_id, error_message=None: (
                recorded.update(attempt_id=attempt_id, error_message=error_message), True
            )[1],
        )
        client = MagicMock()
        client.get_executor_execution = lambda eid: httpx.Response(404, json={"error": "not found"})

        executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])

        assert recorded["attempt_id"] == attempt["id"]
        assert recorded["error_message"]

    def test_sync_410_marks_attempt_and_job_failed(self, monkeypatch):
        execution_id = str(uuid4())
        job, attempt = _patch_sync(monkeypatch, "executing", "running", execution_id)
        recorded = {}

        def _upd_attempt(pool, attempt_id, status, current_status=None, **kwargs):
            recorded["attempt"] = (status, kwargs.get("error_message"))
            return True

        def _upd_job(pool, job_id, status, current_status=None, **kwargs):
            recorded["job"] = status
            return True

        monkeypatch.setattr(executor_job_service, "update_executor_job_attempt_status", _upd_attempt)
        monkeypatch.setattr(executor_job_service, "update_executor_job_status", _upd_job)
        client = MagicMock()
        client.get_executor_execution = lambda eid: httpx.Response(410, json={"error": "expired"})

        executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])

        assert recorded["attempt"][0] == "failed"
        assert recorded["job"] == "failed"

    def test_sync_succeeded_finalizes_clean_artifact(self, monkeypatch):
        execution_id = str(uuid4())
        job, attempt = _patch_sync(monkeypatch, "executing", "running", execution_id)
        job["current_version"] = 2
        product = {
            "spec": {},
            "content": [{"title": "a"}],
            "metadata": {},
            "provenance": {},
            "warnings": [],
            "errors": [],
        }
        recorded = {}

        def _finalize(pool, attempt_id, artifact_id, job_id, product_jsonb, content_digest,
                      new_version, schema_version, report_status):
            recorded.update(
                product_jsonb=product_jsonb,
                content_digest=content_digest,
                new_version=new_version,
                schema_version=schema_version,
                report_status=report_status,
            )
            return {"id": artifact_id}

        monkeypatch.setattr(executor_job_service, "atomic_finalize_attempt_result", _finalize)
        client = MagicMock()
        client.get_executor_execution = lambda eid: httpx.Response(
            200,
            json={
                "contract_version": "1.0",
                "execution_id": execution_id,
                "state": "succeeded",
                "result": product,
            },
        )

        executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])

        assert recorded["product_jsonb"] == product
        assert recorded["report_status"] == "completed"
        assert recorded["new_version"] == 3  # (current_version 2) + 1
        assert recorded["schema_version"] == "1.0"
        canonical = json.dumps(product, sort_keys=True, separators=(",", ":"))
        assert recorded["content_digest"] == sha256(canonical.encode("utf-8")).hexdigest()

    def test_sync_succeeded_with_warnings_marks_completed_with_warnings(self, monkeypatch):
        execution_id = str(uuid4())
        job, attempt = _patch_sync(monkeypatch, "executing", "running", execution_id)
        product = {
            "spec": {},
            "content": [{"title": "a"}],
            "metadata": {},
            "provenance": {},
            "warnings": ["timeout en una seccion"],
            "errors": [],
        }
        recorded = {}
        monkeypatch.setattr(
            executor_job_service, "atomic_finalize_attempt_result",
            lambda **kwargs: recorded.update(kwargs) or {"id": uuid4()},
        )
        client = MagicMock()
        client.get_executor_execution = lambda eid: httpx.Response(
            200,
            json={
                "contract_version": "1.0",
                "execution_id": execution_id,
                "state": "succeeded",
                "result": product,
            },
        )

        executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])
        assert recorded["report_status"] == "completed_with_warnings"

    def test_sync_succeeded_without_result_marks_failed(self, monkeypatch):
        execution_id = str(uuid4())
        job, attempt = _patch_sync(monkeypatch, "executing", "running", execution_id)
        recorded = {}
        monkeypatch.setattr(
            executor_job_service, "update_executor_job_attempt_status",
            lambda pool, attempt_id, status, current_status=None, **kwargs: (
                recorded.update(attempt=status), True
            )[1],
        )
        monkeypatch.setattr(
            executor_job_service, "update_executor_job_status",
            lambda pool, job_id, status, current_status=None, **kwargs: (
                recorded.update(job=status), True
            )[1],
        )
        client = MagicMock()
        client.get_executor_execution = lambda eid: httpx.Response(
            200,
            json={
                "contract_version": "1.0",
                "execution_id": execution_id,
                "state": "succeeded",
            },
        )

        executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])
        assert recorded["attempt"] == "failed"
        assert recorded["job"] == "failed"

    def test_sync_failed_marks_failed_with_error_code(self, monkeypatch):
        execution_id = str(uuid4())
        job, attempt = _patch_sync(monkeypatch, "executing", "running", execution_id)
        recorded = {}
        monkeypatch.setattr(
            executor_job_service, "update_executor_job_attempt_status",
            lambda pool, attempt_id, status, current_status=None, **kwargs: (
                recorded.update(attempt=(status, kwargs.get("error_message"))), True
            )[1],
        )
        monkeypatch.setattr(
            executor_job_service, "update_executor_job_status",
            lambda pool, job_id, status, current_status=None, **kwargs: (
                recorded.update(job=status), True
            )[1],
        )
        client = MagicMock()
        client.get_executor_execution = lambda eid: httpx.Response(
            200,
            json={
                "contract_version": "1.0",
                "execution_id": execution_id,
                "state": "failed",
                "error": {"code": "LLM_TIMEOUT", "message": "x", "retryable": False},
            },
        )

        executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])
        assert recorded["attempt"][0] == "failed"
        assert recorded["job"] == "failed"
        assert "LLM_TIMEOUT" in recorded["attempt"][1]

    def test_sync_failed_surfaces_agent_error_message(self, monkeypatch):
        """S10 (odd/tasks/executor-quality-wave-2.md): when the Agent's error
        payload carries a message, the persisted attempt error_message surfaces
        it alongside the code (not just the code)."""
        execution_id = str(uuid4())
        job, attempt = _patch_sync(monkeypatch, "executing", "running", execution_id)
        recorded = {}
        monkeypatch.setattr(
            executor_job_service, "update_executor_job_attempt_status",
            lambda pool, attempt_id, status, current_status=None, **kwargs: (
                recorded.update(attempt=(status, kwargs.get("error_message"))), True
            )[1],
        )
        monkeypatch.setattr(
            executor_job_service, "update_executor_job_status",
            lambda pool, job_id, status, current_status=None, **kwargs: (
                recorded.update(job=status), True
            )[1],
        )
        client = MagicMock()
        client.get_executor_execution = lambda eid: httpx.Response(
            200,
            json={
                "contract_version": "1.0",
                "execution_id": execution_id,
                "state": "failed",
                "error": {
                    "code": "EXECUTION_FAILED",
                    "message": "sección 2: timeout del LLM",
                    "retryable": False,
                },
            },
        )

        executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])

        assert recorded["attempt"][0] == "failed"
        assert recorded["job"] == "failed"
        message = recorded["attempt"][1]
        assert "EXECUTION_FAILED" in message
        assert "timeout del LLM" in message

    def test_sync_contract_mismatch_does_not_mutate(self, monkeypatch):
        execution_id = str(uuid4())
        job, attempt = _patch_sync(monkeypatch, "executing", "running", execution_id)
        recorded = {}
        monkeypatch.setattr(
            executor_job_service, "atomic_finalize_attempt_result",
            lambda **kwargs: recorded.update(finalize=True) or {"id": uuid4()},
        )
        monkeypatch.setattr(
            executor_job_service, "update_executor_job_attempt_status",
            lambda **kwargs: recorded.update(attempt=True) or True,
        )
        client = MagicMock()
        client.get_executor_execution = lambda eid: httpx.Response(
            200,
            json={
                "contract_version": "0.9",  # wrong contract -> ignore, never mutate
                "execution_id": execution_id,
                "state": "succeeded",
                "result": {"content": [{"title": "a"}]},
            },
        )

        executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])
        assert recorded == {}

    def test_sync_non_syncable_job_returns_unchanged(self, monkeypatch):
        job = {"id": uuid4(), "status": "approved", "current_version": None}
        monkeypatch.setattr(executor_job_service, "get_executor_job_by_id", lambda pool, job_id: job)
        client = MagicMock()

        result = executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])

        assert result["status"] == "approved"
        client.get_executor_execution.assert_not_called()

    def test_sync_transport_error_does_not_mutate(self, monkeypatch):
        execution_id = str(uuid4())
        job, attempt = _patch_sync(monkeypatch, "executing", "running", execution_id)
        recorded = {}
        monkeypatch.setattr(
            executor_job_service, "update_executor_job_attempt_status",
            lambda **kwargs: recorded.update(attempt=True) or True,
        )
        client = MagicMock()
        client.get_executor_execution = MagicMock(side_effect=httpx.ReadTimeout("timeout"))

        result = executor_job_service.sync_executor_job_with_agent(object(), client, job["id"])

        assert result["status"] == "executing"
        assert recorded == {}


# ---------------------------------------------------------------------------
# Polling
# ---------------------------------------------------------------------------

class TestExecutorPolling:
    def test_poll_stops_at_terminal_status(self, monkeypatch):
        calls = {"n": 0}
        sleeps = []

        def _sync(db_pool, client, job_id):
            calls["n"] += 1
            return {"id": job_id, "status": "review_required"}

        monkeypatch.setattr(executor_job_service, "sync_executor_job_with_agent", _sync)
        result = executor_job_service.poll_executor_execution_until_terminal(
            object(), MagicMock(), uuid4(),
            interval_seconds=5.0, max_polls=240, sleep=sleeps.append,
        )
        assert result["status"] == "review_required"
        assert calls["n"] == 1
        assert sleeps == []

    def test_poll_respects_max_polls(self, monkeypatch):
        calls = {"n": 0}

        def _sync(db_pool, client, job_id):
            calls["n"] += 1
            return {"id": job_id, "status": "executing"}

        monkeypatch.setattr(executor_job_service, "sync_executor_job_with_agent", _sync)
        result = executor_job_service.poll_executor_execution_until_terminal(
            object(), MagicMock(), uuid4(),
            interval_seconds=0.01, max_polls=3, sleep=lambda _s: None,
        )
        assert result["status"] == "executing"
        assert calls["n"] == 3

    def test_start_polling_spawns_daemon_thread(self, monkeypatch):
        monkeypatch.setattr(
            executor_job_service, "poll_executor_execution_until_terminal",
            lambda *args, **kwargs: None,
        )
        job_id = uuid4()
        thread = executor_job_service.start_executor_polling(object(), MagicMock(), job_id)
        thread.join(timeout=2)
        assert thread.daemon is True
        assert thread.name == f"executor-poll-{job_id}"
        assert not thread.is_alive()