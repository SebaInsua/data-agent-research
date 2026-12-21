"""Auto-title tests for job creation (T2 / S6).

When a chat job is created for a conversation whose title is empty or the
default placeholder, the title becomes the first ~60 chars of the
instruction. Non-default titles are never overwritten.
"""

from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.schemas.job import CreateJobRequest
from app.services import job_service


def _make_request(instructions):
    return CreateJobRequest(
        conversation_id=uuid4(),
        instructions=instructions,
        file_ids=[uuid4()],
    )


def _run_job_creation(request, conversation, update_mock):
    client = MagicMock()
    client.create_plan.return_value = {"status": "processing"}

    with patch.object(job_service, "get_conversation", return_value=conversation), \
         patch.object(job_service, "get_active_job_by_conversation", return_value=None), \
         patch.object(job_service, "get_file", return_value={"file_id": uuid4()}), \
         patch.object(job_service, "update_job_status", return_value=True), \
         patch.object(job_service, "create_job") as create_job, \
         patch.object(job_service, "save_message", return_value=True), \
         patch.object(job_service, "files_to_context", return_value=[]), \
         patch.object(job_service, "update_conversation_title", update_mock):
        create_job.return_value = {
            "id": uuid4(),
            "conversation_id": request.conversation_id,
            "thread_id": uuid4(),
            "status": "processing",
        }
        job_service.create_job_for_conversation(
            request, MagicMock(), client, user_id=uuid4()
        )
    return request


def test_auto_title_set_when_title_is_default_placeholder():
    request = _make_request("Analizar ventas de enero y comparar con febrero en Argentina")
    update_mock = MagicMock()
    _run_job_creation(request, {"id": request.conversation_id, "title": "Nueva conversación"},
                      update_mock)

    update_mock.assert_called_once()
    args = update_mock.call_args[0]
    assert args[1] == request.conversation_id
    assert args[3] == request.instructions[:60]


def test_auto_title_set_when_title_is_empty():
    request = _make_request("Extraer clientes duplicados del archivo")
    update_mock = MagicMock()
    _run_job_creation(request, {"id": request.conversation_id, "title": "   "},
                      update_mock)

    update_mock.assert_called_once()
    assert update_mock.call_args[0][3] == request.instructions[:60]


def test_auto_title_not_applied_to_meaningful_title():
    request = _make_request("Limpiar la base de datos")
    update_mock = MagicMock()
    _run_job_creation(request, {"id": request.conversation_id, "title": "Investigación: mercado fintech"},
                      update_mock)

    update_mock.assert_not_called()


def test_new_conversation_still_created_with_instruction_prefix():
    request = _make_request("Resumen ejecutivo del trimestre")
    update_mock = MagicMock()
    client = MagicMock()
    client.create_plan.return_value = {"status": "processing"}

    with patch.object(job_service, "get_conversation", return_value=None), \
         patch.object(job_service, "conversation_exists", return_value=False), \
         patch.object(job_service, "create_conversation") as create_conversation, \
         patch.object(job_service, "get_active_job_by_conversation", return_value=None), \
         patch.object(job_service, "get_file", return_value={"file_id": uuid4()}), \
         patch.object(job_service, "update_job_status", return_value=True), \
         patch.object(job_service, "create_job") as create_job, \
         patch.object(job_service, "save_message", return_value=True), \
         patch.object(job_service, "files_to_context", return_value=[]), \
         patch.object(job_service, "update_conversation_title", update_mock):
        create_conversation.return_value = {"id": request.conversation_id}
        create_job.return_value = {
            "id": uuid4(),
            "conversation_id": request.conversation_id,
            "thread_id": uuid4(),
            "status": "processing",
        }
        job_service.create_job_for_conversation(request, MagicMock(), client, user_id=uuid4())

    create_conversation.assert_called_once()
    assert create_conversation.call_args[0][3] == request.instructions[:60]
    update_mock.assert_not_called()