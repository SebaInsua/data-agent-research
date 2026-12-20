"""Authenticated ResearchJob submission, status/result retrieval, and Agent dispatch.

POST /research-jobs validates conversation ownership, persists a job and attempt,
then starts a contract-v1 Data Agent execution and a bounded background poller that
persists the report through the atomic finalization path.
GET /research-jobs/{job_id} returns owner-scoped job state, lazily synchronized
with the Agent, including the finalized report artifact when available.
GET /research-jobs/{job_id}/candidates and GET /research-jobs/candidates/recent
return the read-only scored candidate history (B8), per job and across jobs.
"""
from uuid import UUID, uuid4

import logging
from fastapi import APIRouter, Depends, Request, HTTPException, status, Body, Query
from typing import Any

from app.api.dependencies import get_current_user
from app.repositories.conversation_repository import get_conversation
from app.repositories.research_job_repository import (
    create_research_decision,
    get_research_artifact_version,
    get_research_candidates_for_job,
    get_research_job_by_conversation_id,
    get_research_job_by_id,
    get_recent_research_candidates,
    update_research_job_status,
)
from app.schemas.research_job import (
    ResearchCandidateResponse,
    ResearchJobInitialCreateRequest,
    ResearchJobResponse,
    ResearchJobStatusResponse,
    ResearchJobUpdateRequest,
)
from app.services import research_job_service
from app.services.research_job_service import (
    create_research_job_from_initial_request,
    get_research_job_result,
    sync_research_job_with_agent,
)
from app.core.exceptions import ResourceNotFoundError
from app.services.data_agent_client import DataAgentConfigurationError


router = APIRouter(
    prefix="/research-jobs",
    tags=["ResearchJobs"],
    dependencies=[Depends(get_current_user)]
)

logger = logging.getLogger(__name__)


@router.post("", response_model=ResearchJobResponse, status_code=status.HTTP_201_CREATED)
def create_research_job(
    request: Request,
    current_user: dict = Depends(get_current_user),
    payload: ResearchJobInitialCreateRequest = Body(...),
) -> dict[str, Any]:
    """Create a ResearchJob and dispatch its first Agent execution attempt.

    The Backend persists the correlation identity before dispatch and returns
    the resulting job state. An accepted dispatch also starts a bounded
    background poller that persists the Agent report (see T3 result delivery).

    Args:
        request: FastAPI request object for access to db_pool
        current_user: Authenticated user from dependency injection
        payload: Structured research request with required fields (typed, auto-parsed)

    Returns:
        Created ResearchJob mapped to response format (id -> job_id)

    Raises:
        ResourceNotFoundError: If conversation doesn't exist or user doesn't own it
        HTTPException: For validation errors or authentication issues
    """
    db_pool = request.app.state.db_pool
    try:
        job = create_research_job_from_initial_request(
            db_pool=db_pool,
            data_agent_client=getattr(request.app.state, "data_agent_client", None),
            conversation_id=payload.conversation_id,
            user_id=current_user["id"],
            market=payload.market,
            target_segment=payload.target_segment,
            objective=payload.objective,
            geography=payload.geography,
            language=payload.language,
            max_results_per_query=payload.max_results_per_query,
            previous_job_id=payload.previous_job_id,
        )

        # Map repository response to ResearchJobResponse format (id -> job_id)
        return {
            "job_id": job["id"],
            "conversation_id": job["conversation_id"],
            "request_json": job["request_json"],
            "status": job["status"],
            "current_version": job["current_version"],
            "created_at": job["created_at"],
            "updated_at": job["updated_at"],
        }

    except ResourceNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": str(e)}
        )
    except DataAgentConfigurationError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error": "data_agent_unconfigured", "message": str(e)},
        )


@router.get("", response_model=list[ResearchJobResponse])
def list_research_jobs(
    request: Request,
    current_user: dict = Depends(get_current_user),
    conversation_id: UUID = Query(..., description="Filter research jobs by an owned conversation."),
) -> list[dict[str, Any]]:
    """List owner-scoped ResearchJob summaries for a conversation, newest first.

    Returns lightweight job summaries (id, status, timestamps) so a client can
    re-display the latest research result without fetching the full status payload.
    Jobs come back in descending creation order (ORDER BY created_at DESC).

    Raises:
        HTTPException: 404 when the conversation does not exist or is not owned.
    """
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

    jobs = get_research_job_by_conversation_id(db_pool, conversation_id)
    return [
        {
            "job_id": job["id"],
            "conversation_id": job["conversation_id"],
            "request_json": job["request_json"],
            "status": job["status"],
            "current_version": job["current_version"],
            "created_at": job["created_at"],
            "updated_at": job["updated_at"],
        }
        for job in jobs
    ]


def _map_attempt(attempt: dict[str, Any]) -> dict[str, Any]:
    """Map a repository attempt row to the ResearchJobAttemptResponse shape."""
    return {
        "attempt_id": attempt["id"],
        "job_id": attempt["job_id"],
        "attempt_no": attempt["attempt_no"],
        "agent_research_id": attempt["agent_research_id"],
        "request_digest": attempt["request_digest"],
        "status": attempt["status"],
        "created_at": attempt["created_at"],
        "updated_at": attempt["updated_at"],
        "started_at": attempt.get("started_at"),
        "ended_at": attempt.get("ended_at"),
        "error_message": attempt.get("error_message"),
    }


def _map_artifact(artifact: dict[str, Any]) -> dict[str, Any]:
    """Map a repository artifact row to the ResearchArtifactVersionResponse shape."""
    return {
        "artifact_id": artifact["id"],
        "job_id": artifact["job_id"],
        "attempt_id": artifact["attempt_id"],
        "version": artifact["version"],
        "schema_version": artifact["schema_version"],
        "report_status": artifact["report_status"],
        "report_jsonb": artifact["report_jsonb"],
        "content_digest": artifact["content_digest"],
        "created_at": artifact["created_at"],
    }


@router.get("/{job_id}", response_model=ResearchJobStatusResponse)
def get_research_job(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Return owner-scoped ResearchJob state with attempts and the finalized report.

    Performs one lazy Agent synchronization before reading, so clients that poll
    this endpoint drive report persistence even if the background poller missed it.

    Raises:
        HTTPException: 404 when the job does not exist or the conversation is not owned.
    """
    db_pool = request.app.state.db_pool

    job = get_research_job_by_id(db_pool, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró el ResearchJob solicitado."},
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

    data_agent_client = getattr(request.app.state, "data_agent_client", None)
    if data_agent_client is not None:
        try:
            sync_research_job_with_agent(db_pool, data_agent_client, job_id)
        except DataAgentConfigurationError:
            # Serve the persisted state when the Agent client lacks its credential.
            pass
        except Exception:
            # A failing lazy sync must not break retrieval; the background poller
            # keeps retrying and the error is visible in the service logs.
            logger.exception("Lazy Agent sync failed for job %s; serving persisted state", job_id)

    assembled = get_research_job_result(db_pool, job_id)
    if assembled is None:  # Defensive: job vanished between reads.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró el ResearchJob solicitado."},
        )

    job_row = assembled["job"]
    return {
        "job_id": job_row["id"],
        "conversation_id": job_row["conversation_id"],
        "request_json": job_row["request_json"],
        "status": job_row["status"],
        "current_version": job_row["current_version"],
        "created_at": job_row["created_at"],
        "updated_at": job_row["updated_at"],
        "attempts": [_map_attempt(attempt) for attempt in assembled["attempts"]],
        "result": _map_artifact(assembled["result"]) if assembled["result"] else None,
    }


def _map_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """Map a repository candidate row to the ResearchCandidateResponse shape."""
    return {
        "candidate_id": candidate["id"],
        "job_id": candidate["job_id"],
        "execution_id": candidate.get("execution_id"),
        "marketplace": candidate["marketplace"],
        "title_stem": candidate["title_stem"],
        "price": candidate.get("price"),
        "currency": candidate.get("currency"),
        "sales_count": candidate.get("sales_count"),
        "reviews_count": candidate.get("reviews_count"),
        "sellability": candidate["sellability"],
        "validated_marketplaces": candidate.get("validated_marketplaces", 1),
        "multi_marketplace_validated": bool(candidate.get("multi_marketplace_validated", False)),
        "evidence_urls": candidate.get("evidence_urls") or [],
        "created_at": candidate["created_at"],
    }


@router.get("/candidates/recent", response_model=list[ResearchCandidateResponse])
def get_recent_candidate_history(
    request: Request,
    current_user: dict = Depends(get_current_user),
    limit: int = Query(default=20, ge=1, le=50, description="Max candidates to return, newest first (1..50)."),
) -> list[dict[str, Any]]:
    """Recent scored candidates across the owner's research jobs (B8, T2/S4).

    Trend-comparison read path over the stored candidate history: newest
    first, bounded by ``limit``. Owner scoping is enforced in the repository
    via the user's conversations. Empty history returns an empty list.

    Raises:
        HTTPException: 422 when ``limit`` is outside 1..50.
    """
    db_pool = request.app.state.db_pool
    candidates = get_recent_research_candidates(db_pool, current_user["id"], limit=limit)
    return [_map_candidate(candidate) for candidate in candidates]


@router.get("/{job_id}/candidates", response_model=list[ResearchCandidateResponse])
def get_research_job_candidates(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Owner-scoped scored candidate history for one ResearchJob (B8, T2/S4).

    Read-only projection of the stored candidates for this job, best scored
    first. A job without stored candidates returns an empty list, not an
    error. The report blob remains the source of truth.

    Raises:
        HTTPException: 404 when the job does not exist or its conversation is
            not owned.
    """
    db_pool = request.app.state.db_pool

    job = get_research_job_by_id(db_pool, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró el ResearchJob solicitado."},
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

    candidates = get_research_candidates_for_job(db_pool, job_id)
    return [_map_candidate(candidate) for candidate in candidates]


@router.patch("/{job_id}/status", response_model=ResearchJobResponse)
def decide_research_job(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
    payload: ResearchJobUpdateRequest = Body(...),
) -> dict[str, Any]:
    """Approve or reject a ResearchJob that is awaiting review (T6).

    Applies a compare-and-swap on ``current_status`` so a stale client cannot
    overwrite a job whose state changed concurrently. Only binary decisions
    (``approved``/``rejected``) are accepted here; the repository enforces the
    strict transition map (``review_required`` -> ``approved``/``rejected``).

    Raises:
        HTTPException: 404 when the job is missing or its conversation is not
            owned; 409 when the transition is invalid or ``current_status`` is
            stale; 422 on a non-decision status or a body/path job_id mismatch.
    """
    db_pool = request.app.state.db_pool

    job = get_research_job_by_id(db_pool, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró el ResearchJob solicitado."},
        )

    conversation = get_conversation(
        pool=db_pool,
        conversation_id=job["conversation_id"],
        user_id=current_user["id"],
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró el ResearchJob solicitado."},
        )

    if payload.job_id != job_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"error": "validation_error", "message": "job_id del body debe coincidir con el de la ruta."},
        )

    if payload.status not in ("approved", "rejected"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"error": "validation_error", "message": "status debe ser 'approved' o 'rejected'."},
        )

    try:
        updated = update_research_job_status(
            db_pool,
            job_id,
            status=payload.status,
            current_status=payload.current_status,
        )
    except ValueError as exc:
        # Disallowed transition per the strict map: a business-rule conflict, not a server error.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "business_rule_violation", "message": str(exc)},
        )

    if not updated:
        # CAS miss: the job's live status differs from the client's current_status.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "business_rule_violation", "message": "El estado actual del job no coincide con current_status; reintentá con el estado vigente."},
        )

    job_row = get_research_job_by_id(db_pool, job_id)
    if job_row is None:  # Defensive: job vanished between the update and the read.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": "No se encontró el ResearchJob solicitado."},
        )

    # B6a: persist the decision row AFTER the CAS status update succeeded.
    # Trade-off: the status transition is already committed at this point; a
    # persistence failure here is logged and never rolls back the transition
    # (the response stays 200), so the decision row can lag the status.
    version = job_row.get("current_version")
    if version:
        try:
            artifact = get_research_artifact_version(pool=db_pool, job_id=job_id, version=version)
            if artifact is None:
                logger.warning(
                    "No artifact version %s for job %s; decision row not persisted", version, job_id
                )
            else:
                create_research_decision(
                    pool=db_pool,
                    decision_id=uuid4(),
                    job_id=job_id,
                    artifact_version_id=artifact["id"],
                    decision=payload.status,
                    actor_user_id=current_user["id"],
                    content_digest=artifact["content_digest"],
                    idempotency_key=uuid4(),
                )
        except Exception:  # noqa: BLE001 - must not roll back a committed status update
            logger.exception("Decision persistence failed for job %s", job_id)

    return {
        "job_id": job_row["id"],
        "conversation_id": job_row["conversation_id"],
        "request_json": job_row["request_json"],
        "status": job_row["status"],
        "current_version": job_row["current_version"],
        "created_at": job_row["created_at"],
        "updated_at": job_row["updated_at"],
    }
