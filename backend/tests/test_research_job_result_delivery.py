"""Tests for T3 research-result-delivery: Agent report polling, persistence, and retrieval.

Covers:
- sync_research_job_with_agent: mapping Agent execution states to backend persistence
  (succeeded -> atomic finalize; failed/cancelled -> failed; 404 -> reconciliation;
  410 -> failed expired; transport errors -> no mutation; terminal/settled -> no-op).
- poll_research_execution_until_terminal: bounded polling loop that stops on terminal state.
- start_research_polling: launches a daemon thread running the poll loop.
- get_research_job_result: assembles job + attempts + current artifact.
- GET /research-jobs/{job_id}: ownership scoping, lazy sync, response shape.
- POST /research-jobs: accepted dispatch starts the background poller.
"""

import json
import threading
from datetime import datetime, timezone
from hashlib import sha256
from types import ModuleType
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient


def _now():
    return datetime.now(timezone.utc)


def _job(status="researching", current_version=None, job_id=None, **extra):
    return {
        "id": job_id or uuid4(),
        "conversation_id": extra.pop("conversation_id", uuid4()),
        "request_json": {"market": "fintech", "target_segment": "urban"},
        "status": status,
        "current_version": current_version,
        "created_at": _now(),
        "updated_at": _now(),
        **extra,
    }


def _attempt(status="running", job_id=None, agent_research_id=None, **extra):
    return {
        "id": extra.pop("id", uuid4()),
        "job_id": job_id or uuid4(),
        "attempt_no": 1,
        "agent_research_id": agent_research_id or str(uuid4()),
        "request_digest": "0" * 64,
        "status": status,
        "created_at": _now(),
        "updated_at": _now(),
        "started_at": _now(),
        "ended_at": None,
        "error_message": None,
        **extra,
    }


def _artifact(job_id, attempt_id, version=1, report=None, **extra):
    return {
        "id": extra.pop("id", uuid4()),
        "job_id": job_id,
        "attempt_id": attempt_id,
        "version": version,
        "schema_version": "1.0",
        "report_status": "completed",
        "report_jsonb": report if report is not None else {"summary": "ok"},
        "content_digest": "a" * 64,
        "created_at": _now(),
        **extra,
    }


def _agent_response(state, execution_id, result=None, error=None, contract_version="1.0", progress=None):
    body = {
        "contract_version": contract_version,
        "execution_id": str(execution_id),
        "job_id": str(uuid4()),
        "attempt_id": str(uuid4()),
        "state": state,
        "created_at": "2026-12-18T00:00:00Z",
        "deadline_at": "2026-12-18T00:15:00Z",
    }
    if result is not None:
        body["result"] = result
    if error is not None:
        body["error"] = error
    if progress is not None:
        body["progress"] = progress
    return httpx.Response(200, json=body)


class FakeAgentClient:
    """Minimal stand-in for DataAgentClient used by sync/poll/cancel tests."""

    def __init__(self, response=None, error=None, cancel_response=None, cancel_error=None):
        self._response = response
        self._error = error
        self._cancel_response = cancel_response
        self._cancel_error = cancel_error
        self.calls = []

    def ensure_service_auth_configured(self):
        return None

    def get_research_execution(self, execution_id):
        self.calls.append(execution_id)
        if self._error is not None:
            raise self._error
        return self._response

    def cancel_research_execution(self, execution_id):
        self.calls.append(execution_id)
        if self._cancel_error is not None:
            raise self._cancel_error
        return self._cancel_response


class TestCancelResearchJob:
    """F5 T3: user-initiated cancellation of a live research job."""

    def test_cancel_marks_job_cancelled_on_accepted(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"], agent_research_id=str(uuid4()))
        client = FakeAgentClient(
            cancel_response=httpx.Response(
                202, json={"execution_id": attempt["agent_research_id"], "state": "cancellation_requested"}
            )
        )

        with (
            patch.object(research_job_service, "get_research_job_by_id", side_effect=[job, {**job, "status": "cancelled"}]),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "update_research_job_attempt_status", return_value=True) as upd_attempt,
            patch.object(research_job_service, "update_research_job_status", return_value=True) as upd_job,
        ):
            result = research_job_service.cancel_research_job(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        assert upd_attempt.call_args.kwargs.get("status") == "failed"
        assert upd_job.call_args.kwargs.get("status") == "cancelled"
        assert upd_job.call_args.kwargs.get("current_status") == "researching"
        assert result["status"] == "cancelled"

    def test_cancel_raises_when_job_already_terminal(self):
        from app.services import research_job_service
        from app.core.exceptions import BusinessRuleError

        job = _job(status="cancelled")
        client = FakeAgentClient()

        with patch.object(research_job_service, "get_research_job_by_id", return_value=job):
            with pytest.raises(BusinessRuleError):
                research_job_service.cancel_research_job(
                    db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
                )

    def test_cancel_raises_when_no_live_attempt(self):
        from app.services import research_job_service
        from app.core.exceptions import BusinessRuleError

        job = _job(status="researching")
        attempt = _attempt(status="succeeded", job_id=job["id"])
        client = FakeAgentClient()

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
        ):
            with pytest.raises(BusinessRuleError):
                research_job_service.cancel_research_job(
                    db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
                )


class TestSyncSucceeded:
    def test_succeeded_report_is_finalized_atomically_with_digest_and_version(self):
        from app.services import research_job_service

        job = _job(status="researching", current_version=None)
        attempt = _attempt(status="running", job_id=job["id"], agent_research_id=str(uuid4()))
        report = {"summary": "hallazgos", "sources": [{"url": "https://example.com"}]}
        client = FakeAgentClient(response=_agent_response("succeeded", attempt["agent_research_id"], result=report))

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "atomic_finalize_attempt_result", return_value=_artifact(job["id"], attempt["id"])) as finalize,
            patch.object(research_job_service, "get_research_job_by_id", side_effect=[job, {**job, "status": "review_required", "current_version": 1}]),
        ):
            result = research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        assert finalize.call_count == 1
        kwargs = finalize.call_args.kwargs
        assert kwargs["attempt_id"] == attempt["id"]
        assert kwargs["job_id"] == job["id"]
        assert kwargs["report_jsonb"] == report
        expected_digest = sha256(
            json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        assert kwargs["content_digest"] == expected_digest
        assert kwargs["new_version"] == 1
        assert kwargs["schema_version"] == "1.0"
        assert kwargs["report_status"] == "completed"
        assert isinstance(kwargs["artifact_id"], UUID)
        assert result["status"] == "review_required"

    def test_succeeded_report_honors_report_status_and_version_bump(self):
        from app.services import research_job_service

        job = _job(status="researching", current_version=2)
        attempt = _attempt(status="outcome_unknown", job_id=job["id"])
        report = {"report_status": "insufficient_evidence", "summary": "pocos resultados"}
        client = FakeAgentClient(
            response=_agent_response("succeeded", attempt["agent_research_id"], result=report)
        )

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "atomic_finalize_attempt_result", return_value=None) as finalize,
        ):
            research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        kwargs = finalize.call_args.kwargs
        assert kwargs["new_version"] == 3
        assert kwargs["report_status"] == "insufficient_evidence"

    def test_succeeded_without_result_payload_marks_job_failed(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"])
        client = FakeAgentClient(response=_agent_response("succeeded", attempt["agent_research_id"]))

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "atomic_finalize_attempt_result") as finalize,
            patch.object(research_job_service, "update_research_job_attempt_status", return_value=True) as upd_attempt,
            patch.object(research_job_service, "update_research_job_status", return_value=True) as upd_job,
        ):
            research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        finalize.assert_not_called()
        assert upd_attempt.call_args.args[1:] == (attempt["id"], "failed") or upd_attempt.call_args.kwargs.get("status") == "failed"
        assert upd_job.call_args.kwargs.get("status") == "failed"


class TestSyncFailureStates:
    def test_agent_failed_marks_attempt_and_job_failed_with_error_code(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"])
        client = FakeAgentClient(
            response=_agent_response(
                "failed", attempt["agent_research_id"], error={"code": "WORKER_ERROR", "message": "boom", "retryable": False}
            )
        )

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "update_research_job_attempt_status", return_value=True) as upd_attempt,
            patch.object(research_job_service, "update_research_job_status", return_value=True) as upd_job,
            patch.object(research_job_service, "atomic_finalize_attempt_result") as finalize,
        ):
            research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        finalize.assert_not_called()
        attempt_kwargs = upd_attempt.call_args.kwargs
        assert attempt_kwargs.get("status") == "failed"
        assert attempt_kwargs.get("current_status") == "running"
        assert "WORKER_ERROR" in (attempt_kwargs.get("error_message") or "")
        job_kwargs = upd_job.call_args.kwargs
        assert job_kwargs.get("status") == "failed"
        assert job_kwargs.get("current_status") == "researching"

    def test_agent_cancelled_marks_attempt_failed_and_job_cancelled(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="outcome_unknown", job_id=job["id"])
        client = FakeAgentClient(
            response=_agent_response(
                "cancelled", attempt["agent_research_id"], error={"code": "CANCELLED", "message": "cancelled", "retryable": False}
            )
        )

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "update_research_job_attempt_status", return_value=True) as upd_attempt,
            patch.object(research_job_service, "update_research_job_status", return_value=True) as upd_job,
        ):
            research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        assert upd_attempt.call_args.kwargs.get("status") == "failed"
        assert upd_attempt.call_args.kwargs.get("current_status") == "outcome_unknown"
        assert upd_job.call_args.kwargs.get("status") == "cancelled"

    def test_execution_not_found_marks_reconciliation(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"])
        client = FakeAgentClient(response=httpx.Response(404, json={"code": "NOT_FOUND"}))

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "transition_attempt_to_reconciliation", return_value=True) as transition,
            patch.object(research_job_service, "update_research_job_status") as upd_job,
        ):
            research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        transition.assert_called_once()
        assert transition.call_args.kwargs.get("attempt_id") == attempt["id"] or transition.call_args.args[1] == attempt["id"]
        upd_job.assert_not_called()

    def test_expired_result_marks_job_failed_with_expired_error(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"])
        client = FakeAgentClient(response=httpx.Response(410, json={"code": "EXECUTION_RESULT_EXPIRED"}))

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "update_research_job_attempt_status", return_value=True) as upd_attempt,
            patch.object(research_job_service, "update_research_job_status", return_value=True) as upd_job,
        ):
            research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        assert "EXECUTION_RESULT_EXPIRED" in (upd_attempt.call_args.kwargs.get("error_message") or "")
        assert upd_job.call_args.kwargs.get("status") == "failed"


class TestSyncNoOps:
    def test_still_running_execution_does_not_mutate_state(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"])
        client = FakeAgentClient(response=_agent_response("running", attempt["agent_research_id"]))

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "atomic_finalize_attempt_result") as finalize,
            patch.object(research_job_service, "update_research_job_status") as upd_job,
            patch.object(research_job_service, "update_research_job_attempt_status") as upd_attempt,
        ):
            result = research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        finalize.assert_not_called()
        upd_job.assert_not_called()
        upd_attempt.assert_not_called()
        assert result["status"] == "researching"

    def test_terminal_job_is_not_synced(self):
        from app.services import research_job_service

        job = _job(status="review_required", current_version=1)
        client = FakeAgentClient()

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt") as get_attempt,
        ):
            result = research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        assert client.calls == []
        get_attempt.assert_not_called()
        assert result is job

    def test_settled_attempt_is_not_synced(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="succeeded", job_id=job["id"])
        client = FakeAgentClient()

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
        ):
            research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        assert client.calls == []

    def test_transport_error_does_not_mutate_state(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"])
        client = FakeAgentClient(error=httpx.ConnectError("connection refused"))

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "update_research_job_status") as upd_job,
            patch.object(research_job_service, "transition_attempt_to_reconciliation") as transition,
        ):
            result = research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        upd_job.assert_not_called()
        transition.assert_not_called()
        assert result["status"] == "researching"

    def test_nonmatching_execution_id_does_not_mutate_state(self):
        from app.services import research_job_service

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"])
        client = FakeAgentClient(
            response=_agent_response("succeeded", str(uuid4()), result={"summary": "otro"})
        )

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "atomic_finalize_attempt_result") as finalize,
        ):
            research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        finalize.assert_not_called()


class TestPollingLoop:
    def test_poll_stops_when_job_reaches_terminal_state(self):
        from app.services import research_job_service

        sleeping = []
        jobs = [
            _job(status="researching"),
            _job(status="researching"),
            _job(status="review_required", current_version=1),
        ]
        with patch.object(
            research_job_service, "sync_research_job_with_agent", side_effect=jobs
        ) as sync:
            result = research_job_service.poll_research_execution_until_terminal(
                db_pool=MagicMock(),
                data_agent_client=FakeAgentClient(),
                job_id=jobs[0]["id"],
                interval_seconds=0.0,
                max_polls=10,
                sleep=sleeping.append,
            )

        assert sync.call_count == 3
        assert result["status"] == "review_required"
        assert len(sleeping) == 2  # slept between non-terminal polls only

    def test_poll_stops_on_unexpected_error(self):
        from app.services import research_job_service

        with patch.object(
            research_job_service,
            "sync_research_job_with_agent",
            side_effect=RuntimeError("boom"),
        ) as sync:
            with pytest.raises(RuntimeError):
                research_job_service.poll_research_execution_until_terminal(
                    db_pool=MagicMock(),
                    data_agent_client=FakeAgentClient(),
                    job_id=uuid4(),
                    interval_seconds=0.0,
                    max_polls=10,
                    sleep=lambda _s: None,
                )
        # Unexpected errors abort instead of spinning forever.
        assert sync.call_count == 1

    def test_poll_is_bounded_by_max_polls(self):
        from app.services import research_job_service

        with patch.object(
            research_job_service,
            "sync_research_job_with_agent",
            return_value=_job(status="researching"),
        ) as sync:
            result = research_job_service.poll_research_execution_until_terminal(
                db_pool=MagicMock(),
                data_agent_client=FakeAgentClient(),
                job_id=uuid4(),
                interval_seconds=0.0,
                max_polls=3,
                sleep=lambda _s: None,
            )

        assert sync.call_count == 3
        assert result["status"] == "researching"

    def test_start_research_polling_runs_loop_in_daemon_thread(self):
        from app.services import research_job_service

        with patch.object(
            research_job_service, "poll_research_execution_until_terminal", return_value=_job(status="failed")
        ) as poll:
            thread = research_job_service.start_research_polling(
                db_pool=MagicMock(), data_agent_client=FakeAgentClient(), job_id=uuid4()
            )
        thread.join(timeout=5)
        assert thread.daemon is True
        assert not thread.is_alive()
        poll.assert_called_once()


class TestGetResearchJobResult:
    def test_assembles_job_attempts_and_current_artifact(self):
        from app.services import research_job_service

        job = _job(status="review_required", current_version=1)
        attempt = _attempt(status="succeeded", job_id=job["id"])
        artifact = _artifact(job["id"], attempt["id"], version=1)

        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_research_job_attempts_for_job", return_value=[attempt]),
            patch.object(research_job_service, "get_research_artifact_version", return_value=artifact) as get_artifact,
        ):
            result = research_job_service.get_research_job_result(MagicMock(), job["id"])

        get_artifact.assert_called_once()
        assert result["job"] is job
        assert result["attempts"] == [attempt]
        assert result["result"] is artifact

    def test_returns_none_for_missing_job(self):
        from app.services import research_job_service

        with patch.object(research_job_service, "get_research_job_by_id", return_value=None):
            assert research_job_service.get_research_job_result(MagicMock(), uuid4()) is None

    def test_no_artifact_when_version_unset(self):
        from app.services import research_job_service

        job = _job(status="researching", current_version=None)
        with (
            patch.object(research_job_service, "get_research_job_by_id", return_value=job),
            patch.object(research_job_service, "get_research_job_attempts_for_job", return_value=[]),
            patch.object(research_job_service, "get_research_artifact_version") as get_artifact,
        ):
            result = research_job_service.get_research_job_result(MagicMock(), job["id"])

        get_artifact.assert_not_called()
        assert result["result"] is None


# --- Route-level tests ---


@pytest.fixture(scope="module")
def route_app():
    """App with routers mounted, importing backend modules under the conftest jwt shim."""
    from app.api.routes import research_jobs

    app = FastAPI()
    app.state.db_pool = MagicMock(name="db_pool")
    app.state.data_agent_client = None
    app.include_router(research_jobs.router)
    return app


@pytest.fixture
def route_client(route_app):
    return TestClient(route_app)


@pytest.fixture
def current_user():
    return {"id": uuid4(), "email": "test@example.com", "created_at": _now()}


def _override_auth(client, user):
    from app.api import dependencies

    client.app.dependency_overrides[dependencies.get_current_user] = lambda: user


class TestGetResearchJobRoute:
    def test_unknown_job_returns_404(self, route_client, current_user):
        from app.api.routes import research_jobs

        _override_auth(route_client, current_user)
        try:
            with patch.object(research_jobs, "get_research_job_by_id", return_value=None):
                response = route_client.get(f"/research-jobs/{uuid4()}")
            assert response.status_code == 404
            assert response.json()["detail"]["error"] == "resource_not_found"
        finally:
            route_client.app.dependency_overrides.clear()

    def test_non_owner_gets_404_and_no_sync(self, route_client, current_user):
        from app.api.routes import research_jobs

        job = _job()
        client = FakeAgentClient()
        route_client.app.state.data_agent_client = client
        _override_auth(route_client, current_user)
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value=None),
                patch.object(research_jobs, "sync_research_job_with_agent") as sync,
            ):
                response = route_client.get(f"/research-jobs/{job['id']}")
            assert response.status_code == 404
            sync.assert_not_called()
            assert client.calls == []
        finally:
            route_client.app.dependency_overrides.clear()
            route_client.app.state.data_agent_client = None

    def test_owner_gets_live_progress_passthrough(self, route_client, current_user):
        from app.api.routes import research_jobs

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"])
        client = FakeAgentClient(
            response=_agent_response(
                "running",
                attempt["agent_research_id"],
                progress={"current_node": "research_planner", "node_updated_at": "2026-12-18T00:01:00Z"},
            )
        )
        route_client.app.state.data_agent_client = client
        _override_auth(route_client, current_user)
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"], "user_id": current_user["id"]}),
                patch.object(research_jobs, "sync_research_job_with_agent", return_value=job),
                patch.object(research_jobs, "get_research_job_result", return_value={"job": job, "attempts": [attempt], "result": None}),
            ):
                response = route_client.get(f"/research-jobs/{job['id']}")

            assert response.status_code == 200, response.text
            body = response.json()
            assert body["progress"] == {"current_node": "research_planner", "node_updated_at": "2026-12-18T00:01:00Z"}
        finally:
            route_client.app.dependency_overrides.clear()
            route_client.app.state.data_agent_client = None

    def test_owner_gets_null_progress_when_agent_has_no_progress(self, route_client, current_user):
        from app.api.routes import research_jobs

        job = _job(status="researching")
        attempt = _attempt(status="running", job_id=job["id"])
        client = FakeAgentClient(response=_agent_response("running", attempt["agent_research_id"]))
        route_client.app.state.data_agent_client = client
        _override_auth(route_client, current_user)
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"], "user_id": current_user["id"]}),
                patch.object(research_jobs, "sync_research_job_with_agent", return_value=job),
                patch.object(research_jobs, "get_research_job_result", return_value={"job": job, "attempts": [attempt], "result": None}),
            ):
                response = route_client.get(f"/research-jobs/{job['id']}")

            assert response.status_code == 200, response.text
            assert response.json()["progress"] is None
        finally:
            route_client.app.dependency_overrides.clear()
            route_client.app.state.data_agent_client = None

    def test_owner_gets_status_with_result_and_lazy_sync(self, route_client, current_user):
        from app.api.routes import research_jobs

        job = _job(status="review_required", current_version=1)
        attempt = _attempt(status="succeeded", job_id=job["id"])
        artifact = _artifact(job["id"], attempt["id"], report={"summary": "hallazgos finales"})
        client = FakeAgentClient()
        route_client.app.state.data_agent_client = client
        _override_auth(route_client, current_user)
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"], "user_id": current_user["id"]}),
                patch.object(research_jobs, "sync_research_job_with_agent", return_value=job) as sync,
                patch.object(research_jobs, "get_research_job_result", return_value={"job": job, "attempts": [attempt], "result": artifact}),
            ):
                response = route_client.get(f"/research-jobs/{job['id']}")

            assert response.status_code == 200, response.text
            sync.assert_called_once()
            body = response.json()
            assert body["job_id"] == str(job["id"])
            assert body["status"] == "review_required"
            assert body["current_version"] == 1
            assert body["attempts"][0]["attempt_id"] == str(attempt["id"])
            assert body["result"]["report_jsonb"] == {"summary": "hallazgos finales"}
        finally:
            route_client.app.dependency_overrides.clear()
            route_client.app.state.data_agent_client = None

    def test_missing_agent_client_serves_persisted_state_without_sync(self, route_client, current_user):
        from app.api.routes import research_jobs

        job = _job(status="failed")
        route_client.app.state.data_agent_client = None
        _override_auth(route_client, current_user)
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"]}),
                patch.object(research_jobs, "sync_research_job_with_agent") as sync,
                patch.object(
                    research_jobs,
                    "get_research_job_result",
                    return_value={"job": job, "attempts": [], "result": None},
                ),
            ):
                response = route_client.get(f"/research-jobs/{job['id']}")

            assert response.status_code == 200, response.text
            sync.assert_not_called()
            assert response.json()["status"] == "failed"
            assert response.json()["result"] is None
        finally:
            route_client.app.dependency_overrides.clear()

    def test_route_requires_authentication(self, route_client):
        response = route_client.get(f"/research-jobs/{uuid4()}")
        assert response.status_code == 401

    def test_route_serves_persisted_state_when_sync_raises(self, route_client, current_user):
        """A failing lazy sync must not turn GET into a 500; serve persisted state."""
        from app.api.routes import research_jobs

        job = _job(status="researching")
        route_client.app.state.data_agent_client = MagicMock(name="agent_client")
        _override_auth(route_client, current_user)
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"]}),
                patch.object(research_jobs, "sync_research_job_with_agent", side_effect=RuntimeError("boom")),
                patch.object(
                    research_jobs,
                    "get_research_job_result",
                    return_value={"job": job, "attempts": [], "result": None},
                ),
            ):
                response = route_client.get(f"/research-jobs/{job['id']}")
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "researching"
        finally:
            route_client.app.dependency_overrides.clear()
            route_client.app.state.data_agent_client = None


class TestAtomicFinalizeDictRows:
    """The production pool uses row_factory=dict_row; finalize must accept dict rows.

    Regression: live T3 e2e crashed with KeyError: 1 because atomic_finalize_attempt_result
    indexed fetched rows positionally while the app pool returns dicts.
    """

    def test_atomic_finalize_accepts_dict_rows(self):
        from app.repositories.research_job_repository import atomic_finalize_attempt_result

        attempt_id, job_id, artifact_id = uuid4(), uuid4(), uuid4()
        conn = MagicMock()
        pool = MagicMock()
        pool.connection.return_value.__enter__.return_value = conn

        attempt_cur = MagicMock()
        attempt_cur.fetchone.return_value = {"id": attempt_id, "job_id": job_id, "status": "running"}
        job_cur = MagicMock()
        job_cur.fetchone.return_value = {"id": job_id, "status": "researching", "current_version": None}
        attempt_upd = MagicMock()
        attempt_upd.rowcount = 1
        artifact_cur = MagicMock()
        artifact_cur.fetchone.return_value = {
            "id": artifact_id, "job_id": job_id, "attempt_id": attempt_id, "version": 1,
            "schema_version": "1.0", "report_status": "completed", "report_jsonb": {"a": 1},
            "content_digest": "0" * 64, "created_at": None,
        }
        job_upd = MagicMock()
        job_upd.rowcount = 1
        conn.execute.side_effect = [attempt_cur, job_cur, attempt_upd, artifact_cur, job_upd]

        result = atomic_finalize_attempt_result(
            pool, attempt_id=attempt_id, artifact_id=artifact_id, job_id=job_id,
            report_jsonb={"a": 1}, content_digest="0" * 64, new_version=1,
            schema_version="1.0", report_status="completed",
        )
        assert result is not None
        assert result["version"] == 1
        assert result["job_id"] == job_id


class TestPostStartsPoller:
    def test_accepted_dispatch_starts_background_poller(self, route_client, current_user, route_app):
        from app.api.routes import research_jobs
        from app.services import research_job_service

        conversation_id = uuid4()
        job_id = uuid4()
        route_app.state.data_agent_client = MagicMock()
        route_app.state.data_agent_client.submit_research_execution.side_effect = (
            lambda payload, idempotency_key: httpx.Response(
                202,
                headers={"Location": f"/v1/research-executions/{payload['execution_id']}"},
                json={
                    "contract_version": "1.0",
                    "execution_id": payload["execution_id"],
                    "job_id": payload["job_id"],
                    "attempt_id": payload["attempt_id"],
                    "state": "accepted",
                },
            )
        )
        _override_auth(route_client, current_user)
        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "create_research_job", return_value={
                    "id": job_id,
                    "conversation_id": conversation_id,
                    "request_json": {"market": "fintech"},
                    "status": "submitted",
                    "current_version": None,
                    "created_at": _now(),
                    "updated_at": _now(),
                }),
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}),
                patch.object(research_job_service, "record_initial_agent_dispatch", return_value={"attempt_status": "running", "job_status": "researching"}),
                patch.object(research_job_service, "start_research_polling", return_value=MagicMock()) as start_poll,
            ):
                response = route_client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={
                        "conversation_id": str(conversation_id),
                        "market": "fintech",
                        "target_segment": "urban users",
                        "objective": "Identify adoption barriers",
                    },
                )

            assert response.status_code == 201, response.text
            start_poll.assert_called_once()
            assert start_poll.call_args.kwargs["job_id"] == job_id
        finally:
            route_client.app.dependency_overrides.clear()
            route_app.state.data_agent_client = None

    def test_rejected_dispatch_does_not_start_poller(self, route_client, current_user, route_app):
        from app.services import research_job_service

        conversation_id = uuid4()
        job_id = uuid4()
        route_app.state.data_agent_client = MagicMock()
        route_app.state.data_agent_client.submit_research_execution.side_effect = httpx.HTTPStatusError(
            "rejected",
            request=httpx.Request("POST", "http://agent/v1/research-executions"),
            response=httpx.Response(400, json={"code": "INVALID_REQUEST"}),
        )
        _override_auth(route_client, current_user)
        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "create_research_job", return_value={
                    "id": job_id,
                    "conversation_id": conversation_id,
                    "request_json": {"market": "fintech"},
                    "status": "submitted",
                    "current_version": None,
                    "created_at": _now(),
                    "updated_at": _now(),
                }),
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}),
                patch.object(research_job_service, "record_initial_agent_dispatch", return_value={"attempt_status": "failed", "job_status": "failed"}),
                patch.object(research_job_service, "start_research_polling") as start_poll,
            ):
                response = route_client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={
                        "conversation_id": str(conversation_id),
                        "market": "fintech",
                        "target_segment": "urban users",
                        "objective": "Identify adoption barriers",
                    },
                )

            assert response.status_code == 201, response.text
            start_poll.assert_not_called()
        finally:
            route_client.app.dependency_overrides.clear()
            route_app.state.data_agent_client = None

class TestSyncPersistsCandidates:
    """T1/B8: report candidates are persisted on sync after atomic finalize."""

    def test_succeeded_report_candidates_are_persisted_on_sync(self):
        from app.services import research_job_service

        job = _job(status="researching", current_version=None)
        attempt = _attempt(status="running", job_id=job["id"], agent_research_id=str(uuid4()))
        candidates = [
            {"marketplace": "Gumroad", "title_stem": "guia de finanzas", "sellability": 6.2},
        ]
        report = {"summary": "hallazgos", "candidates": candidates}
        client = FakeAgentClient(response=_agent_response("succeeded", attempt["agent_research_id"], result=report))

        with (
            patch.object(research_job_service, "get_research_job_by_id", side_effect=[job, {**job, "status": "review_required", "current_version": 1}]),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "atomic_finalize_attempt_result", return_value=_artifact(job["id"], attempt["id"])) as finalize,
            patch.object(research_job_service, "store_research_candidates", return_value=1) as store,
        ):
            result = research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        assert finalize.call_count == 1
        store.assert_called_once()
        kwargs = store.call_args.kwargs
        assert kwargs["job_id"] == job["id"]
        assert kwargs["execution_id"] == attempt["agent_research_id"]
        assert kwargs["candidates"] == candidates
        assert result["status"] == "review_required"

    def test_report_without_candidates_key_stores_no_rows_and_never_fails(self):
        """Missing candidates key: no persistence call, finalization unaffected."""
        from app.services import research_job_service

        job = _job(status="researching", current_version=None)
        attempt = _attempt(status="running", job_id=job["id"], agent_research_id=str(uuid4()))
        report = {"summary": "hallazgos"}  # no candidates
        client = FakeAgentClient(response=_agent_response("succeeded", attempt["agent_research_id"], result=report))

        with (
            patch.object(research_job_service, "get_research_job_by_id", side_effect=[job, {**job, "status": "review_required", "current_version": 1}]),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "atomic_finalize_attempt_result", return_value=_artifact(job["id"], attempt["id"])) as finalize,
            patch.object(research_job_service, "store_research_candidates") as store,
        ):
            result = research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        assert finalize.call_count == 1
        store.assert_not_called()
        assert result["status"] == "review_required"

    def test_candidate_store_failure_does_not_fail_finalization(self):
        """Soft-fail: persistence errors are logged, finalization and sync succeed."""
        from app.services import research_job_service

        job = _job(status="researching", current_version=None)
        attempt = _attempt(status="running", job_id=job["id"], agent_research_id=str(uuid4()))
        report = {"summary": "hallazgos", "candidates": [{"marketplace": "Gumroad", "title_stem": "x", "sellability": 5.0}]}
        client = FakeAgentClient(response=_agent_response("succeeded", attempt["agent_research_id"], result=report))

        with (
            patch.object(research_job_service, "get_research_job_by_id", side_effect=[job, {**job, "status": "review_required", "current_version": 1}]),
            patch.object(research_job_service, "get_latest_research_job_attempt", return_value=attempt),
            patch.object(research_job_service, "atomic_finalize_attempt_result", return_value=_artifact(job["id"], attempt["id"])) as finalize,
            patch.object(research_job_service, "store_research_candidates", side_effect=RuntimeError("db down")),
        ):
            result = research_job_service.sync_research_job_with_agent(
                db_pool=MagicMock(), data_agent_client=client, job_id=job["id"]
            )

        assert finalize.call_count == 1
        assert result["status"] == "review_required"
