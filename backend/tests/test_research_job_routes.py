"""Tests for ResearchJob routes - focused on first stage: submission (150-220 lines target).

Test strategy:
- Use single FastAPI app fixture without lifespan execution
- Inject minimal jwt module via patch.dict(sys.modules, ...) only during import time, restore after
- Use dependency_overrides for authenticated-owner cases, real auth for missing/invalid tokens
- Assert no credentials→401 HTTPBearer, invalid token→401 via get_current_user, 422 validation,
  conversation missing/non-owned→404 with no repo insert and correct user_id passed, valid→201 job_id
"""

import sys
from contextlib import nullcontext
from types import ModuleType
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Depends, Request, status
from fastapi.testclient import TestClient
import httpx
from pydantic import ValidationError


@pytest.fixture(scope="session")
def jwt_stub():
    """Create minimal JWT stub with separate jwt.exceptions module, inject via patch.dict, restore after use."""

    class InvalidTokenError(Exception):
        pass

    class JwtStub:
        @staticmethod
        def decode(token: str, secret: str = "test-secret", algorithms: list = None) -> dict:
            if token == "invalid_token":
                raise InvalidTokenError("Token inválido")
            return {"sub": str(uuid4())}

        @staticmethod
        def encode(payload: dict, secret: str, algorithm: str) -> str:
            return f"encoded_{payload.get('sub', 'unknown')}"

    stub = JwtStub()

    # Create separate jwt module with exceptions sub-module
    jwt_module = ModuleType("jwt")
    jwt_module.decode = stub.decode
    jwt_module.encode = stub.encode
    jwt_module.exceptions = ModuleType("jwt.exceptions")
    jwt_module.exceptions.InvalidTokenError = InvalidTokenError

    return jwt_module, stub


@pytest.fixture(scope="session", autouse=True)
def import_with_jwt(jwt_stub):
    """Import backend modules once with JWT stub, restore sys.modules after."""
    jwt_module, _ = jwt_stub

    # Inject before importing backend modules - inject jwt.exceptions as separate ModuleType
    patcher = patch.dict(sys.modules, {"jwt": jwt_module, "jwt.exceptions": jwt_module.exceptions})
    patcher.start()

    from app.api.routes import conversations, research_jobs
    from app.schemas.research_job import ResearchJobInitialCreateRequest, ResearchJobResponse

    # Create minimal app without lifespan execution
    app = FastAPI()
    app.state.db_pool = MagicMock()

    @app.get("/test-auth")
    def test_endpoint(user: dict = Depends(research_jobs.get_current_user)):
        return {"ok": True}

    app.include_router(conversations.router)
    app.include_router(research_jobs.router)

    yield app, research_jobs, ResearchJobInitialCreateRequest, ResearchJobResponse

    # Cleanup: restore original sys.modules state via patcher.stop()
    patcher.stop()


@pytest.fixture
def client(import_with_jwt):
    """Test client using real app from import, no lifespan execution."""
    app, _, _, _ = import_with_jwt
    return TestClient(app)


@pytest.fixture
def mock_current_user():
    """Mock authenticated user for dependency overrides."""
    return {"id": uuid4(), "email": "test@example.com", "created_at": datetime.now()}


@pytest.fixture
def mock_db_pool():
    """Mock database connection pool."""
    return MagicMock()


class TestCancelResearchJobRoute:
    """F5 T4: POST /research-jobs/{job_id}/cancel behavior (401/404/409/502/200)."""

    def _job(self, status="researching"):
        return {
            "id": uuid4(),
            "conversation_id": uuid4(),
            "request_json": {"market": "fintech", "target_segment": "urban"},
            "status": status,
            "current_version": None,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }

    def test_cancel_denies_without_credentials(self, client):
        response = client.post(f"/research-jobs/{uuid4()}/cancel")
        assert response.status_code == 401

    def test_cancel_404_when_job_missing(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            with patch.object(research_jobs, "get_research_job_by_id", return_value=None):
                response = client.post(
                    f"/research-jobs/{uuid4()}/cancel",
                    headers={"Authorization": "Bearer any_token"},
                )
            assert response.status_code == 404
        finally:
            client.app.dependency_overrides.clear()

    def test_cancel_409_when_not_cancellable(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs
        from app.core.exceptions import BusinessRuleError

        job = self._job(status="cancelled")
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"]}),
                patch.object(
                    research_jobs.research_job_service,
                    "cancel_research_job",
                    side_effect=BusinessRuleError("no cancellable"),
                ),
            ):
                response = client.post(
                    f"/research-jobs/{job['id']}/cancel",
                    headers={"Authorization": "Bearer any_token"},
                )
            assert response.status_code == 409
        finally:
            client.app.dependency_overrides.clear()

    def test_cancel_502_when_agent_unavailable(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs
        from app.services.research_job_service import ResearchCancellationError

        job = self._job(status="researching")
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"]}),
                patch.object(
                    research_jobs.research_job_service,
                    "cancel_research_job",
                    side_effect=ResearchCancellationError("agent down"),
                ),
            ):
                response = client.post(
                    f"/research-jobs/{job['id']}/cancel",
                    headers={"Authorization": "Bearer any_token"},
                )
            assert response.status_code == 502
        finally:
            client.app.dependency_overrides.clear()

    def test_cancel_200_marks_job_cancelled(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs

        job = self._job(status="researching")
        cancelled = {**job, "status": "cancelled"}
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"]}),
                patch.object(
                    research_jobs.research_job_service,
                    "cancel_research_job",
                    return_value=cancelled,
                ),
            ):
                response = client.post(
                    f"/research-jobs/{job['id']}/cancel",
                    headers={"Authorization": "Bearer any_token"},
                )
            assert response.status_code == 200
            assert response.json()["status"] == "cancelled"
        finally:
            client.app.dependency_overrides.clear()


class TestResearchJobRouteAuth:
    """Test authentication requirements (no credentials, invalid token)."""

    def test_research_jobs_route_denies_without_credentials_httpbearer(self, client):
        """RED: HTTPBearer denies requests without Authorization header (401)."""
        response = client.post(
            "/research-jobs",
            json={
                "conversation_id": str(uuid4()),
                "market": "finance",
                "target_segment": "retail_investors",
                "objective": "Analyze trends here and now",
                "geography": "US",
                "language": "en",
                "max_results_per_query": 10,
            }
        )

        assert response.status_code == 401, f"Expected 401, got {response.status_code}: {response.json()}"
        body = response.json()
        detail = str(body.get("detail", ""))
        assert "Bearer" in detail or "WWW-Authenticate" in detail or "Not authenticated" in detail

    def test_research_jobs_route_401_invalid_token_via_real_get_current_user(self, client):
        """GREEN: Invalid token triggers jwt.exceptions.InvalidTokenError via get_current_user.

        The jwt stub decodes 'invalid_token' to raise InvalidTokenError, which get_current_user
        catches and converts to 401 with appropriate detail message. No override - real path.
        """
        response = client.post(
            "/research-jobs",
            headers={"Authorization": "Bearer invalid_token"},
            json={
                "conversation_id": str(uuid4()),
                "market": "finance",
                "target_segment": "retail_investors",
                "objective": "Analyze trends here and now",
                "geography": "US",
                "language": "en",
                "max_results_per_query": 10,
            }
        )

        assert response.status_code == 401, f"Expected 401 for invalid token, got {response.status_code}: {response.json()}"
        body = response.json()
        detail = str(body.get("detail", ""))
        # JWT error converted: get_current_user sets detail="Token inválido o expirado."
        assert "Token inválido" in detail or "Bearer" in detail


class TestResearchJobRouteSchemaValidation:
    """Test request schema validation."""

    def test_research_jobs_route_validates_market_length(self, client, mock_db_pool, mock_current_user):
        """GREEN: market must be 2..200 chars."""
        from app.api import dependencies

        # Use dependency_overrides on the exact captured dependency, not module patching
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            response = client.post(
                "/research-jobs",
                headers={"Authorization": "Bearer any_token"},
                json={
                    "conversation_id": str(uuid4()),
                    "market": "x",  # Too short (< 2)
                    "target_segment": "retail_investors",
                    "objective": "Analyze trends here and now",
                    "geography": "US",
                    "language": "en",
                    "max_results_per_query": 10,
                }
            )

            assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.json()}"
        finally:
            client.app.dependency_overrides.clear()

        # Verify market length was actually validated (double-check via schema)
        from app.schemas.research_job import ResearchJobInitialCreateRequest
        with pytest.raises(ValidationError):
            ResearchJobInitialCreateRequest(
                conversation_id=uuid4(),
                market="x",
                target_segment="retail_investors",
                objective="test",
                geography="US",
                language="en",
                max_results_per_query=10,
            )


class TestResearchJobConversationOwnership:
    """Test conversation ownership validation (missing/non-owned → 404)."""

    def test_research_jobs_route_returns_404_missing_conversation_no_insert(
        self, client, mock_db_pool, mock_current_user
    ):
        """RED: Missing conversation → 404, repo create NOT called, user_id correctly passed."""
        from app.api import dependencies
        from app.services import research_job_service

        # Use dependency_overrides on the exact captured dependency
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value=None) as mock_gc,
                patch.object(research_job_service, "create_research_job") as mock_create,
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={
                        "conversation_id": str(uuid4()),
                        "market": "finance",
                        "target_segment": "retail_investors",
                        "objective": "Analyze trends here and now",
                        "geography": "US",
                        "language": "en",
                        "max_results_per_query": 10,
                    }
                )

            mock_gc.assert_called_once()
            assert mock_gc.call_args.kwargs.get("user_id") == mock_current_user["id"]
            mock_create.assert_not_called()
            assert response.status_code == 404, f"Expected 404, got {response.status_code}: {response.json()}"
            body = response.json()
            detail = body.get("detail", {})
            if isinstance(detail, dict):
                assert detail.get("error") == "resource_not_found"
        finally:
            client.app.dependency_overrides.clear()

    def test_unconfigured_agent_fails_before_creating_a_research_job(self, client, mock_current_user):
        from app.api import dependencies
        from app.services import research_job_service

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.data_agent_client = None
        conversation_id = uuid4()
        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "create_research_job") as create_job,
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={
                        "conversation_id": str(conversation_id),
                        "market": "fintech",
                        "target_segment": "urban users",
                        "objective": "Identify adoption barriers",
                    },
                )
            assert response.status_code == 503
            assert response.json()["detail"]["error"] == "data_agent_unconfigured"
            create_job.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()


class TestResearchJobListByConversation:
    """Test listing ResearchJob summaries scoped to an owned conversation."""

    def test_owner_lists_research_jobs_newest_first(self, client, mock_db_pool, mock_current_user):
        """Owner gets 200 with job summaries mapped id -> job_id, newest first."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        now = datetime.now(timezone.utc)
        job_rows = [
            {"id": uuid4(), "conversation_id": conversation_id, "request_json": {"market": "fintech"},
             "status": "review_required", "current_version": 1, "created_at": now, "updated_at": now},
            {"id": uuid4(), "conversation_id": conversation_id, "request_json": {"market": "fintech"},
             "status": "approved", "current_version": 1, "created_at": now, "updated_at": now},
        ]

        try:
            with (
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}) as mock_gc,
                patch.object(research_jobs, "get_research_job_by_conversation_id", return_value=job_rows) as mock_list,
            ):
                response = client.get(
                    f"/research-jobs?conversation_id={conversation_id}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            body = response.json()
            assert isinstance(body, list)
            assert len(body) == 2
            assert body[0]["job_id"] == str(job_rows[0]["id"])
            assert body[0]["status"] == "review_required"
            assert body[1]["job_id"] == str(job_rows[1]["id"])
            mock_gc.assert_called_once()
            assert mock_gc.call_args.kwargs.get("user_id") == mock_current_user["id"]
            mock_list.assert_called_once_with(mock_db_pool, conversation_id)
        finally:
            client.app.dependency_overrides.clear()

    def test_list_returns_404_for_non_owned_conversation(self, client, mock_db_pool, mock_current_user):
        """Non-owned or missing conversation -> 404 and the repository is not queried."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_conversation", return_value=None) as mock_gc,
                patch.object(research_jobs, "get_research_job_by_conversation_id") as mock_list,
            ):
                response = client.get(
                    f"/research-jobs?conversation_id={uuid4()}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_gc.assert_called_once()
            mock_list.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_list_returns_empty_for_conversation_without_research(self, client, mock_db_pool, mock_current_user):
        """Owned conversation with no research jobs -> 200 with an empty list."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_conversation", return_value={"id": uuid4()}),
                patch.object(research_jobs, "get_research_job_by_conversation_id", return_value=[]),
            ):
                response = client.get(
                    f"/research-jobs?conversation_id={uuid4()}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            assert response.json() == []
        finally:
            client.app.dependency_overrides.clear()


class TestConversationCreation:
    def test_create_conversation_requires_authentication(self, client):
        response = client.post("/conversations", json={"title": "Research"})
        assert response.status_code == 401

    def test_conversation_service_creates_for_authenticated_owner(self, mock_db_pool, mock_current_user):
        from app.services import conversation_service

        created_id = uuid4()
        expected = {"id": created_id, "title": "Research: fintech"}
        with patch.object(conversation_service, "create_conversation", return_value=expected) as insert:
            result = conversation_service.create_conversation_for_user(
                db_pool=mock_db_pool,
                user_id=mock_current_user["id"],
                title="Research: fintech",
            )

        assert result == expected
        kwargs = insert.call_args.kwargs
        assert kwargs["pool"] is mock_db_pool
        assert kwargs["user_id"] == mock_current_user["id"]
        assert kwargs["title"] == "Research: fintech"
        assert isinstance(kwargs["conversation_id"], UUID)

    def test_create_conversation_returns_owner_scoped_conversation(self, client, mock_current_user):
        from app.api import dependencies
        from app.api.routes import conversations
        from datetime import timezone

        now = datetime.now(timezone.utc)
        created_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        try:
            with patch.object(
                conversations,
                "create_conversation_for_user",
                return_value={
                    "id": created_id,
                    "title": "Research: fintech",
                    "created_at": now,
                    "updated_at": now,
                },
                create=True,
            ) as create_conversation:
                response = client.post(
                    "/conversations",
                    headers={"Authorization": "Bearer any_token"},
                    json={"title": "  Research: fintech  "},
                )

            assert response.status_code == 201, response.text
            body = response.json()
            assert body["id"] == str(created_id)
            assert body["title"] == "Research: fintech"
            assert body["created_at"]
            assert body["updated_at"]
            create_conversation.assert_called_once_with(
                db_pool=client.app.state.db_pool,
                user_id=mock_current_user["id"],
                title="Research: fintech",
            )

            blank_response = client.post(
                "/conversations",
                headers={"Authorization": "Bearer any_token"},
                json={"title": "   "},
            )
            assert blank_response.status_code == 422
        finally:
            client.app.dependency_overrides.clear()


class TestResearchJobSubmission:
    """Test successful submission (201 with correct response fields)."""

    def test_research_jobs_route_returns_201_researching_job_with_job_id_mapping(
        self, client, mock_db_pool, mock_current_user
    ):
        """Valid request is dispatched and returns the mapped researching job."""
        from app.api import dependencies
        from app.services import research_job_service

        test_conversation_id = uuid4()
        created_job_id = uuid4()
        now = datetime.now()

        # Use dependency_overrides on the exact captured dependency
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()
        client.app.state.data_agent_client.submit_research_execution.side_effect = lambda payload, idempotency_key: httpx.Response(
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

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": test_conversation_id, "user_id": mock_current_user["id"]}),
                patch.object(research_job_service, "create_research_job") as mock_create,
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}),
                patch.object(research_job_service, "record_initial_agent_dispatch", return_value={"attempt_status": "running", "job_status": "researching"}),
            ):
                mock_create.return_value = {
                    "id": created_job_id,
                    "conversation_id": test_conversation_id,
                    "request_json": {"market": "finance", "target_segment": "retail_investors"},
                    "status": "submitted",
                    "current_version": None,
                    "created_at": now,
                    "updated_at": now,
                }

                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={
                        "conversation_id": str(test_conversation_id),
                        "market": "finance",
                        "target_segment": "retail_investors",
                        "objective": "Analyze trends here and now",
                        "geography": "US",
                        "language": "en",
                        "max_results_per_query": 10,
                    }
                )

            assert response.status_code == 201, f"Expected 201, got {response.status_code}: {response.json()}"
            data = response.json()
            mock_create.assert_called_once()
            assert "job_id" in data and data["job_id"] == str(created_job_id)
            assert data["status"] == "researching"
            assert data["conversation_id"] == str(test_conversation_id)
        finally:
            client.app.dependency_overrides.clear()

    def test_research_job_submission_starts_agent_execution_and_marks_researching(
        self, client, mock_db_pool, mock_current_user
    ):
        from app.api import dependencies
        from app.services import research_job_service

        conversation_id = uuid4()
        job_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()
        client.app.state.data_agent_client.submit_research_execution.side_effect = lambda payload, idempotency_key: httpx.Response(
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

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "create_research_job", return_value={
                    "id": job_id,
                    "conversation_id": conversation_id,
                    "request_json": {"market": "fintech"},
                    "status": "submitted",
                    "current_version": None,
                    "created_at": datetime.now(),
                    "updated_at": datetime.now(),
                }),
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}) as create_attempt,
                patch.object(research_job_service, "record_initial_agent_dispatch", return_value={"attempt_status": "running", "job_status": "researching"}) as record_dispatch,
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={
                        "conversation_id": str(conversation_id),
                        "market": "fintech",
                        "target_segment": "urban users",
                        "objective": "Identify adoption barriers",
                        "geography": "Argentina",
                        "language": "es",
                        "max_results_per_query": 5,
                    },
                )

            assert response.status_code == 201, response.text
            body = response.json()
            assert body["status"] == "researching"
            call = client.app.state.data_agent_client.submit_research_execution.call_args
            payload = call.args[0]
            assert call.kwargs["idempotency_key"] == payload["execution_id"]
            assert payload["job_id"] == str(job_id)
            assert payload["attempt_id"] == str(create_attempt.call_args.kwargs["attempt_id"])
            assert payload["contract_version"] == "1.0"
            create_attempt.assert_called_once()
            record_dispatch.assert_called_once_with(
                pool=mock_db_pool,
                job_id=job_id,
                attempt_id=create_attempt.call_args.kwargs["attempt_id"],
                outcome="accepted",
                error_message=None,
            )
        finally:
            client.app.dependency_overrides.clear()


class TestResearchJobRouteContinuation:
    """T2 S2: route-level continuation support (previous_job_id)."""

    def test_research_jobs_route_continuation_returns_201_with_prior_research(
        self, client, mock_db_pool, mock_current_user
    ):
        """Valid continuation request dispatches with prior_research in the envelope."""
        from app.api import dependencies
        from app.services import research_job_service

        conversation_id = uuid4()
        prev_id = uuid4()
        job_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()
        client.app.state.data_agent_client.submit_research_execution.side_effect = lambda payload, idempotency_key: httpx.Response(
            202, json={"contract_version": "1.0", "execution_id": payload["execution_id"],
                       "job_id": payload["job_id"], "attempt_id": payload["attempt_id"], "state": "accepted"},
        )

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "get_research_job_by_id",
                    return_value={"id": prev_id, "conversation_id": conversation_id}),
                patch.object(research_job_service, "get_research_job_result",
                    return_value={"job": {"id": prev_id}, "result": {"report_jsonb": {
                        "executive_summary": "s", "findings": ["f"], "scores": [], "limitations": [], "evidence_count": 2}}}),
                patch.object(research_job_service, "create_research_job", return_value={
                    "id": job_id, "conversation_id": conversation_id, "request_json": {"market": "fintech"},
                    "status": "submitted", "current_version": None, "created_at": datetime.now(), "updated_at": datetime.now()}),
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}),
                patch.object(research_job_service, "record_initial_agent_dispatch",
                    return_value={"attempt_status": "running", "job_status": "researching"}),
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(conversation_id), "market": "fintech",
                          "target_segment": "urban users", "objective": "Identify adoption barriers",
                          "geography": "Argentina", "language": "es", "max_results_per_query": 5,
                          "previous_job_id": str(prev_id)},
                )

            assert response.status_code == 201, response.text
            payload = client.app.state.data_agent_client.submit_research_execution.call_args.args[0]
            prior = payload.get("prior_research")
            assert prior is not None
            assert prior["previous_job_id"] == str(prev_id)
            assert prior["executive_summary"] == "s"
            assert prior["findings"] == ["f"]
            assert prior["evidence_count"] == 2
        finally:
            client.app.dependency_overrides.clear()

    def test_research_jobs_route_continuation_unknown_previous_returns_404(
        self, client, mock_db_pool, mock_current_user
    ):
        """Unknown previous job returns 404 resource_not_found (route catches ResourceNotFoundError)."""
        from app.api import dependencies
        from app.services import research_job_service

        conversation_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "get_research_job_by_id", return_value=None),
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(conversation_id), "market": "fintech",
                          "target_segment": "urban users", "objective": "Identify adoption barriers",
                          "previous_job_id": str(uuid4())},
                )
            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
        finally:
            client.app.dependency_overrides.clear()


class TestResearchJobDecision:
    """T6: approve/reject a review_required research job via PATCH /{job_id}/status."""

    def _job_row(self, job_id, conversation_id, status, version=1):
        now = datetime.now(timezone.utc)
        return {
            "id": job_id,
            "conversation_id": conversation_id,
            "request_json": {"market": "fintech"},
            "status": status,
            "current_version": version,
            "created_at": now,
            "updated_at": now,
        }

    def test_owner_approves_review_required_job(self, client, mock_db_pool, mock_current_user):
        """Owner approves a review_required job -> 200 with approved status and CAS args."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = self._job_row(job_id, conversation_id, "review_required")
        job_approved = self._job_row(job_id, conversation_id, "approved")

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", side_effect=[job_review, job_approved]),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status", return_value=True) as mock_update,
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "approved", "current_status": "review_required"},
                )

            assert response.status_code == 200, response.text
            body = response.json()
            assert body["status"] == "approved"
            assert body["job_id"] == str(job_id)
            mock_update.assert_called_once()
            assert mock_update.call_args.kwargs["status"] == "approved"
            assert mock_update.call_args.kwargs["current_status"] == "review_required"
        finally:
            client.app.dependency_overrides.clear()

    def test_owner_rejects_review_required_job(self, client, mock_db_pool, mock_current_user):
        """Owner rejects a review_required job -> 200 with rejected status."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = self._job_row(job_id, conversation_id, "review_required")
        job_rejected = self._job_row(job_id, conversation_id, "rejected")

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", side_effect=[job_review, job_rejected]),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status", return_value=True),
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "rejected", "current_status": "review_required"},
                )

            assert response.status_code == 200, response.text
            assert response.json()["status"] == "rejected"
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_404_for_non_owned_job(self, client, mock_db_pool, mock_current_user):
        """Job whose conversation is not owned -> 404 and the update is not attempted."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = self._job_row(job_id, conversation_id, "review_required")

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job_row),
                patch.object(research_jobs, "get_conversation", return_value=None),
                patch.object(research_jobs, "update_research_job_status") as mock_update,
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "approved", "current_status": "review_required"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_update.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_409_when_current_status_is_stale(self, client, mock_db_pool, mock_current_user):
        """CAS mismatch (repository returns False) -> 409 business_rule_violation."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = self._job_row(job_id, conversation_id, "review_required")

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job_row),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status", return_value=False),
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "approved", "current_status": "researching"},
                )

            assert response.status_code == 409, response.text
            assert response.json()["detail"]["error"] == "business_rule_violation"
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_409_for_invalid_transition(self, client, mock_db_pool, mock_current_user):
        """Repository raises ValueError on a disallowed transition -> 409, not 500."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = self._job_row(job_id, conversation_id, "review_required")

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job_row),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status", side_effect=ValueError("Invalid transition")),
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "approved", "current_status": "researching"},
                )

            assert response.status_code == 409, response.text
            assert response.json()["detail"]["error"] == "business_rule_violation"
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_422_for_non_decision_status(self, client, mock_db_pool, mock_current_user):
        """status outside approved/rejected -> 422 and the update is not attempted."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = self._job_row(job_id, conversation_id, "review_required")

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job_row),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status") as mock_update,
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "researching", "current_status": "review_required"},
                )

            assert response.status_code == 422, response.text
            mock_update.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_422_when_body_job_id_mismatches_path(self, client, mock_db_pool, mock_current_user):
        """Body job_id different from the path job_id -> 422 and the update is not attempted."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = self._job_row(job_id, conversation_id, "review_required")

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job_row),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status") as mock_update,
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(uuid4()), "status": "approved", "current_status": "review_required"},
                )

            assert response.status_code == 422, response.text
            mock_update.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()


class TestResearchJobDecisionPersistence:
    """T2/B6a: a research_decisions row is persisted after a successful CAS
    status update; CAS/409/422 semantics stay unchanged."""

    def _artifact(self, job_id, version=1):
        now = datetime.now(timezone.utc)
        return {
            "id": uuid4(),
            "job_id": job_id,
            "version": version,
            "schema_version": "1.0",
            "report_status": "completed",
            "report_jsonb": {"summary": "ok"},
            "content_digest": "d" * 64,
            "created_at": now,
        }

    def _job_row(self, job_id, conversation_id, status, version=1):
        now = datetime.now(timezone.utc)
        return {
            "id": job_id,
            "conversation_id": conversation_id,
            "request_json": {"market": "fintech"},
            "status": status,
            "current_version": version,
            "created_at": now,
            "updated_at": now,
        }

    def test_approve_persists_decision_row_after_cas_success(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = self._job_row(job_id, conversation_id, "review_required")
        job_approved = self._job_row(job_id, conversation_id, "approved", version=1)
        artifact = self._artifact(job_id, version=1)

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", side_effect=[job_review, job_approved]),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status", return_value=True),
                patch.object(research_jobs, "get_research_artifact_version", return_value=artifact) as mock_artifact,
                patch.object(research_jobs, "create_research_decision", return_value={"id": uuid4(), "decision": "approved"}) as mock_decision,
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "approved", "current_status": "review_required"},
                )

            assert response.status_code == 200, response.text
            mock_artifact.assert_called_once_with(pool=mock_db_pool, job_id=job_id, version=1)
            kwargs = mock_decision.call_args.kwargs
            assert kwargs["job_id"] == job_id
            assert kwargs["artifact_version_id"] == artifact["id"]
            assert kwargs["decision"] == "approved"
            assert kwargs["actor_user_id"] == mock_current_user["id"]
            assert kwargs["content_digest"] == artifact["content_digest"]
        finally:
            client.app.dependency_overrides.clear()

    def test_reject_persists_decision_row_after_cas_success(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = self._job_row(job_id, conversation_id, "review_required")
        job_rejected = self._job_row(job_id, conversation_id, "rejected", version=1)
        artifact = self._artifact(job_id, version=1)

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", side_effect=[job_review, job_rejected]),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status", return_value=True),
                patch.object(research_jobs, "get_research_artifact_version", return_value=artifact),
                patch.object(research_jobs, "create_research_decision", return_value={"id": uuid4(), "decision": "rejected"}) as mock_decision,
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "rejected", "current_status": "review_required"},
                )

            assert response.status_code == 200, response.text
            assert mock_decision.call_args.kwargs["decision"] == "rejected"
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_persistence_failure_does_not_roll_back_status_update(self, client, mock_db_pool, mock_current_user):
        """Trade-off: the status update is committed before persistence; a
        persistence failure is logged and the response stays 200."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = self._job_row(job_id, conversation_id, "review_required")
        job_approved = self._job_row(job_id, conversation_id, "approved", version=1)

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", side_effect=[job_review, job_approved]),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status", return_value=True) as mock_update,
                patch.object(research_jobs, "get_research_artifact_version", return_value=self._artifact(job_id)),
                patch.object(research_jobs, "create_research_decision", side_effect=RuntimeError("db down")),
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "approved", "current_status": "review_required"},
                )

            assert response.status_code == 200, response.text
            assert response.json()["status"] == "approved"
            mock_update.assert_called_once()
        finally:
            client.app.dependency_overrides.clear()

    def test_missing_artifact_skips_decision_persistence(self, client, mock_db_pool, mock_current_user):
        """No finalized artifact (current_version None): status update succeeds,
        no decision row is persisted."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = self._job_row(job_id, conversation_id, "review_required")
        job_approved = self._job_row(job_id, conversation_id, "approved", version=None)

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", side_effect=[job_review, job_approved]),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status", return_value=True),
                patch.object(research_jobs, "get_research_artifact_version") as mock_artifact,
                patch.object(research_jobs, "create_research_decision") as mock_decision,
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "approved", "current_status": "review_required"},
                )

            assert response.status_code == 200, response.text
            mock_artifact.assert_not_called()
            mock_decision.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_failed_cas_does_not_persist_decision(self, client, mock_db_pool, mock_current_user):
        """CAS miss (409): no decision row is persisted."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = self._job_row(job_id, conversation_id, "review_required")

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job_row),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "update_research_job_status", return_value=False),
                patch.object(research_jobs, "create_research_decision") as mock_decision,
            ):
                response = client.patch(
                    f"/research-jobs/{job_id}/status",
                    headers={"Authorization": "Bearer any_token"},
                    json={"job_id": str(job_id), "status": "approved", "current_status": "researching"},
                )

            assert response.status_code == 409, response.text
            mock_decision.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()


class TestResearchJobRoutePriorDecisions:
    """T3/B6b: continuation dispatch carries prior_decisions; first runs omit it."""

    def _stub_data_agent(self, client, mock_db_pool):
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()
        client.app.state.data_agent_client.submit_research_execution.side_effect = (
            lambda payload, idempotency_key: httpx.Response(
                202, json={"contract_version": "1.0", "execution_id": payload["execution_id"],
                           "job_id": payload["job_id"], "attempt_id": payload["attempt_id"], "state": "accepted"},
            )
        )

    def test_continuation_dispatch_includes_prior_decisions(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.services import research_job_service

        conversation_id = uuid4()
        prev_id = uuid4()
        job_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        self._stub_data_agent(client, mock_db_pool)
        decisions = [
            {"decision": "rejected", "market": "fintech"},
            {"decision": "approved", "market": None},
        ]

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "get_research_job_by_id",
                    return_value={"id": prev_id, "conversation_id": conversation_id}),
                patch.object(research_job_service, "get_research_job_result",
                    return_value={"job": {"id": prev_id}, "result": {"report_jsonb": {
                        "executive_summary": "s", "findings": ["f"], "scores": [], "limitations": [], "evidence_count": 1}}}),
                patch.object(research_job_service, "get_recent_conversation_decisions", return_value=decisions) as mock_decisions,
                patch.object(research_job_service, "create_research_job", return_value={
                    "id": job_id, "conversation_id": conversation_id, "request_json": {"market": "fintech"},
                    "status": "submitted", "current_version": None, "created_at": datetime.now(), "updated_at": datetime.now()}),
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}),
                patch.object(research_job_service, "record_initial_agent_dispatch",
                    return_value={"attempt_status": "running", "job_status": "researching"}),
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(conversation_id), "market": "fintech",
                          "target_segment": "urban users", "objective": "Identify adoption barriers",
                          "geography": "Argentina", "language": "es", "max_results_per_query": 5,
                          "previous_job_id": str(prev_id)},
                )

            assert response.status_code == 201, response.text
            mock_decisions.assert_called_once_with(pool=mock_db_pool, conversation_id=conversation_id)
            payload = client.app.state.data_agent_client.submit_research_execution.call_args.args[0]
            assert payload.get("prior_decisions") == decisions
        finally:
            client.app.dependency_overrides.clear()

    def test_first_run_dispatch_omits_prior_decisions(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.services import research_job_service

        conversation_id = uuid4()
        job_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        self._stub_data_agent(client, mock_db_pool)

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "create_research_job", return_value={
                    "id": job_id, "conversation_id": conversation_id, "request_json": {"market": "fintech"},
                    "status": "submitted", "current_version": None, "created_at": datetime.now(), "updated_at": datetime.now()}),
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}),
                patch.object(research_job_service, "record_initial_agent_dispatch",
                    return_value={"attempt_status": "running", "job_status": "researching"}),
                patch.object(research_job_service, "get_recent_conversation_decisions") as mock_decisions,
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(conversation_id), "market": "fintech",
                          "target_segment": "urban users", "objective": "Identify adoption barriers",
                          "geography": "Argentina", "language": "es", "max_results_per_query": 5},
                )

            assert response.status_code == 201, response.text
            mock_decisions.assert_not_called()
            payload = client.app.state.data_agent_client.submit_research_execution.call_args.args[0]
            assert "prior_decisions" not in payload
        finally:
            client.app.dependency_overrides.clear()


class TestResearchCandidateHistoryRoutes:
    """T2/S4 (B8 read path): GET candidates per job and recent-across-jobs listing."""

    def _candidate_row(self, candidate_id, job_id, **overrides):
        row = {
            "id": candidate_id,
            "job_id": job_id,
            "execution_id": "exec-123",
            "marketplace": "Gumroad",
            "title_stem": "guia de finanzas personales",
            "price": 25.0,
            "currency": "USD",
            "sales_count": 120,
            "reviews_count": 40,
            "sellability": 7.4,
            "validated_marketplaces": 2,
            "multi_marketplace_validated": True,
            "evidence_urls": ["https://example.com/a"],
            "created_at": datetime(2026, 1, 1, 12, 0, 0),
        }
        row.update(overrides)
        return row

    def test_owner_gets_candidates_for_job_with_expected_shape(
        self, client, mock_db_pool, mock_current_user
    ):
        """Owner gets 200 with mapped candidate rows (id -> candidate_id)."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        job_id = uuid4()
        conversation_id = uuid4()
        rows = [
            self._candidate_row(1, job_id, sellability=8.0),
            self._candidate_row(2, job_id, sellability=5.0, marketplace="Etsy"),
        ]

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id",
                    return_value={"id": job_id, "conversation_id": conversation_id}),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "get_research_candidates_for_job", return_value=rows) as mock_get,
            ):
                response = client.get(
                    f"/research-jobs/{job_id}/candidates",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            body = response.json()
            assert isinstance(body, list)
            assert len(body) == 2
            assert body[0]["candidate_id"] == 1
            assert body[0]["job_id"] == str(job_id)
            assert body[0]["marketplace"] == "Gumroad"
            assert body[0]["title_stem"] == "guia de finanzas personales"
            assert body[0]["sellability"] == 8.0
            assert body[0]["price"] == 25.0
            assert body[0]["currency"] == "USD"
            assert body[0]["sales_count"] == 120
            assert body[0]["reviews_count"] == 40
            assert body[0]["validated_marketplaces"] == 2
            assert body[0]["multi_marketplace_validated"] is True
            assert body[0]["evidence_urls"] == ["https://example.com/a"]
            assert body[0]["execution_id"] == "exec-123"
            assert body[1]["candidate_id"] == 2
            mock_get.assert_called_once_with(mock_db_pool, job_id)
        finally:
            client.app.dependency_overrides.clear()

    def test_candidates_requires_authentication(self, client):
        """No credentials -> 401 before any repository read."""
        response = client.get(f"/research-jobs/{uuid4()}/candidates")
        assert response.status_code == 401

    def test_candidates_returns_404_when_job_missing(self, client, mock_db_pool, mock_current_user):
        """Unknown job -> 404 and the candidate getter is not queried."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=None),
                patch.object(research_jobs, "get_research_candidates_for_job") as mock_get,
            ):
                response = client.get(
                    f"/research-jobs/{uuid4()}/candidates",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_get.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_candidates_returns_404_when_conversation_not_owned(
        self, client, mock_db_pool, mock_current_user
    ):
        """Job exists but conversation is not owned -> 404, no candidate read."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id",
                    return_value={"id": uuid4(), "conversation_id": uuid4()}),
                patch.object(research_jobs, "get_conversation", return_value=None),
                patch.object(research_jobs, "get_research_candidates_for_job") as mock_get,
            ):
                response = client.get(
                    f"/research-jobs/{uuid4()}/candidates",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_get.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_candidates_returns_empty_list_for_job_without_history(
        self, client, mock_db_pool, mock_current_user
    ):
        """Owned job with no candidates yet -> 200 with an empty list, not an error."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id",
                    return_value={"id": uuid4(), "conversation_id": uuid4()}),
                patch.object(research_jobs, "get_conversation", return_value={"id": uuid4()}),
                patch.object(research_jobs, "get_research_candidates_for_job", return_value=[]),
            ):
                response = client.get(
                    f"/research-jobs/{uuid4()}/candidates",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            assert response.json() == []
        finally:
            client.app.dependency_overrides.clear()

    def test_owner_gets_recent_candidates_across_jobs_scoped_to_user(
        self, client, mock_db_pool, mock_current_user
    ):
        """Recent-across-jobs listing: 200, user-scoped, bounded limit, newest first."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        rows = [
            self._candidate_row(1, uuid4(), sellability=9.0),
            self._candidate_row(2, uuid4(), sellability=6.0),
        ]

        try:
            with patch.object(research_jobs, "get_recent_research_candidates", return_value=rows) as mock_get:
                response = client.get(
                    "/research-jobs/candidates/recent?limit=10",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            body = response.json()
            assert len(body) == 2
            assert body[0]["candidate_id"] == 1
            assert body[0]["job_id"] == str(rows[0]["job_id"])
            assert body[1]["candidate_id"] == 2
            mock_get.assert_called_once_with(mock_db_pool, mock_current_user["id"], limit=10)
        finally:
            client.app.dependency_overrides.clear()

    def test_recent_candidates_returns_empty_list_when_no_history(
        self, client, mock_db_pool, mock_current_user
    ):
        """No candidates yet -> 200 with an empty list, not an error."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with patch.object(research_jobs, "get_recent_research_candidates", return_value=[]):
                response = client.get(
                    "/research-jobs/candidates/recent",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            assert response.json() == []
        finally:
            client.app.dependency_overrides.clear()

    def test_recent_candidates_rejects_out_of_range_limit(
        self, client, mock_db_pool, mock_current_user
    ):
        """limit outside 1..50 -> 422 before any repository read."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with patch.object(research_jobs, "get_recent_research_candidates") as mock_get:
                response = client.get(
                    "/research-jobs/candidates/recent?limit=0",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 422, response.text
            mock_get.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()


class TestResearchValidationOutcomeRoutes:
    """T2/S4 (R7 validation loop): POST/GET /research-jobs/{job_id}/validation-outcomes."""

    def _outcome_row(self, outcome_id, job_id, **overrides):
        row = {
            "id": outcome_id,
            "job_id": job_id,
            "marketplace": "Gumroad",
            "title_stem": "guia de finanzas personales",
            "outcome_sales": 12,
            "outcome_revenue": 299.9,
            "outcome_notes": "3 sales in the first week",
            "recorded_at": datetime(2026, 1, 15, 12, 0, 0),
        }
        row.update(overrides)
        return row

    def test_owner_records_validation_outcome_returns_201_with_persisted_row(
        self, client, mock_db_pool, mock_current_user
    ):
        """Owner gets 201 with the persisted outcome row (id -> outcome_id)."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        job_id = uuid4()
        conversation_id = uuid4()
        row = self._outcome_row(1, job_id)

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id",
                    return_value={"id": job_id, "conversation_id": conversation_id}),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "store_validation_outcome", return_value=row) as mock_store,
            ):
                response = client.post(
                    f"/research-jobs/{job_id}/validation-outcomes",
                    json={
                        "marketplace": "Gumroad",
                        "title_stem": "guia de finanzas personales",
                        "outcome_sales": 12,
                        "outcome_revenue": 299.9,
                        "outcome_notes": "3 sales in the first week",
                    },
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 201, response.text
            body = response.json()
            assert body["outcome_id"] == 1
            assert body["job_id"] == str(job_id)
            assert body["marketplace"] == "Gumroad"
            assert body["title_stem"] == "guia de finanzas personales"
            assert body["outcome_sales"] == 12
            assert body["outcome_revenue"] == 299.9
            assert body["outcome_notes"] == "3 sales in the first week"
            mock_store.assert_called_once_with(
                pool=mock_db_pool,
                job_id=job_id,
                marketplace="Gumroad",
                title_stem="guia de finanzas personales",
                outcome_sales=12,
                outcome_revenue=299.9,
                outcome_notes="3 sales in the first week",
            )
        finally:
            client.app.dependency_overrides.clear()

    def test_post_validation_outcome_requires_authentication(self, client):
        """No credentials -> 401 before any repository write."""
        response = client.post(
            f"/research-jobs/{uuid4()}/validation-outcomes",
            json={"marketplace": "Gumroad", "title_stem": "guia"},
        )
        assert response.status_code == 401

    def test_post_validation_outcome_returns_404_when_job_missing(
        self, client, mock_db_pool, mock_current_user
    ):
        """Unknown job -> 404 and the outcome is not stored."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=None),
                patch.object(research_jobs, "store_validation_outcome") as mock_store,
            ):
                response = client.post(
                    f"/research-jobs/{uuid4()}/validation-outcomes",
                    json={"marketplace": "Gumroad", "title_stem": "guia"},
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_store.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_post_validation_outcome_returns_404_when_conversation_not_owned(
        self, client, mock_db_pool, mock_current_user
    ):
        """Job exists but conversation is not owned -> 404, no outcome stored."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id",
                    return_value={"id": uuid4(), "conversation_id": uuid4()}),
                patch.object(research_jobs, "get_conversation", return_value=None),
                patch.object(research_jobs, "store_validation_outcome") as mock_store,
            ):
                response = client.post(
                    f"/research-jobs/{uuid4()}/validation-outcomes",
                    json={"marketplace": "Gumroad", "title_stem": "guia"},
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_store.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_post_validation_outcome_returns_422_on_invalid_outcome_fields(
        self, client, mock_db_pool, mock_current_user
    ):
        """Repository ValueError (e.g. negative sales) -> 422 validation_error."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id",
                    return_value={"id": uuid4(), "conversation_id": uuid4()}),
                patch.object(research_jobs, "get_conversation", return_value={"id": uuid4()}),
                patch.object(research_jobs, "store_validation_outcome",
                    side_effect=ValueError("outcome_sales must be a non-negative integer or None")),
            ):
                response = client.post(
                    f"/research-jobs/{uuid4()}/validation-outcomes",
                    json={"marketplace": "Gumroad", "title_stem": "guia", "outcome_sales": -5},
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 422, response.text
            assert response.json()["detail"]["error"] == "validation_error"
        finally:
            client.app.dependency_overrides.clear()

    def test_owner_gets_validation_outcomes_for_job_with_expected_shape(
        self, client, mock_db_pool, mock_current_user
    ):
        """Owner gets 200 with mapped outcome rows (id -> outcome_id)."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        job_id = uuid4()
        conversation_id = uuid4()
        rows = [
            self._outcome_row(1, job_id),
            self._outcome_row(2, job_id, marketplace="Etsy", outcome_sales=None),
        ]

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id",
                    return_value={"id": job_id, "conversation_id": conversation_id}),
                patch.object(research_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_jobs, "get_validation_outcomes_for_job", return_value=rows) as mock_get,
            ):
                response = client.get(
                    f"/research-jobs/{job_id}/validation-outcomes",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            body = response.json()
            assert isinstance(body, list)
            assert len(body) == 2
            assert body[0]["outcome_id"] == 1
            assert body[0]["job_id"] == str(job_id)
            assert body[0]["marketplace"] == "Gumroad"
            assert body[0]["title_stem"] == "guia de finanzas personales"
            assert body[0]["outcome_sales"] == 12
            assert body[0]["outcome_revenue"] == 299.9
            assert body[0]["outcome_notes"] == "3 sales in the first week"
            assert body[1]["outcome_id"] == 2
            assert body[1]["outcome_sales"] is None
            mock_get.assert_called_once_with(mock_db_pool, job_id)
        finally:
            client.app.dependency_overrides.clear()

    def test_get_validation_outcomes_requires_authentication(self, client):
        """No credentials -> 401 before any repository read."""
        response = client.get(f"/research-jobs/{uuid4()}/validation-outcomes")
        assert response.status_code == 401

    def test_get_validation_outcomes_returns_404_when_job_missing(
        self, client, mock_db_pool, mock_current_user
    ):
        """Unknown job -> 404 and the outcome getter is not queried."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=None),
                patch.object(research_jobs, "get_validation_outcomes_for_job") as mock_get,
            ):
                response = client.get(
                    f"/research-jobs/{uuid4()}/validation-outcomes",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_get.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_get_validation_outcomes_returns_empty_list_for_job_without_outcomes(
        self, client, mock_db_pool, mock_current_user
    ):
        """Owned job with no outcomes yet -> 200 with an empty list, not an error."""
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id",
                    return_value={"id": uuid4(), "conversation_id": uuid4()}),
                patch.object(research_jobs, "get_conversation", return_value={"id": uuid4()}),
                patch.object(research_jobs, "get_validation_outcomes_for_job", return_value=[]),
            ):
                response = client.get(
                    f"/research-jobs/{uuid4()}/validation-outcomes",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            assert response.json() == []
        finally:
            client.app.dependency_overrides.clear()


class TestResearchJobRouteValidationOutcomes:
    """T3/S4: continuation dispatch carries validation_outcomes; first runs omit it."""

    def _stub_data_agent(self, client, mock_db_pool):
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()
        client.app.state.data_agent_client.submit_research_execution.side_effect = (
            lambda payload, idempotency_key: httpx.Response(
                202, json={"contract_version": "1.0", "execution_id": payload["execution_id"],
                           "job_id": payload["job_id"], "attempt_id": payload["attempt_id"], "state": "accepted"},
            )
        )

    def test_continuation_dispatch_includes_validation_outcomes(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.services import research_job_service

        conversation_id = uuid4()
        prev_id = uuid4()
        job_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        self._stub_data_agent(client, mock_db_pool)
        outcomes = [
            {"marketplace": "Gumroad", "title_stem": "guia de finanzas personales",
             "outcome_sales": 12, "outcome_revenue": 299.9, "recorded_at": "2026-01-15T12:00:00Z"},
            {"marketplace": "Hotmart", "title_stem": "curso de inversion",
             "outcome_sales": None, "outcome_revenue": None, "recorded_at": None},
        ]

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "get_research_job_by_id",
                    return_value={"id": prev_id, "conversation_id": conversation_id}),
                patch.object(research_job_service, "get_research_job_result",
                    return_value={"job": {"id": prev_id}, "result": {"report_jsonb": {
                        "executive_summary": "s", "findings": ["f"], "scores": [], "limitations": [], "evidence_count": 1}}}),
                patch.object(research_job_service, "get_recent_conversation_decisions", return_value=[]),
                patch.object(research_job_service, "get_recent_validation_outcomes", return_value=outcomes) as mock_outcomes,
                patch.object(research_job_service, "create_research_job", return_value={
                    "id": job_id, "conversation_id": conversation_id, "request_json": {"market": "fintech"},
                    "status": "submitted", "current_version": None, "created_at": datetime.now(), "updated_at": datetime.now()}),
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}),
                patch.object(research_job_service, "record_initial_agent_dispatch",
                    return_value={"attempt_status": "running", "job_status": "researching"}),
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(conversation_id), "market": "fintech",
                          "target_segment": "urban users", "objective": "Identify adoption barriers",
                          "geography": "Argentina", "language": "es", "max_results_per_query": 5,
                          "previous_job_id": str(prev_id)},
                )

            assert response.status_code == 201, response.text
            mock_outcomes.assert_called_once_with(pool=mock_db_pool, conversation_id=conversation_id)
            payload = client.app.state.data_agent_client.submit_research_execution.call_args.args[0]
            assert payload.get("validation_outcomes") == outcomes
        finally:
            client.app.dependency_overrides.clear()

    def test_first_run_dispatch_omits_validation_outcomes(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.services import research_job_service

        conversation_id = uuid4()
        job_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        self._stub_data_agent(client, mock_db_pool)

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "create_research_job", return_value={
                    "id": job_id, "conversation_id": conversation_id, "request_json": {"market": "fintech"},
                    "status": "submitted", "current_version": None, "created_at": datetime.now(), "updated_at": datetime.now()}),
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}),
                patch.object(research_job_service, "record_initial_agent_dispatch",
                    return_value={"attempt_status": "running", "job_status": "researching"}),
                patch.object(research_job_service, "get_recent_conversation_decisions") as mock_decisions,
                patch.object(research_job_service, "get_recent_validation_outcomes") as mock_outcomes,
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(conversation_id), "market": "fintech",
                          "target_segment": "urban users", "objective": "Identify adoption barriers",
                          "geography": "Argentina", "language": "es", "max_results_per_query": 5},
                )

            assert response.status_code == 201, response.text
            mock_decisions.assert_not_called()
            mock_outcomes.assert_not_called()
            payload = client.app.state.data_agent_client.submit_research_execution.call_args.args[0]
            assert "validation_outcomes" not in payload
        finally:
            client.app.dependency_overrides.clear()

    def test_validation_outcomes_read_failure_omits_field_and_keeps_dispatch(self, client, mock_db_pool, mock_current_user):
        """Best-effort (mirror prior_decisions): a read failure is logged and
        the field omitted, while the dispatch still proceeds."""
        from app.api import dependencies
        from app.services import research_job_service

        conversation_id = uuid4()
        prev_id = uuid4()
        job_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        self._stub_data_agent(client, mock_db_pool)

        try:
            with (
                patch.object(research_job_service, "get_conversation", return_value={"id": conversation_id}),
                patch.object(research_job_service, "get_research_job_by_id",
                    return_value={"id": prev_id, "conversation_id": conversation_id}),
                patch.object(research_job_service, "get_research_job_result",
                    return_value={"job": {"id": prev_id}, "result": {"report_jsonb": {
                        "executive_summary": "s", "findings": ["f"], "scores": [], "limitations": [], "evidence_count": 1}}}),
                patch.object(research_job_service, "get_recent_conversation_decisions", return_value=[]),
                patch.object(research_job_service, "get_recent_validation_outcomes",
                    side_effect=RuntimeError("database unavailable")),
                patch.object(research_job_service, "create_research_job", return_value={
                    "id": job_id, "conversation_id": conversation_id, "request_json": {"market": "fintech"},
                    "status": "submitted", "current_version": None, "created_at": datetime.now(), "updated_at": datetime.now()}),
                patch.object(research_job_service, "create_research_job_attempt", return_value={"status": "prepared"}),
                patch.object(research_job_service, "record_initial_agent_dispatch",
                    return_value={"attempt_status": "running", "job_status": "researching"}),
            ):
                response = client.post(
                    "/research-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(conversation_id), "market": "fintech",
                          "target_segment": "urban users", "objective": "Identify adoption barriers",
                          "geography": "Argentina", "language": "es", "max_results_per_query": 5,
                          "previous_job_id": str(prev_id)},
                )

            assert response.status_code == 201, response.text
            payload = client.app.state.data_agent_client.submit_research_execution.call_args.args[0]
            assert "validation_outcomes" not in payload
        finally:
            client.app.dependency_overrides.clear()


class TestComplementResearchJobRoute:
    """T2 (S1): POST /research-jobs/{job_id}/complement (CAS + user material)."""

    MATERIAL = "Notas pegadas por el usuario sobre demanda real del mercado."

    def _job(self, status="needs_clarification"):
        return {
            "id": uuid4(),
            "conversation_id": uuid4(),
            "request_json": {"market": "fintech", "target_segment": "urban"},
            "status": status,
            "current_version": 1,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }

    def test_complement_denies_without_credentials(self, client):
        response = client.post(f"/research-jobs/{uuid4()}/complement")
        assert response.status_code == 401

    def test_complement_404_when_job_missing(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            with patch.object(research_jobs, "get_research_job_by_id", return_value=None):
                response = client.post(
                    f"/research-jobs/{uuid4()}/complement",
                    json={"material": self.MATERIAL, "current_status": "needs_clarification"},
                    headers={"Authorization": "Bearer any_token"},
                )
            assert response.status_code == 404
        finally:
            client.app.dependency_overrides.clear()

    def test_complement_404_when_conversation_not_owned(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs

        job = self._job()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value=None),
            ):
                response = client.post(
                    f"/research-jobs/{job['id']}/complement",
                    json={"material": self.MATERIAL, "current_status": "needs_clarification"},
                    headers={"Authorization": "Bearer any_token"},
                )
            assert response.status_code == 404
        finally:
            client.app.dependency_overrides.clear()

    def test_complement_409_on_business_rule(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs
        from app.core.exceptions import BusinessRuleError

        job = self._job()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"]}),
                patch.object(
                    research_jobs.research_job_service,
                    "dispatch_complement_research",
                    side_effect=BusinessRuleError("no se puede complementar"),
                ),
            ):
                response = client.post(
                    f"/research-jobs/{job['id']}/complement",
                    json={"material": self.MATERIAL, "current_status": "needs_clarification"},
                    headers={"Authorization": "Bearer any_token"},
                )
            assert response.status_code == 409
        finally:
            client.app.dependency_overrides.clear()

    def test_complement_422_on_empty_material(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies

        job = self._job()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            response = client.post(
                f"/research-jobs/{job['id']}/complement",
                json={"material": "", "current_status": "needs_clarification"},
                headers={"Authorization": "Bearer any_token"},
            )
            assert response.status_code == 422
        finally:
            client.app.dependency_overrides.clear()

    def test_complement_422_on_invalid_current_status(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies

        job = self._job()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            response = client.post(
                f"/research-jobs/{job['id']}/complement",
                json={"material": self.MATERIAL, "current_status": "estado_inventado"},
                headers={"Authorization": "Bearer any_token"},
            )
            assert response.status_code == 422
        finally:
            client.app.dependency_overrides.clear()

    def test_complement_200_dispatches_and_returns_researching(self, client, mock_db_pool, mock_current_user):
        from app.api import dependencies
        from app.api.routes import research_jobs

        job = self._job()
        researching = {**job, "status": "researching"}
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        try:
            with (
                patch.object(research_jobs, "get_research_job_by_id", return_value=job),
                patch.object(research_jobs, "get_conversation", return_value={"id": job["conversation_id"]}),
                patch.object(
                    research_jobs.research_job_service,
                    "dispatch_complement_research",
                    return_value=researching,
                ) as mock_dispatch,
            ):
                response = client.post(
                    f"/research-jobs/{job['id']}/complement",
                    json={"material": self.MATERIAL, "current_status": "needs_clarification"},
                    headers={"Authorization": "Bearer any_token"},
                )
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "researching"
            kwargs = mock_dispatch.call_args.kwargs
            assert kwargs["material"] == self.MATERIAL
            assert kwargs["current_status"] == "needs_clarification"
            assert kwargs["job_id"] == job["id"]
            assert kwargs["user_id"] == mock_current_user["id"]
        finally:
            client.app.dependency_overrides.clear()
