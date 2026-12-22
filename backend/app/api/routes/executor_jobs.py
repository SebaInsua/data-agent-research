"""Authenticated ExecutorJob routes: submit, list, status/result, and gate-2 decisions.

Mirrors the research_jobs route pattern adapted to the executor domain:

- POST /executor-jobs validates conversation ownership (via the service), persists
  a job + attempt, dispatches the executor brief to the Data Agent executor, and
  starts a bounded background poller that finalizes the product atomically.
- GET /executor-jobs?conversation_id=... lists owner-scoped job summaries, newest first.
- GET /executor-jobs/{job_id} returns owner-scoped state with attempt history and the
  finalized product artifact, lazily synchronized with the Agent.
- POST /executor-jobs/{job_id}/decisions records the gate-2 review decision
  (approved/rejected) for the job's current artifact version: a CAS status
  transition followed by the decision row.
- GET /executor-jobs/{job_id}/decisions lists the recorded decisions.
"""

from uuid import UUID, uuid4

import logging
from fastapi import APIRouter, Depends, Request, HTTPException, status, Body, Query
from typing import Any

from app.api.dependencies import get_current_user
from app.repositories.conversation_repository import get_conversation
from app.repositories.executor_job_repository import (
    create_executor_decision,
    get_executor_artifact_version,
    get_executor_decisions_for_job,
    get_executor_job_attempts_for_job,
    get_executor_jobs_by_conversation_id,
    get_executor_job_by_id,
    update_executor_job_status,
)
from app.schemas.executor_job import (
    ExecutorDecisionResponse,
    ExecutorDecisionSubmitRequest,
    ExecutorJobInitialCreateRequest,
    ExecutorJobResponse,
    ExecutorJobStatusResponse,
)
from app.services.executor_job_service import (
    create_executor_job_from_initial_request,
    sync_executor_job_with_agent,
)
from app.core.exceptions import ResourceNotFoundError
from app.services.data_agent_client import DataAgentConfigurationError


router = APIRouter(
    prefix="/executor-jobs",
    tags=["ExecutorJobs"],
    dependencies=[Depends(get_current_user)]
)

logger = logging.getLogger(__name__)


def _require_owned_job(request: Request, job_id: UUID, current_user: dict) -> dict:
    """Fetch the job and its conversation, collapsing both misses to 404.

    The job lookup is owner-agnostic; ownership is enforced through the
    conversation binding (executor_jobs.conversation_id -> conversations.user_id).
    """
    db_pool = request.app.state.db_pool
    job = get_executor_job_by_id(db_pool, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró el ExecutorJob solicitado."},
        )
    conversation = get_conversation(
        pool=db_pool,
        conversation_id=job["conversation_id"],
        user_id=current_user["id"],
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró la conversación o no pertenece al usuario."},
        )
    return job


def _map_job(job: dict) -> dict[str, Any]:
    """Map a repository job row to the ExecutorJobResponse shape (id -> job_id)."""
    return {
        "job_id": job["id"],
        "conversation_id": job["conversation_id"],
        "request_json": job["request_json"],
        "status": job["status"],
        "current_version": job["current_version"],
        "created_at": job["created_at"],
        "updated_at": job["updated_at"],
    }


def _map_attempt(attempt: dict) -> dict[str, Any]:
    """Map a repository attempt row to the ExecutorJobAttemptResponse shape."""
    return {
        "attempt_id": attempt["id"],
        "job_id": attempt["job_id"],
        "attempt_no": attempt["attempt_no"],
        "agent_execution_id": attempt["agent_execution_id"],
        "request_digest": attempt["request_digest"],
        "status": attempt["status"],
        "created_at": attempt["created_at"],
        "updated_at": attempt["updated_at"],
        "started_at": attempt["started_at"],
        "ended_at": attempt["ended_at"],
        "error_message": attempt["error_message"],
    }


def _map_artifact(artifact: dict) -> dict[str, Any]:
    """Map a repository artifact row to the ExecutorArtifactVersionResponse shape."""
    return {
        "artifact_id": artifact["id"],
        "job_id": artifact["job_id"],
        "attempt_id": artifact["attempt_id"],
        "version": artifact["version"],
        "schema_version": artifact["schema_version"],
        "report_status": artifact["report_status"],
        "product_jsonb": artifact["product_jsonb"],
        "content_digest": artifact["content_digest"],
        "created_at": artifact["created_at"],
    }


def _map_decision(decision: dict) -> dict[str, Any]:
    """Map a repository decision row to the ExecutorDecisionResponse shape (id -> decision_id)."""
    return {
        "decision_id": decision["id"],
        "job_id": decision["job_id"],
        "artifact_version_id": decision["artifact_version_id"],
        "decision": decision["decision"],
        "actor_user_id": decision["actor_user_id"],
        "content_digest": decision["content_digest"],
        "idempotency_key": decision["idempotency_key"],
        "comment": decision["comment"],
        "created_at": decision["created_at"],
    }


@router.post("", response_model=ExecutorJobResponse, status_code=status.HTTP_201_CREATED)
def create_executor_job(
    request: Request,
    current_user: dict = Depends(get_current_user),
    payload: ExecutorJobInitialCreateRequest = Body(...),
) -> dict[str, Any]:
    """Submit an executor brief: validate ownership, dispatch, return the queued job.

    The service persists the job/attempt, dispatches one Agent execution with an
    Idempotency-Key equal to the execution UUID, and starts a bounded background
    poller when the dispatch is accepted.
    """
    try:
        job = create_executor_job_from_initial_request(
            db_pool=request.app.state.db_pool,
            data_agent_client=getattr(request.app.state, "data_agent_client", None),
            conversation_id=payload.conversation_id,
            user_id=current_user["id"],
            executor_brief=payload.executor_brief,
        )
    except ResourceNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": str(e)},
        )
    except DataAgentConfigurationError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error": "data_agent_unconfigured", "message": str(e)},
        )
    return _map_job(job)


@router.get("", response_model=list[ExecutorJobResponse])
def list_executor_jobs(
    request: Request,
    current_user: dict = Depends(get_current_user),
    conversation_id: UUID = Query(...),
) -> list[dict[str, Any]]:
    """List owner-scoped executor job summaries for a conversation, newest first."""
    db_pool = request.app.state.db_pool
    conversation = get_conversation(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=current_user["id"],
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró la conversación o no pertenece al usuario."},
        )
    jobs = get_executor_jobs_by_conversation_id(db_pool, conversation_id)
    return [_map_job(job) for job in jobs]


@router.get("/{job_id}", response_model=ExecutorJobStatusResponse)
def get_executor_job(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Retrieve owner-scoped job state with attempt history and the product artifact.

    Performs a lazy sync with the Agent before reading: any sync failure is logged
    and the persisted state is served instead (retrieval never breaks on Agent trouble).
    """
    db_pool = request.app.state.db_pool
    _require_owned_job(request, job_id, current_user)

    data_agent_client = getattr(request.app.state, "data_agent_client", None)
    if data_agent_client is not None:
        try:
            sync_executor_job_with_agent(db_pool, data_agent_client, job_id)
        except DataAgentConfigurationError:
            pass
        except Exception:
            logger.exception(
                "Lazy Agent sync failed for job %s; serving persisted state", job_id
            )

    job_row = get_executor_job_by_id(db_pool, job_id)
    if job_row is None:
        # Defensive: the job existed during the ownership check but vanished.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró el ExecutorJob solicitado."},
        )

    attempts = get_executor_job_attempts_for_job(db_pool, job_id)
    result = None
    if job_row.get("current_version"):
        result = get_executor_artifact_version(db_pool, job_id, job_row["current_version"])

    payload = _map_job(job_row)
    payload["attempts"] = [_map_attempt(attempt) for attempt in attempts]
    payload["result"] = _map_artifact(result) if result else None
    return payload


@router.post(
    "/{job_id}/decisions",
    response_model=ExecutorDecisionResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_executor_decision(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
    payload: ExecutorDecisionSubmitRequest = Body(...),
) -> dict[str, Any]:
    """Gate 2: record the review decision (approved/rejected) for the current artifact.

    The client supplies only ``artifact_version_id``, ``decision`` and an optional
    ``comment``; the route derives ``actor_user_id`` (authenticated user),
    ``content_digest`` (stored artifact), ``idempotency_key`` (fresh UUID) and
    ``job_id`` (path).

    Trade-off (mirrors the research decision flow): the CAS status transition is
    committed first; if the decision row cannot be persisted the endpoint reports
    500 instead of silently succeeding, because this endpoint's response IS the
    decision resource. Retrying is safe: the transition is idempotent when the job
    is already in the decided state, and the repository allows re-deciding.
    """
    db_pool = request.app.state.db_pool
    job = _require_owned_job(request, job_id, current_user)

    version = job.get("current_version")
    if not version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "business_rule_violation",
                "message": "El job no tiene un artefacto finalizado para decidir.",
            },
        )

    artifact = get_executor_artifact_version(db_pool, job_id, version)
    if artifact is None or artifact["id"] != payload.artifact_version_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "business_rule_violation",
                "message": "artifact_version_id no corresponde a la versión de artefacto vigente del job.",
            },
        )

    try:
        updated = update_executor_job_status(
            db_pool, job_id, status=payload.decision, current_status=job["status"]
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "business_rule_violation", "message": str(e)},
        )
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "business_rule_violation",
                "message": "El estado actual del job no coincide con el estado vigente; reintentá con el estado vigente.",
            },
        )

    try:
        decision = create_executor_decision(
            pool=db_pool,
            decision_id=uuid4(),
            job_id=job_id,
            artifact_version_id=payload.artifact_version_id,
            decision=payload.decision,
            actor_user_id=current_user["id"],
            content_digest=artifact["content_digest"],
            idempotency_key=uuid4(),
            comment=payload.comment,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "business_rule_violation", "message": str(e)},
        )
    except Exception:
        logger.exception("Decision persistence failed for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "error": "internal_error",
                "message": "No se pudo persistir la decisión del artefacto.",
            },
        )

    if decision is None:
        logger.error("Decision insert returned no row for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "error": "internal_error",
                "message": "No se pudo persistir la decisión del artefacto.",
            },
        )
    return _map_decision(decision)


@router.get("/{job_id}/decisions", response_model=list[ExecutorDecisionResponse])
def list_executor_decisions(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """List owner-scoped decisions for a job, newest first."""
    db_pool = request.app.state.db_pool
    _require_owned_job(request, job_id, current_user)
    decisions = get_executor_decisions_for_job(db_pool, job_id)
    return [_map_decision(decision) for decision in decisions]