"""Tests for ExecutorJob routes - mirror of test_research_job_routes.py.

Test strategy:
- Use single FastAPI app fixture without lifespan execution
- Inject minimal jwt module via patch.dict(sys.modules, ...) only during import time
- Use dependency_overrides for authenticated-owner cases, real auth for missing/invalid tokens
- Cover: 401 no credentials / invalid token, 422 brief validation, 404 ownership,
  503 agent unconfigured, 201 creation with id -> job_id mapping, list by
  conversation, status retrieval with lazy sync, and gate-2 decisions (CAS
  transition + decision persistence).
"""

import sys
from types import ModuleType
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from pydantic import ValidationError


EXECUTOR_BRIEF = {
    "concept": {"title_stem": "Recetario food trucks"},
    "mvp_scope": {"format": "pdf", "first_version": "25 recetas"},
}


def _job_row(job_id, conversation_id, status, version=None):
    now = datetime.now(timezone.utc)
    return {
        "id": job_id,
        "conversation_id": conversation_id,
        "request_json": {"executor_brief": EXECUTOR_BRIEF},
        "status": status,
        "current_version": version,
        "created_at": now,
        "updated_at": now,
    }


def _attempt_row(job_id, status="succeeded"):
    now = datetime.now(timezone.utc)
    return {
        "id": uuid4(),
        "job_id": job_id,
        "attempt_no": 1,
        "agent_execution_id": str(uuid4()),
        "request_digest": "d" * 64,
        "status": status,
        "created_at": now,
        "updated_at": now,
        "started_at": now,
        "ended_at": now,
        "error_message": None,
    }


def _artifact_row(job_id, version=1):
    now = datetime.now(timezone.utc)
    return {
        "id": uuid4(),
        "job_id": job_id,
        "attempt_id": uuid4(),
        "version": version,
        "schema_version": "1.0",
        "report_status": "completed",
        "product_jsonb": {"spec": {"title": "Recetario food trucks"}},
        "content_digest": "a" * 64,
        "created_at": now,
    }


def _decision_row(job_id, artifact_id, decision="approved"):
    now = datetime.now(timezone.utc)
    return {
        "id": uuid4(),
        "job_id": job_id,
        "artifact_version_id": artifact_id,
        "decision": decision,
        "actor_user_id": uuid4(),
        "content_digest": "a" * 64,
        "idempotency_key": uuid4(),
        "comment": None,
        "created_at": now,
    }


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

    patcher = patch.dict(sys.modules, {"jwt": jwt_module, "jwt.exceptions": jwt_module.exceptions})
    patcher.start()

    from app.api.routes import executor_jobs
    from app.schemas.executor_job import ExecutorDecisionSubmitRequest

    app = FastAPI()
    app.state.db_pool = MagicMock()

    app.include_router(executor_jobs.router)

    yield app, executor_jobs, ExecutorDecisionSubmitRequest

    patcher.stop()


@pytest.fixture
def client(import_with_jwt):
    """Test client using real app from import, no lifespan execution."""
    app, _, _, = import_with_jwt
    return TestClient(app)


@pytest.fixture
def mock_current_user():
    """Mock authenticated user for dependency overrides."""
    return {"id": uuid4(), "email": "test@example.com", "created_at": datetime.now()}


@pytest.fixture
def mock_db_pool():
    """Mock database connection pool."""
    return MagicMock()


class TestExecutorJobRouteAuth:
    """Test authentication requirements (no credentials, invalid token)."""

    def test_executor_jobs_route_denies_without_credentials_httpbearer(self, client):
        """RED: HTTPBearer denies requests without Authorization header (401)."""
        response = client.post(
            "/executor-jobs",
            json={"conversation_id": str(uuid4()), "executor_brief": EXECUTOR_BRIEF},
        )

        assert response.status_code == 401, f"Expected 401, got {response.status_code}: {response.json()}"
        detail = str(response.json().get("detail", ""))
        assert "Bearer" in detail or "WWW-Authenticate" in detail or "Not authenticated" in detail

    def test_executor_jobs_route_401_invalid_token_via_real_get_current_user(self, client):
        """GREEN: Invalid token triggers jwt.exceptions.InvalidTokenError via get_current_user."""
        response = client.post(
            "/executor-jobs",
            headers={"Authorization": "Bearer invalid_token"},
            json={"conversation_id": str(uuid4()), "executor_brief": EXECUTOR_BRIEF},
        )

        assert response.status_code == 401, f"Expected 401 for invalid token, got {response.status_code}: {response.json()}"
        detail = str(response.json().get("detail", ""))
        assert "Token inválido" in detail or "Bearer" in detail


class TestExecutorJobRouteSchemaValidation:
    """Test request schema validation (executor_brief must be a non-empty object)."""

    def test_empty_executor_brief_returns_422(self, client, mock_db_pool, mock_current_user):
        """GREEN: executor_brief cannot be an empty object."""
        from app.api import dependencies

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            response = client.post(
                "/executor-jobs",
                headers={"Authorization": "Bearer any_token"},
                json={"conversation_id": str(uuid4()), "executor_brief": {}},
            )
            assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.json()}"
        finally:
            client.app.dependency_overrides.clear()

        from app.schemas.executor_job import ExecutorJobInitialCreateRequest
        with pytest.raises(ValidationError):
            ExecutorJobInitialCreateRequest(conversation_id=uuid4(), executor_brief={})

    def test_missing_executor_brief_returns_422(self, client, mock_db_pool, mock_current_user):
        """GREEN: executor_brief is required."""
        from app.api import dependencies

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            response = client.post(
                "/executor-jobs",
                headers={"Authorization": "Bearer any_token"},
                json={"conversation_id": str(uuid4())},
            )
            assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.json()}"
        finally:
            client.app.dependency_overrides.clear()


class TestExecutorJobCreation:
    """Test POST creation: ownership 404, unconfigured agent 503, success 201."""

    def test_owner_creation_returns_201_with_job_id_mapping(
        self, client, mock_db_pool, mock_current_user
    ):
        """Valid request dispatches via the service and returns the mapped job."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        conversation_id = uuid4()
        job_id = uuid4()
        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()

        try:
            with patch.object(
                executor_jobs,
                "create_executor_job_from_initial_request",
                return_value=_job_row(job_id, conversation_id, "executing"),
            ) as mock_create:
                response = client.post(
                    "/executor-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(conversation_id), "executor_brief": EXECUTOR_BRIEF},
                )

            assert response.status_code == 201, f"Expected 201, got {response.status_code}: {response.json()}"
            data = response.json()
            assert data["job_id"] == str(job_id)
            assert data["status"] == "executing"
            assert data["conversation_id"] == str(conversation_id)

            mock_create.assert_called_once()
            kwargs = mock_create.call_args.kwargs
            assert kwargs["db_pool"] is mock_db_pool
            assert kwargs["data_agent_client"] is client.app.state.data_agent_client
            assert kwargs["conversation_id"] == conversation_id
            assert kwargs["user_id"] == mock_current_user["id"]
            assert kwargs["executor_brief"] == EXECUTOR_BRIEF
        finally:
            client.app.dependency_overrides.clear()

    def test_missing_conversation_returns_404_resource_not_found(
        self, client, mock_db_pool, mock_current_user
    ):
        """Service raises ResourceNotFoundError (conversation missing/non-owned) -> 404."""
        from app.api import dependencies
        from app.api.routes import executor_jobs
        from app.core.exceptions import ResourceNotFoundError

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()

        try:
            with patch.object(
                executor_jobs,
                "create_executor_job_from_initial_request",
                side_effect=ResourceNotFoundError("No se encontró la conversación o no pertenece al usuario."),
            ):
                response = client.post(
                    "/executor-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(uuid4()), "executor_brief": EXECUTOR_BRIEF},
                )

            assert response.status_code == 404, f"Expected 404, got {response.status_code}: {response.json()}"
            assert response.json()["detail"]["error"] == "resource_not_found"
        finally:
            client.app.dependency_overrides.clear()

    def test_unconfigured_agent_returns_503_data_agent_unconfigured(
        self, client, mock_db_pool, mock_current_user
    ):
        """Service raises DataAgentConfigurationError -> 503 data_agent_unconfigured."""
        from app.api import dependencies
        from app.api.routes import executor_jobs
        from app.services.data_agent_client import DataAgentConfigurationError

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()

        try:
            with patch.object(
                executor_jobs,
                "create_executor_job_from_initial_request",
                side_effect=DataAgentConfigurationError("Data Agent client is not initialized."),
            ):
                response = client.post(
                    "/executor-jobs",
                    headers={"Authorization": "Bearer any_token"},
                    json={"conversation_id": str(uuid4()), "executor_brief": EXECUTOR_BRIEF},
                )

            assert response.status_code == 503, f"Expected 503, got {response.status_code}: {response.json()}"
            assert response.json()["detail"]["error"] == "data_agent_unconfigured"
        finally:
            client.app.dependency_overrides.clear()


class TestExecutorJobList:
    """Test listing ExecutorJob summaries scoped to an owned conversation."""

    def test_owner_lists_executor_jobs_newest_first(self, client, mock_db_pool, mock_current_user):
        """Owner gets 200 with job summaries mapped id -> job_id, newest first."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_rows = [
            _job_row(uuid4(), conversation_id, "executing"),
            _job_row(uuid4(), conversation_id, "review_required", version=1),
        ]

        try:
            with (
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}) as mock_gc,
                patch.object(executor_jobs, "get_executor_jobs_by_conversation_id", return_value=job_rows) as mock_list,
            ):
                response = client.get(
                    f"/executor-jobs?conversation_id={conversation_id}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            body = response.json()
            assert isinstance(body, list)
            assert len(body) == 2
            assert body[0]["job_id"] == str(job_rows[0]["id"])
            assert body[0]["status"] == "executing"
            assert body[1]["job_id"] == str(job_rows[1]["id"])
            mock_gc.assert_called_once()
            assert mock_gc.call_args.kwargs.get("user_id") == mock_current_user["id"]
            mock_list.assert_called_once_with(mock_db_pool, conversation_id)
        finally:
            client.app.dependency_overrides.clear()

    def test_list_returns_404_for_non_owned_conversation(self, client, mock_db_pool, mock_current_user):
        """Non-owned or missing conversation -> 404 and the repository is not queried."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(executor_jobs, "get_conversation", return_value=None) as mock_gc,
                patch.object(executor_jobs, "get_executor_jobs_by_conversation_id") as mock_list,
            ):
                response = client.get(
                    f"/executor-jobs?conversation_id={uuid4()}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_gc.assert_called_once()
            mock_list.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_list_returns_empty_for_conversation_without_executor_jobs(
        self, client, mock_db_pool, mock_current_user
    ):
        """Owned conversation with no executor jobs -> 200 with an empty list."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}),
                patch.object(executor_jobs, "get_executor_jobs_by_conversation_id", return_value=[]),
            ):
                response = client.get(
                    f"/executor-jobs?conversation_id={uuid4()}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            assert response.json() == []
        finally:
            client.app.dependency_overrides.clear()


class TestExecutorJobStatus:
    """Test GET /{job_id}: owner-scoped state with attempts, result and lazy sync."""

    def test_owner_retrieves_status_with_attempts_and_result(
        self, client, mock_db_pool, mock_current_user
    ):
        """Owner gets 200 with attempts mapped, result artifact mapped, and lazy sync invoked."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        data_agent_client = MagicMock()
        client.app.state.data_agent_client = data_agent_client

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = _job_row(job_id, conversation_id, "review_required", version=1)
        attempt = _attempt_row(job_id)
        artifact = _artifact_row(job_id, version=1)

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", side_effect=[job_row, job_row]),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "sync_executor_job_with_agent") as mock_sync,
                patch.object(executor_jobs, "get_executor_job_attempts_for_job", return_value=[attempt]),
                patch.object(executor_jobs, "get_executor_artifact_version", return_value=artifact) as mock_artifact,
            ):
                response = client.get(
                    f"/executor-jobs/{job_id}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            body = response.json()
            assert body["job_id"] == str(job_id)
            assert body["status"] == "review_required"
            assert body["current_version"] == 1
            assert len(body["attempts"]) == 1
            assert body["attempts"][0]["attempt_id"] == str(attempt["id"])
            assert body["attempts"][0]["agent_execution_id"] == attempt["agent_execution_id"]
            assert body["result"]["artifact_id"] == str(artifact["id"])
            assert body["result"]["product_jsonb"] == artifact["product_jsonb"]

            mock_sync.assert_called_once_with(mock_db_pool, data_agent_client, job_id)
            mock_artifact.assert_called_once_with(mock_db_pool, job_id, 1)
        finally:
            client.app.dependency_overrides.clear()

    def test_status_returns_404_for_missing_job(self, client, mock_db_pool, mock_current_user):
        """Unknown job -> 404 and no sync/assembly happens."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=None),
                patch.object(executor_jobs, "sync_executor_job_with_agent") as mock_sync,
            ):
                response = client.get(
                    f"/executor-jobs/{uuid4()}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_sync.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_status_returns_404_for_non_owned_conversation(self, client, mock_db_pool, mock_current_user):
        """Job whose conversation is not owned -> 404 and no sync happens."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()

        job_id = uuid4()
        job_row = _job_row(job_id, uuid4(), "executing")

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_row),
                patch.object(executor_jobs, "get_conversation", return_value=None),
                patch.object(executor_jobs, "sync_executor_job_with_agent") as mock_sync,
            ):
                response = client.get(
                    f"/executor-jobs/{job_id}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_sync.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_lazy_sync_failure_still_serves_persisted_state(
        self, client, mock_db_pool, mock_current_user
    ):
        """A failing lazy sync must not break retrieval; persisted state is served."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = MagicMock()

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = _job_row(job_id, conversation_id, "executing")

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", side_effect=[job_row, job_row]),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "sync_executor_job_with_agent", side_effect=RuntimeError("agent down")),
                patch.object(executor_jobs, "get_executor_job_attempts_for_job", return_value=[]),
                patch.object(executor_jobs, "get_executor_artifact_version") as mock_artifact,
            ):
                response = client.get(
                    f"/executor-jobs/{job_id}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            body = response.json()
            assert body["status"] == "executing"
            assert body["result"] is None
            mock_artifact.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_status_without_agent_client_skips_sync(
        self, client, mock_db_pool, mock_current_user
    ):
        """No Data Agent client configured -> retrieval still works, sync is skipped."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool
        client.app.state.data_agent_client = None

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = _job_row(job_id, conversation_id, "executing")

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", side_effect=[job_row, job_row]),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "sync_executor_job_with_agent") as mock_sync,
                patch.object(executor_jobs, "get_executor_job_attempts_for_job", return_value=[]),
            ):
                response = client.get(
                    f"/executor-jobs/{job_id}",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            mock_sync.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()


class TestExecutorDecisionPost:
    """Gate 2: POST /{job_id}/decisions transitions the job (CAS) and persists the decision."""

    def test_owner_approves_review_required_job(self, client, mock_db_pool, mock_current_user):
        """Owner approves the current artifact -> 201 with CAS transition + decision row."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = _job_row(job_id, conversation_id, "review_required", version=1)
        artifact = _artifact_row(job_id, version=1)
        decision_row = _decision_row(job_id, artifact["id"], decision="approved")
        # The real repository stores the actor it was given: mirror that here.
        decision_row["actor_user_id"] = mock_current_user["id"]

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_review),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "get_executor_artifact_version", return_value=artifact),
                patch.object(executor_jobs, "update_executor_job_status", return_value=True) as mock_update,
                patch.object(executor_jobs, "create_executor_decision", return_value=decision_row) as mock_decision,
            ):
                response = client.post(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={
                        "artifact_version_id": str(artifact["id"]),
                        "decision": "approved",
                        "comment": "Listo, approve.",
                    },
                )

            assert response.status_code == 201, response.text
            body = response.json()
            assert body["decision_id"] == str(decision_row["id"])
            assert body["decision"] == "approved"
            assert body["actor_user_id"] == str(mock_current_user["id"])

            mock_update.assert_called_once_with(
                mock_db_pool, job_id, status="approved", current_status="review_required"
            )
            kwargs = mock_decision.call_args.kwargs
            assert kwargs["pool"] is mock_db_pool
            assert kwargs["job_id"] == job_id
            assert kwargs["artifact_version_id"] == artifact["id"]
            assert kwargs["decision"] == "approved"
            assert kwargs["actor_user_id"] == mock_current_user["id"]
            assert kwargs["content_digest"] == artifact["content_digest"]
            assert kwargs["comment"] == "Listo, approve."
            assert isinstance(kwargs["decision_id"], UUID)
            assert isinstance(kwargs["idempotency_key"], UUID)
        finally:
            client.app.dependency_overrides.clear()

    def test_owner_rejects_review_required_job(self, client, mock_db_pool, mock_current_user):
        """Owner rejects the current artifact -> 201 with rejected transition."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = _job_row(job_id, conversation_id, "review_required", version=1)
        artifact = _artifact_row(job_id, version=1)
        decision_row = _decision_row(job_id, artifact["id"], decision="rejected")

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_review),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "get_executor_artifact_version", return_value=artifact),
                patch.object(executor_jobs, "update_executor_job_status", return_value=True) as mock_update,
                patch.object(executor_jobs, "create_executor_decision", return_value=decision_row),
            ):
                response = client.post(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={"artifact_version_id": str(artifact["id"]), "decision": "rejected"},
                )

            assert response.status_code == 201, response.text
            assert response.json()["decision"] == "rejected"
            mock_update.assert_called_once_with(
                mock_db_pool, job_id, status="rejected", current_status="review_required"
            )
        finally:
            client.app.dependency_overrides.clear()

    def test_redeciding_already_approved_job_persists_decision(self, client, mock_db_pool, mock_current_user):
        """Re-deciding a job already in the decided state records the decision instead of 409.

        Regression: the CAS transition commits separately from the decision insert, so a job
        can end up 'approved' with no decision row. Decided states are terminal in the
        transition map, so re-running the transition would 409; the route must record the
        decision idempotently (the repository precheck accepts an already-decided job).
        """
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_approved = _job_row(job_id, conversation_id, "approved", version=1)
        artifact = _artifact_row(job_id, version=1)
        decision_row = _decision_row(job_id, artifact["id"], decision="approved")
        decision_row["actor_user_id"] = mock_current_user["id"]

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_approved),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "get_executor_artifact_version", return_value=artifact),
                patch.object(executor_jobs, "get_decision_for_version", return_value=None),
                patch.object(executor_jobs, "update_executor_job_status", side_effect=ValueError("transition not allowed")) as mock_update,
                patch.object(executor_jobs, "create_executor_decision", return_value=decision_row) as mock_decision,
            ):
                response = client.post(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={"artifact_version_id": str(artifact["id"]), "decision": "approved"},
                )

            assert response.status_code == 201, response.text
            assert response.json()["decision"] == "approved"
            assert response.json()["actor_user_id"] == str(mock_current_user["id"])
            mock_update.assert_not_called()
            mock_decision.assert_called_once()
        finally:
            client.app.dependency_overrides.clear()

    def test_redeciding_already_approved_job_returns_existing_decision(self, client, mock_db_pool, mock_current_user):
        """Re-deciding an already-decided job with a recorded decision returns it (no new insert)."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_approved = _job_row(job_id, conversation_id, "approved", version=1)
        artifact = _artifact_row(job_id, version=1)
        existing = _decision_row(job_id, artifact["id"], decision="approved")

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_approved),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "get_executor_artifact_version", return_value=artifact),
                patch.object(executor_jobs, "get_decision_for_version", return_value=existing),
                patch.object(executor_jobs, "update_executor_job_status", side_effect=ValueError("transition not allowed")) as mock_update,
                patch.object(executor_jobs, "create_executor_decision") as mock_decision,
            ):
                response = client.post(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={"artifact_version_id": str(artifact["id"]), "decision": "approved"},
                )

            assert response.status_code == 201, response.text
            assert response.json()["decision_id"] == str(existing["id"])
            mock_update.assert_not_called()
            mock_decision.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_404_for_missing_job(self, client, mock_db_pool, mock_current_user):
        """Unknown job -> 404 and nothing is transitioned or persisted."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=None),
                patch.object(executor_jobs, "update_executor_job_status") as mock_update,
                patch.object(executor_jobs, "create_executor_decision") as mock_decision,
            ):
                response = client.post(
                    f"/executor-jobs/{uuid4()}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={"artifact_version_id": str(uuid4()), "decision": "approved"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_update.assert_not_called()
            mock_decision.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_404_for_non_owned_job(self, client, mock_db_pool, mock_current_user):
        """Job whose conversation is not owned -> 404, no transition, no persistence."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        job_id = uuid4()
        job_review = _job_row(job_id, uuid4(), "review_required", version=1)

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_review),
                patch.object(executor_jobs, "get_conversation", return_value=None),
                patch.object(executor_jobs, "update_executor_job_status") as mock_update,
                patch.object(executor_jobs, "create_executor_decision") as mock_decision,
            ):
                response = client.post(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={"artifact_version_id": str(uuid4()), "decision": "approved"},
                )

            assert response.status_code == 404, response.text
            mock_update.assert_not_called()
            mock_decision.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_409_when_job_has_no_artifact(self, client, mock_db_pool, mock_current_user):
        """Job without a finalized artifact (current_version NULL) -> 409 business_rule_violation."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = _job_row(job_id, conversation_id, "review_required", version=None)

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_row),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "update_executor_job_status") as mock_update,
            ):
                response = client.post(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={"artifact_version_id": str(uuid4()), "decision": "approved"},
                )

            assert response.status_code == 409, response.text
            assert response.json()["detail"]["error"] == "business_rule_violation"
            mock_update.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_409_for_stale_artifact_version(self, client, mock_db_pool, mock_current_user):
        """artifact_version_id not matching the job's current artifact -> 409, no transition."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = _job_row(job_id, conversation_id, "review_required", version=1)
        artifact = _artifact_row(job_id, version=1)

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_review),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "get_executor_artifact_version", return_value=artifact),
                patch.object(executor_jobs, "update_executor_job_status") as mock_update,
                patch.object(executor_jobs, "create_executor_decision") as mock_decision,
            ):
                response = client.post(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={"artifact_version_id": str(uuid4()), "decision": "approved"},
                )

            assert response.status_code == 409, response.text
            assert response.json()["detail"]["error"] == "business_rule_violation"
            mock_update.assert_not_called()
            mock_decision.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_returns_409_for_invalid_transition(self, client, mock_db_pool, mock_current_user):
        """Repository raises ValueError on a disallowed transition -> 409, not 500."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = _job_row(job_id, conversation_id, "executing", version=1)
        artifact = _artifact_row(job_id, version=1)

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_row),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "get_executor_artifact_version", return_value=artifact),
                patch.object(
                    executor_jobs,
                    "update_executor_job_status",
                    side_effect=ValueError("Invalid job status transition from 'executing' to 'approved'."),
                ),
            ):
                response = client.post(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={"artifact_version_id": str(artifact["id"]), "decision": "approved"},
                )

            assert response.status_code == 409, response.text
            assert response.json()["detail"]["error"] == "business_rule_violation"
        finally:
            client.app.dependency_overrides.clear()

    def test_decision_persistence_failure_returns_500(self, client, mock_db_pool, mock_current_user):
        """Trade-off: the CAS transition is committed first; if the decision row
        cannot be persisted the endpoint reports 500 (the client can retry safely:
        the transition is idempotent and the repository allows re-deciding)."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_review = _job_row(job_id, conversation_id, "review_required", version=1)
        artifact = _artifact_row(job_id, version=1)

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_review),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "get_executor_artifact_version", return_value=artifact),
                patch.object(executor_jobs, "update_executor_job_status", return_value=True) as mock_update,
                patch.object(executor_jobs, "create_executor_decision", side_effect=RuntimeError("db down")),
            ):
                response = client.post(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                    json={"artifact_version_id": str(artifact["id"]), "decision": "approved"},
                )

            assert response.status_code == 500, response.text
            assert response.json()["detail"]["error"] == "internal_error"
            mock_update.assert_called_once()
        finally:
            client.app.dependency_overrides.clear()


class TestExecutorDecisionGet:
    """Test GET /{job_id}/decisions: owner-scoped decision listing."""

    def test_owner_lists_decisions_newest_first(self, client, mock_db_pool, mock_current_user):
        """Owner gets 200 with decisions mapped id -> decision_id."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = _job_row(job_id, conversation_id, "review_required", version=1)
        artifact = _artifact_row(job_id, version=1)
        decisions = [
            _decision_row(job_id, artifact["id"], decision="approved"),
            _decision_row(job_id, artifact["id"], decision="rejected"),
        ]

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_row),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(
                    executor_jobs,
                    "get_executor_decisions_for_job",
                    return_value=decisions,
                ) as mock_decisions,
            ):
                response = client.get(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            body = response.json()
            assert isinstance(body, list)
            assert len(body) == 2
            assert body[0]["decision_id"] == str(decisions[0]["id"])
            assert body[0]["decision"] == "approved"
            assert body[1]["decision"] == "rejected"
            mock_decisions.assert_called_once_with(mock_db_pool, job_id)
        finally:
            client.app.dependency_overrides.clear()

    def test_decisions_returns_404_for_non_owned_job(self, client, mock_db_pool, mock_current_user):
        """Job whose conversation is not owned -> 404, repository not queried."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        job_id = uuid4()
        job_row = _job_row(job_id, uuid4(), "review_required", version=1)

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_row),
                patch.object(executor_jobs, "get_conversation", return_value=None),
                patch.object(executor_jobs, "get_executor_decisions_for_job") as mock_decisions,
            ):
                response = client.get(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_decisions.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_decisions_returns_empty_for_job_without_decisions(
        self, client, mock_db_pool, mock_current_user
    ):
        """Job without decisions -> 200 with an empty list."""
        from app.api import dependencies
        from app.api.routes import executor_jobs

        client.app.dependency_overrides[dependencies.get_current_user] = lambda: mock_current_user
        client.app.state.db_pool = mock_db_pool

        conversation_id = uuid4()
        job_id = uuid4()
        job_row = _job_row(job_id, conversation_id, "executing")

        try:
            with (
                patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_row),
                patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}),
                patch.object(executor_jobs, "get_executor_decisions_for_job", return_value=[]),
            ):
                response = client.get(
                    f"/executor-jobs/{job_id}/decisions",
                    headers={"Authorization": "Bearer any_token"},
                )

            assert response.status_code == 200, response.text
            assert response.json() == []
        finally:
            client.app.dependency_overrides.clear()