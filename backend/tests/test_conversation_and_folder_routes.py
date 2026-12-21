"""Route-level tests for folders and conversation lifecycle endpoints (T1/T2).

Strategy mirrors test_research_job_routes.py: a FastAPI app without lifespan,
get_current_user dependency override, exception handlers registered so
OfficeFlowException maps to its status codes, and service functions patched
per test (repository SQL is covered by the fake-pool repository tests).
"""

import sys
from datetime import datetime, timezone
from types import ModuleType
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


USER = {"id": uuid4(), "email": "t@example.com", "created_at": datetime.now(timezone.utc)}


@pytest.fixture()
def client():
    from app.api.dependencies import get_current_user
    from app.api.exception_handlers import (
        officeflow_exception_handler,
        unexpected_exception_handler,
    )
    from app.api.routes import conversations, folders
    from app.core.exceptions import OfficeFlowException

    app = FastAPI()
    app.state.db_pool = MagicMock()
    app.include_router(conversations.router)
    app.include_router(folders.router)
    app.add_exception_handler(OfficeFlowException, officeflow_exception_handler)
    app.add_exception_handler(Exception, unexpected_exception_handler)
    app.dependency_overrides[get_current_user] = lambda: USER
    return TestClient(app)


def _folder_payload(name="Proyecto A"):
    return {
        "id": uuid4(),
        "name": name,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }


def _conversation_payload(**overrides):
    payload = {
        "id": uuid4(),
        "title": "Conversación",
        "folder_id": None,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
        "message_count": 2,
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------- folders


def test_get_folders_returns_list(client):
    with patch("app.api.routes.folders.list_folders_for_user") as fn:
        fn.return_value = [_folder_payload()]
        response = client.get("/folders")

    assert response.status_code == 200
    assert response.json()[0]["name"] == "Proyecto A"
    fn.assert_called_once()


def test_post_folder_creates_and_returns_201(client):
    created = _folder_payload("Nuevo")
    with patch("app.api.routes.folders.create_folder_for_user") as fn:
        fn.return_value = created
        response = client.post("/folders", json={"name": "Nuevo"})

    assert response.status_code == 201
    assert response.json()["name"] == "Nuevo"


def test_post_folder_rejects_blank_name(client):
    response = client.post("/folders", json={"name": "   "})
    assert response.status_code == 422


def test_patch_folder_renames(client):
    updated = _folder_payload("Renombrada")
    with patch("app.api.routes.folders.rename_folder_for_user") as fn:
        fn.return_value = updated
        response = client.patch(f"/folders/{uuid4()}", json={"name": "Renombrada"})

    assert response.status_code == 200
    assert response.json()["name"] == "Renombrada"


def test_patch_folder_returns_404_when_missing(client):
    from app.core.exceptions import ResourceNotFoundError

    with patch("app.api.routes.folders.rename_folder_for_user") as fn:
        fn.side_effect = ResourceNotFoundError("No se encontró la carpeta.")
        response = client.patch(f"/folders/{uuid4()}", json={"name": "X"})

    assert response.status_code == 404


def test_delete_folder_returns_204(client):
    with patch("app.api.routes.folders.delete_folder_for_user") as fn:
        response = client.delete(f"/folders/{uuid4()}")

    assert response.status_code == 204
    fn.assert_called_once()


def test_delete_folder_returns_404_when_missing(client):
    from app.core.exceptions import ResourceNotFoundError

    with patch("app.api.routes.folders.delete_folder_for_user") as fn:
        fn.side_effect = ResourceNotFoundError("No se encontró la carpeta.")
        response = client.delete(f"/folders/{uuid4()}")

    assert response.status_code == 404


# ------------------------------------------------------- conversation list


def test_get_conversations_includes_folder_id_and_message_count(client):
    with patch("app.api.routes.conversations.list_conversations") as fn:
        fn.return_value = [_conversation_payload(message_count=5, folder_id=None)]
        response = client.get("/conversations")

    assert response.status_code == 200
    body = response.json()[0]
    assert body["message_count"] == 5
    assert body["folder_id"] is None


# ------------------------------------------------------- conversation patch


def test_patch_conversation_updates_title_and_folder(client):
    from app.schemas.conversation import UpdateConversationRequest

    folder_id = uuid4()
    with patch("app.api.routes.conversations.update_conversation_for_user") as fn:
        fn.return_value = _conversation_payload(title="Nuevo", folder_id=folder_id)
        response = client.patch(
            f"/conversations/{uuid4()}",
            json={"title": "Nuevo", "folder_id": str(folder_id)},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Nuevo"
    assert body["folder_id"] == str(folder_id)


def test_patch_conversation_accepts_explicit_null_folder(client):
    with patch("app.api.routes.conversations.update_conversation_for_user") as fn:
        fn.return_value = _conversation_payload(folder_id=None)
        response = client.patch(
            f"/conversations/{uuid4()}", json={"folder_id": None}
        )

    assert response.status_code == 200
    assert response.json()["folder_id"] is None


def test_patch_conversation_returns_404_when_folder_missing(client):
    from app.core.exceptions import ResourceNotFoundError

    with patch("app.api.routes.conversations.update_conversation_for_user") as fn:
        fn.side_effect = ResourceNotFoundError("No se encontró la carpeta indicada.")
        response = client.patch(
            f"/conversations/{uuid4()}", json={"folder_id": str(uuid4())}
        )

    assert response.status_code == 404


def test_patch_conversation_returns_404_when_conversation_missing(client):
    from app.core.exceptions import ResourceNotFoundError

    with patch("app.api.routes.conversations.update_conversation_for_user") as fn:
        fn.side_effect = ResourceNotFoundError("No se encontró la conversación.")
        response = client.patch(f"/conversations/{uuid4()}", json={"title": "X"})

    assert response.status_code == 404


# ------------------------------------------------------ soft delete / trash


def test_delete_conversation_soft_deletes_with_204(client):
    with patch("app.api.routes.conversations.soft_delete_conversation_for_user") as fn:
        response = client.delete(f"/conversations/{uuid4()}")

    assert response.status_code == 204
    fn.assert_called_once()


def test_delete_conversation_returns_404_when_missing(client):
    from app.core.exceptions import ResourceNotFoundError

    with patch("app.api.routes.conversations.soft_delete_conversation_for_user") as fn:
        fn.side_effect = ResourceNotFoundError("No se encontró la conversación.")
        response = client.delete(f"/conversations/{uuid4()}")

    assert response.status_code == 404


def test_get_trash_lists_deleted_conversations_with_deleted_at(client):
    trashed = _conversation_payload()
    trashed["deleted_at"] = datetime.now(timezone.utc)
    with patch("app.api.routes.conversations.list_trashed_conversations") as fn:
        fn.return_value = [trashed]
        response = client.get("/conversations/trash")

    assert response.status_code == 200
    body = response.json()[0]
    assert "deleted_at" in body
    assert "message_count" in body


def test_restore_conversation_returns_200(client):
    restored = _conversation_payload(title="Restaurada")
    with patch("app.api.routes.conversations.restore_conversation_for_user") as fn:
        fn.return_value = restored
        response = client.post(f"/conversations/{uuid4()}/restore")

    assert response.status_code == 200
    assert response.json()["title"] == "Restaurada"


def test_restore_conversation_returns_409_when_not_in_trash(client):
    from app.core.exceptions import BusinessRuleError

    with patch("app.api.routes.conversations.restore_conversation_for_user") as fn:
        fn.side_effect = BusinessRuleError("La conversación no está en la papelera.")
        response = client.post(f"/conversations/{uuid4()}/restore")

    assert response.status_code == 409


def test_restore_conversation_returns_404_when_missing(client):
    from app.core.exceptions import ResourceNotFoundError

    with patch("app.api.routes.conversations.restore_conversation_for_user") as fn:
        fn.side_effect = ResourceNotFoundError("No se encontró la conversación.")
        response = client.post(f"/conversations/{uuid4()}/restore")

    assert response.status_code == 404


def test_delete_conversation_permanently_returns_204(client):
    with patch("app.api.routes.conversations.delete_conversation_permanently_for_user") as fn:
        response = client.delete(f"/conversations/{uuid4()}/permanent")

    assert response.status_code == 204
    fn.assert_called_once()


def test_delete_conversation_permanently_returns_404_when_missing(client):
    from app.core.exceptions import ResourceNotFoundError

    with patch("app.api.routes.conversations.delete_conversation_permanently_for_user") as fn:
        fn.side_effect = ResourceNotFoundError("No se encontró la conversación.")
        response = client.delete(f"/conversations/{uuid4()}/permanent")

    assert response.status_code == 404


def test_empty_trash_returns_204(client):
    with patch("app.api.routes.conversations.empty_trash_for_user") as fn:
        fn.return_value = 3
        response = client.post("/conversations/trash/empty")

    assert response.status_code == 204
    fn.assert_called_once()