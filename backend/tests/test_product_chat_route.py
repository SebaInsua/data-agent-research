"""Tests for POST /executor-jobs/{job_id}/product-chat (T5 + T6, specs S3/S4/D2/D3).

Mirrors test_executor_job_routes.py: single FastAPI app without lifespan, jwt stub
injected via patch.dict at import time, dependency_overrides for authenticated-owner
cases, MagicMock pool, patched repository/service functions.

Covers: 401 (no creds / invalid token), 400 (invalid body: missing, non-string,
blank, over cap), 404 (job missing / not owned), 409 (job without an artifact),
reply-only path (changed=false), change path (new version row inserted,
changed=true, version incremented, job pointer advanced, job status untouched),
fenced JSON present but invalid (changed=false, honest reply, NO new row),
fenced JSON present but wrong shape (changed=false, honest reply, NO new row),
too-large artifact (changed=false, honest reply, NO new row), graph failure (500),
and the product route rendering the LATEST artifact version (freshness).
"""

import json
import sys
from types import ModuleType
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _job_row(job_id, conversation_id, status="approved", version=1):
    now = datetime.now(timezone.utc)
    return {
        "id": job_id,
        "conversation_id": conversation_id,
        "request_json": {},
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


def _artifact_row(job_id, version=1, title="Recetario food trucks"):
    now = datetime.now(timezone.utc)
    return {
        "id": uuid4(),
        "job_id": job_id,
        "attempt_id": uuid4(),
        "version": version,
        "schema_version": "1.0",
        "report_status": "completed",
        "product_jsonb": {
            "spec": {"title": title, "format": "pdf", "first_version": "10 recetas"},
            "content": [{"title": "Bienvenida", "body": "## R-01. Huevos\n\ncuerpo rico"}],
            "metadata": {"generated_sections": 1},
            "provenance": {"spec": "derived", "content": "generated"},
            "warnings": [],
            "errors": [],
        },
        "content_digest": "a" * 64,
        "created_at": now,
    }


def _valid_revised_product(old_product):
    """A complete, shape-valid revised artifact derived from the old one."""
    revised = json.loads(json.dumps(old_product))
    revised["spec"] = dict(revised["spec"])
    revised["spec"]["title"] = "Recetario food trucks v2"
    revised["warnings"] = []
    revised["errors"] = []
    return revised


@pytest.fixture(scope="session")
def jwt_stub():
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

    jwt_module = ModuleType("jwt")
    jwt_module.decode = JwtStub.decode
    jwt_module.encode = JwtStub.encode
    jwt_module.exceptions = ModuleType("jwt.exceptions")
    jwt_module.exceptions.InvalidTokenError = InvalidTokenError
    return jwt_module


@pytest.fixture(scope="session", autouse=True)
def import_with_jwt(jwt_stub):
    patcher = patch.dict(sys.modules, {"jwt": jwt_stub, "jwt.exceptions": jwt_stub.exceptions})
    patcher.start()
    from app.api.routes import executor_jobs
    from app.services import product_chat_service

    app = FastAPI()
    app.state.db_pool = MagicMock()
    app.include_router(executor_jobs.router)
    yield app, executor_jobs, product_chat_service
    patcher.stop()


@pytest.fixture
def client(import_with_jwt):
    app, _, _ = import_with_jwt
    return TestClient(app)


@pytest.fixture
def mock_current_user():
    return {"id": uuid4(), "email": "test@example.com", "created_at": datetime.now(timezone.utc)}


@pytest.fixture
def mock_db_pool():
    return MagicMock()


def _override_user(client, user):
    from app.api import dependencies

    client.app.dependency_overrides[dependencies.get_current_user] = lambda: user


def _graph_reply(text):
    """A MagicMock graph whose invoke returns {'response': text}."""
    graph = MagicMock()
    graph.invoke.return_value = {"response": text}
    return graph


def _post_product_chat(client, job_id, message):
    return client.post(
        f"/executor-jobs/{job_id}/product-chat",
        headers={"Authorization": "Bearer any_token"},
        json={"message": message},
    )


class TestProductChatRouteAuth:
    def test_denies_without_credentials(self, client):
        response = client.post(f"/executor-jobs/{uuid4()}/product-chat", json={"message": "hola"})
        assert response.status_code == 401

    def test_denies_invalid_token(self, client):
        response = client.post(
            f"/executor-jobs/{uuid4()}/product-chat",
            headers={"Authorization": "Bearer invalid_token"},
            json={"message": "hola"},
        )
        assert response.status_code == 401


class TestProductChatBodyValidation:
    """400 for invalid bodies: missing message, non-string, blank, over the cap."""

    def test_missing_message_returns_400(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4())), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)) as mock_latest:
                response = client.post(
                    f"/executor-jobs/{job_id}/product-chat",
                    headers={"Authorization": "Bearer any_token"},
                    json={},
                )
            assert response.status_code == 400, response.text
            assert response.json()["detail"]["error"] == "invalid_request"
            mock_latest.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_non_string_message_returns_400(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4())), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)):
                response = client.post(
                    f"/executor-jobs/{job_id}/product-chat",
                    headers={"Authorization": "Bearer any_token"},
                    json={"message": 123},
                )
            assert response.status_code == 400, response.text
        finally:
            client.app.dependency_overrides.clear()

    def test_blank_message_returns_400(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4())), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)):
                response = _post_product_chat(client, job_id, "   \n\t ")
            assert response.status_code == 400, response.text
        finally:
            client.app.dependency_overrides.clear()

    def test_over_cap_message_returns_400(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4())), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)):
                response = _post_product_chat(client, job_id, "x" * 4001)
            assert response.status_code == 400, response.text
        finally:
            client.app.dependency_overrides.clear()

    def test_message_at_cap_is_accepted(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        """Boundary: exactly 4000 chars is valid (not over the cap)."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        graph = _graph_reply("Todo bien.")
        client.app.state.graph = graph
        job_id = uuid4()
        conversation_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=_artifact_row(job_id)), \
                 patch.object(product_chat_service, "get_latest_executor_job_attempt", return_value=_attempt_row(job_id)), \
                 patch.object(product_chat_service, "create_executor_artifact_version", return_value=None) as mock_insert, \
                 patch.object(product_chat_service, "update_executor_job_current_version", return_value=True):
                response = _post_product_chat(client, job_id, "x" * 4000)
            assert response.status_code == 200, response.text
            assert response.json()["changed"] is False
        finally:
            client.app.dependency_overrides.clear()


class TestProductChatOwnership:
    def test_unknown_job_returns_404(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=None), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version") as mock_latest:
                response = _post_product_chat(client, uuid4(), "hola")
            assert response.status_code == 404, response.text
            assert response.json()["detail"]["error"] == "resource_not_found"
            mock_latest.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_non_owned_job_returns_404(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4())), \
                 patch.object(executor_jobs, "get_conversation", return_value=None), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version") as mock_latest:
                response = _post_product_chat(client, job_id, "hola")
            assert response.status_code == 404, response.text
            mock_latest.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()


class TestProductChatBusinessRules:
    def test_job_without_artifact_returns_409(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        graph = _graph_reply("no debería usarse")
        client.app.state.graph = graph
        job_id = uuid4()
        conversation_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=None)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=None):
                response = _post_product_chat(client, job_id, "hola")
            assert response.status_code == 409, response.text
            assert response.json()["detail"]["error"] == "business_rule_violation"
        finally:
            client.app.dependency_overrides.clear()

    def test_graph_failure_returns_500(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        graph = MagicMock()
        graph.invoke.side_effect = RuntimeError("model down")
        client.app.state.graph = graph
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id)
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "create_executor_artifact_version") as mock_insert:
                response = _post_product_chat(client, job_id, "hola")
            assert response.status_code == 500, response.text
            assert response.json()["detail"]["error"] == "internal_error"
            mock_insert.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()


class TestProductChatReplyOnly:
    """The model answers a question: changed=false, version unchanged, nothing stored."""

    def test_question_reply_is_changed_false_with_current_version(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        graph = _graph_reply("El producto tiene 10 recetas de comida mexicana.")
        client.app.state.graph = graph
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id, version=1)
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "create_executor_artifact_version") as mock_insert, \
                 patch.object(product_chat_service, "update_executor_job_current_version") as mock_pointer:
                response = _post_product_chat(client, job_id, "¿Cuántas recetas tiene?")
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["reply"] == "El producto tiene 10 recetas de comida mexicana."
            assert body["changed"] is False
            assert body["version"] == 1
            mock_insert.assert_not_called()
            mock_pointer.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_context_prompt_contains_artifact_summary_and_sections(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        """The graph receives a prompt with the artifact summary, section list,
        the change instructions, and the user's message."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        graph = _graph_reply("Claro, el título es Recetario food trucks.")
        client.app.state.graph = graph
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id, version=1)
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "create_executor_artifact_version") as mock_insert:
                response = _post_product_chat(client, job_id, "¿Cuál es el título?")
            assert response.status_code == 200, response.text

            mock_insert.assert_not_called()
            assert graph.invoke.called
            config = graph.invoke.call_args.kwargs.get("config") or graph.invoke.call_args.args[1]
            messages = graph.invoke.call_args.args[0]["messages"]
            assert len(messages) == 1
            content = messages[0].content
            assert "Recetario food trucks" in content
            assert "Bienvenida" in content
            assert "¿Cuál es el título?" in content
            # Change instructions are present.
            assert "```json" in content
        finally:
            client.app.dependency_overrides.clear()


class TestProductChatChangePipeline:
    """T6: fenced JSON block -> validated -> new artifact version row."""

    def test_valid_change_inserts_new_version_and_advances_pointer(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id, version=1)
        revised = _valid_revised_product(artifact["product_jsonb"])
        reply_text = "Aquí está el producto actualizado:\n```json\n" + json.dumps(revised) + "\n```\nListo."
        graph = _graph_reply(reply_text)
        client.app.state.graph = graph

        job_row = _job_row(job_id, conversation_id, status="approved", version=1)
        attempt = _attempt_row(job_id)

        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_row), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "get_latest_executor_job_attempt", return_value=attempt) as mock_attempt, \
                 patch.object(product_chat_service, "create_executor_artifact_version", return_value={"id": uuid4(), "version": 2}) as mock_insert, \
                 patch.object(product_chat_service, "update_executor_job_current_version", return_value=True) as mock_pointer, \
                 patch.object(executor_jobs, "update_executor_job_status") as mock_status:
                response = _post_product_chat(client, job_id, "Cambiá el título a 'Recetario food trucks v2'.")
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["changed"] is True
            assert body["version"] == 2
            assert body["reply"]

            # New version row: version = current + 1, digest of the NEW content,
            # tied to the job's latest attempt, schema/report mirroring the executor flow.
            mock_insert.assert_called_once()
            kwargs = mock_insert.call_args.kwargs
            assert kwargs["pool"] is mock_db_pool
            assert kwargs["job_id"] == job_id
            assert kwargs["attempt_id"] == attempt["id"]
            assert kwargs["version"] == 2
            assert kwargs["product_jsonb"] == revised
            assert kwargs["content_digest"] != artifact["content_digest"]
            assert len(kwargs["content_digest"]) == 64
            mock_attempt.assert_called_once_with(mock_db_pool, job_id)

            # Pointer advanced to the new version; job status untouched (stays approved, D2).
            mock_pointer.assert_called_once_with(mock_db_pool, job_id, 2)
            mock_status.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_change_with_warnings_derives_completed_with_warnings(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        """report_status mirrors the executor derivation: warnings -> completed_with_warnings."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id, version=1)
        revised = _valid_revised_product(artifact["product_jsonb"])
        revised["warnings"] = ["el contenido declara 8 recetas numeradas; el brief promete 10"]
        reply_text = "```json\n" + json.dumps(revised) + "\n```"
        graph = _graph_reply(reply_text)
        client.app.state.graph = graph

        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "get_latest_executor_job_attempt", return_value=_attempt_row(job_id)), \
                 patch.object(product_chat_service, "create_executor_artifact_version", return_value={"id": uuid4(), "version": 2}) as mock_insert, \
                 patch.object(product_chat_service, "update_executor_job_current_version", return_value=True):
                response = _post_product_chat(client, job_id, "Agregá una advertencia.")
            assert response.status_code == 200, response.text
            assert response.json()["changed"] is True
            assert mock_insert.call_args.kwargs["report_status"] == "completed_with_warnings"
        finally:
            client.app.dependency_overrides.clear()

    def test_invalid_json_block_returns_changed_false_without_new_row(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        """A fenced block that is not valid JSON -> changed=false, honest reply, NO insert."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        graph = _graph_reply("Intento el cambio:\n```json\n{spec: no json valido}\n```")
        client.app.state.graph = graph
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id, version=1)
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "create_executor_artifact_version") as mock_insert, \
                 patch.object(product_chat_service, "update_executor_job_current_version") as mock_pointer:
                response = _post_product_chat(client, job_id, "Cambiá el título.")
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["changed"] is False
            assert body["version"] == 1
            # Honest reply: explains the change could not be applied; does not pass
            # through the model's misleading change claim.
            assert "no se pudo aplicar" in body["reply"].lower()
            mock_insert.assert_not_called()
            mock_pointer.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_valid_json_wrong_shape_returns_changed_false_without_new_row(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        """Valid JSON but missing required artifact keys -> changed=false, NO insert."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        graph = _graph_reply("```json\n{\"spec\": {\"title\": \"x\"}}\n```")
        client.app.state.graph = graph
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id, version=1)
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "create_executor_artifact_version") as mock_insert, \
                 patch.object(product_chat_service, "update_executor_job_current_version") as mock_pointer:
                response = _post_product_chat(client, job_id, "Cambiá el título.")
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["changed"] is False
            assert body["version"] == 1
            assert "no se pudo aplicar" in body["reply"].lower()
            mock_insert.assert_not_called()
            mock_pointer.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_json_block_is_a_list_returns_changed_false_without_new_row(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        """A fenced block whose JSON is a list (not an artifact object) -> changed=false."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        graph = _graph_reply("```json\n[1, 2, 3]\n```")
        client.app.state.graph = graph
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id, version=1)
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "create_executor_artifact_version") as mock_insert:
                response = _post_product_chat(client, job_id, "Cambiá el título.")
            assert response.status_code == 200, response.text
            assert response.json()["changed"] is False
            mock_insert.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_too_large_artifact_refuses_change_without_new_row(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        """When the artifact exceeds the context budget the change is honestly
        refused (never applied from truncated context), even if a block appears."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        conversation_id = uuid4()
        big_product = {
            "spec": {"title": "Producto grande", "format": "pdf"},
            "content": [{"title": f"Sección {i}", "body": "x" * 5000} for i in range(10)],
            "metadata": {},
            "provenance": {},
            "warnings": [],
            "errors": [],
        }
        artifact = _artifact_row(job_id, version=1)
        artifact["product_jsonb"] = big_product
        revised = dict(big_product)
        graph = _graph_reply("```json\n" + json.dumps(revised) + "\n```")
        client.app.state.graph = graph
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "create_executor_artifact_version") as mock_insert, \
                 patch.object(product_chat_service, "update_executor_job_current_version") as mock_pointer:
                response = _post_product_chat(client, job_id, "Cambiá el título.")
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["changed"] is False
            assert body["version"] == 1
            assert "no se pudo aplicar" in body["reply"].lower()
            mock_insert.assert_not_called()
            mock_pointer.assert_not_called()
        finally:
            client.app.dependency_overrides.clear()

    def test_insert_failure_returns_500(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        """A valid change whose DB insert fails is an internal error, not a silent
        'change could not be applied' (the model DID propose a valid artifact)."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id, version=1)
        revised = _valid_revised_product(artifact["product_jsonb"])
        graph = _graph_reply("```json\n" + json.dumps(revised) + "\n```")
        client.app.state.graph = graph
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "get_latest_executor_job_attempt", return_value=_attempt_row(job_id)), \
                 patch.object(product_chat_service, "create_executor_artifact_version", side_effect=RuntimeError("db down")):
                response = _post_product_chat(client, job_id, "Cambiá el título.")
            assert response.status_code == 500, response.text
            assert response.json()["detail"]["error"] == "internal_error"
        finally:
            client.app.dependency_overrides.clear()

    def test_pointer_failure_returns_500(self, client, mock_db_pool, mock_current_user, import_with_jwt):
        """Insert succeeded but the pointer advance failed -> 500 (never claim
        changed=true while the job still points at the old version)."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        conversation_id = uuid4()
        artifact = _artifact_row(job_id, version=1)
        revised = _valid_revised_product(artifact["product_jsonb"])
        graph = _graph_reply("```json\n" + json.dumps(revised) + "\n```")
        client.app.state.graph = graph
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, conversation_id, version=1)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=artifact), \
                 patch.object(product_chat_service, "get_latest_executor_job_attempt", return_value=_attempt_row(job_id)), \
                 patch.object(product_chat_service, "create_executor_artifact_version", return_value={"id": uuid4(), "version": 2}), \
                 patch.object(product_chat_service, "update_executor_job_current_version", side_effect=RuntimeError("db down")):
                response = _post_product_chat(client, job_id, "Cambiá el título.")
            assert response.status_code == 500, response.text
        finally:
            client.app.dependency_overrides.clear()


class TestProductRouteFreshness:
    """GET /executor-jobs/{job_id}/product renders the LATEST artifact version."""

    def test_product_route_renders_latest_version_not_stale_pointer(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        """When current_version lags behind (e.g. v2 row exists but pointer says v1),
        the product route must render the latest artifact (v2)."""
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        conversation_id = uuid4()
        job_row = _job_row(job_id, conversation_id, version=1)  # stale pointer
        v1 = _artifact_row(job_id, version=1, title="Producto viejo")
        v2 = _artifact_row(job_id, version=2, title="Producto nuevo")
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=job_row), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": conversation_id}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=v2) as mock_latest, \
                 patch.object(executor_jobs, "build_product_pdf", return_value=b"%PDF-1.4 fake") as mock_pdf:
                response = client.get(f"/executor-jobs/{job_id}/product")
            assert response.status_code == 200, response.text
            assert response.content == b"%PDF-1.4 fake"
            mock_latest.assert_called_once_with(mock_db_pool, job_id)
            rendered = mock_pdf.call_args.args[0]
            assert rendered["spec"]["title"] == "Producto nuevo"
        finally:
            client.app.dependency_overrides.clear()

    def test_product_route_without_any_artifact_returns_409(
        self, client, mock_db_pool, mock_current_user, import_with_jwt
    ):
        _, executor_jobs, product_chat_service = import_with_jwt
        _override_user(client, mock_current_user)
        client.app.state.db_pool = mock_db_pool
        job_id = uuid4()
        try:
            with patch.object(executor_jobs, "get_executor_job_by_id", return_value=_job_row(job_id, uuid4(), version=None)), \
                 patch.object(executor_jobs, "get_conversation", return_value={"id": uuid4()}), \
                 patch.object(executor_jobs, "get_latest_executor_artifact_version", return_value=None):
                response = client.get(f"/executor-jobs/{job_id}/product")
            assert response.status_code == 409, response.text
        finally:
            client.app.dependency_overrides.clear()


class TestLatestArtifactVersionRepository:
    """Repository contract for get_latest_executor_artifact_version (SQL shape)."""

    def test_latest_query_orders_by_version_desc(self):
        """The SQL must select the highest version for the job."""
        from app.repositories import executor_job_repository as repo

        pool = MagicMock()
        connection = pool.connection.return_value.__enter__.return_value
        cursor = connection.execute.return_value
        cursor.fetchone.return_value = {
            "id": uuid4(), "job_id": uuid4(), "attempt_id": uuid4(),
            "version": 3, "schema_version": "1.0", "report_status": "completed",
            "product_jsonb": {}, "content_digest": "a" * 64, "created_at": None,
        }
        job_id = uuid4()
        result = repo.get_latest_executor_artifact_version(pool, job_id)
        assert result["version"] == 3
        sql = connection.execute.call_args.args[0]
        assert "executor_artifact_versions" in sql
        assert "ORDER BY version DESC" in sql
        assert "LIMIT 1" in sql
        params = connection.execute.call_args.args[1]
        assert job_id in params