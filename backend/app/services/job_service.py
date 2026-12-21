from uuid import UUID, uuid4

from psycopg_pool import ConnectionPool

from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.repositories.conversation_repository import (
    conversation_exists,
    create_conversation,
    get_conversation,
    save_message,
    update_conversation_title,
)
from app.repositories.file_repository import get_file
from app.repositories.job_repository import (
    create_job,
    get_active_job_by_conversation,
    get_job,
    update_job_status,
)
from app.schemas.job import CreateJobRequest, JobResponse, RespondToInterventionRequest
from app.services.data_agent_adapter import FileContextError, files_to_context


# Títulos placeholder que el frontend puede usar al crear conversaciones.
# Si el título es vacío o uno de estos, el primer Job lo renombra automáticamente.
DEFAULT_CONVERSATION_TITLES = frozenset({
    "",
    "nueva conversación",
    "new conversation",
    "untitled",
})


def _is_default_title(title: str) -> bool:
    return title.strip().casefold() in DEFAULT_CONVERSATION_TITLES


def _response(job: dict, result: dict) -> JobResponse:
    return JobResponse(
        job_id=job["id"],
        conversation_id=job["conversation_id"],
        thread_id=job["thread_id"],
        status=result.get("status", job["status"]),
        plan=result.get("plan", []),
        expected_validations=result.get("expected_validations", []),
        questions=result.get("questions", []),
        issues=result.get("issues", []),
        intervention_id=result.get("intervention_id"),
        intervention_type=result.get("intervention_type"),
        intervention_status=result.get("intervention_status"),
    )


def _persist_result(db_pool: ConnectionPool, job: dict, result: dict) -> dict:
    status = result.get("status")
    if status not in {"processing", "needs_clarification", "plan_ready", "rejected"}:
        raise ValueError(f"Data Agent devolvió un estado desconocido: {status!r}")
    raw_intervention_id = result.get("intervention_id")
    intervention_id = UUID(str(raw_intervention_id)) if raw_intervention_id else None
    update_job_status(db_pool, job["id"], status, intervention_id)
    updated = dict(job)
    updated["status"] = status
    updated["intervention_id"] = intervention_id
    return updated


def create_job_for_conversation(
    request: CreateJobRequest,
    db_pool: ConnectionPool,
    data_agent_client,
    user_id: UUID,
) -> JobResponse:
    conversation = get_conversation(db_pool, request.conversation_id, user_id)
    if conversation is None:
        if conversation_exists(db_pool, request.conversation_id):
            raise ResourceNotFoundError("No se encontró la conversación.")
        create_conversation(
            db_pool,
            request.conversation_id,
            user_id,
            request.instructions[:60],
        )
    elif _is_default_title(conversation["title"]):
        # Auto-title (S6): título vacío o placeholder => primeros ~60 chars.
        update_conversation_title(
            db_pool,
            request.conversation_id,
            user_id,
            request.instructions[:60],
        )

    active_job = get_active_job_by_conversation(
        db_pool, request.conversation_id, user_id
    )
    if active_job:
        raise BusinessRuleError(
            "La conversación ya tiene un Job activo. Continuá respondiendo la intervención pendiente."
        )

    file_records = []
    for file_id in request.file_ids:
        file_record = get_file(db_pool, file_id, user_id)
        if file_record is None:
            raise ResourceNotFoundError(f"No se encontró el archivo {file_id}.")
        file_records.append(file_record)

    try:
        files_context = files_to_context(file_records)
    except FileContextError as exc:
        raise BusinessRuleError(str(exc)) from exc

    job_id = uuid4()
    thread_id = uuid4()
    job = create_job(
        db_pool,
        job_id=job_id,
        conversation_id=request.conversation_id,
        thread_id=thread_id,
        status="processing",
    )
    save_message(
        db_pool, request.conversation_id, user_id, "user", request.instructions
    )

    payload = {
        "job_id": str(job_id),
        "thread_id": str(thread_id),
        "instructions": request.instructions,
        "files": files_context,
        "expected_output_example": request.expected_output_example,
    }
    result = data_agent_client.create_plan(payload)
    job = _persist_result(db_pool, job, result)
    return _response(job, result)


def respond_to_job_intervention(
    job_id: UUID,
    intervention_id: UUID,
    request: RespondToInterventionRequest,
    db_pool: ConnectionPool,
    data_agent_client,
    user_id: UUID,
) -> JobResponse:
    job = get_job(db_pool, job_id, user_id)
    if job is None:
        raise ResourceNotFoundError("No se encontró el Job solicitado.")
    if job["status"] != "needs_clarification":
        raise BusinessRuleError("El Job no está esperando una aclaración.")
    if job["intervention_id"] != intervention_id:
        raise ResourceNotFoundError("La intervención no pertenece a este Job.")

    save_message(
        db_pool,
        job["conversation_id"],
        user_id,
        "user",
        request.response,
    )
    result = data_agent_client.respond_to_intervention(
        str(intervention_id), str(job["thread_id"]), request.response
    )
    job = _persist_result(db_pool, job, result)
    return _response(job, result)


def get_job_state(
    job_id: UUID,
    db_pool: ConnectionPool,
    data_agent_client,
    user_id: UUID,
) -> JobResponse:
    job = get_job(db_pool, job_id, user_id)
    if job is None:
        raise ResourceNotFoundError("No se encontró el Job solicitado.")
    result = data_agent_client.get_thread_state(str(job["thread_id"]))
    job = _persist_result(db_pool, job, result)
    return _response(job, result)
