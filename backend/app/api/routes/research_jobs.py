"""Authenticated ResearchJob submission, status/result retrieval, and Agent dispatch.

POST /research-jobs validates conversation ownership, persists a job and attempt,
then starts a contract-v1 Data Agent execution and a bounded background poller that
persists the report through the atomic finalization path.
GET /research-jobs/{job_id} returns owner-scoped job state, lazily synchronized
with the Agent, including the finalized report artifact when available.
GET /research-jobs/{job_id}/candidates and GET /research-jobs/candidates/recent
return the read-only scored candidate history (B8), per job and across jobs.
POST/GET /research-jobs/{job_id}/validation-outcomes record and read real
post-publish sales observations for the R7 validation loop (T2/S4).
POST /research-jobs/{job_id}/complement resumes a needs_clarification job with
user-pasted text material and dispatches a complement execution (S1).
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
    get_validation_outcomes_for_job,
    store_validation_outcome,
    update_research_job_status,
)
from app.schemas.research_job import (
    ResearchCandidateResponse,
    ResearchJobComplementRequest,
    ResearchJobInitialCreateRequest,
    ResearchJobResponse,
    ResearchJobStatusResponse,
    ResearchJobUpdateRequest,
    ValidationOutcomeCreateRequest,
    ValidationOutcomeResponse,
)
from app.services import research_job_service
from app.services.research_job_service import (
    ResearchCancellationError,
    create_research_job_from_initial_request,
    get_research_job_result,
    sync_research_job_with_agent,
)
from app.core.exceptions import ResourceNotFoundError, BusinessRuleError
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
            research_type=payload.research_type,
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


@router.post("/{job_id}/cancel", response_model=ResearchJobResponse)
def cancel_research_job(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Cancel a live ResearchJob (F5): push the cancel to the Agent and settle the job.

    Only jobs in a cancellable status with a live Agent execution can be cancelled.
    The Agent marks the execution ``cancellation_requested`` and finalizes it
    ``cancelled``; the backend settles the job ``cancelled`` and the attempt ``failed``.

    Raises:
        HTTPException: 404 when the job is missing or its conversation is not
            owned; 409 when the job is not cancellable or the CAS loses the race;
            502 when the Agent cannot honour the cancellation.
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

    try:
        updated = research_job_service.cancel_research_job(
            db_pool=db_pool,
            data_agent_client=getattr(request.app.state, "data_agent_client", None),
            job_id=job_id,
        )
    except ResourceNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": str(e)},
        )
    except BusinessRuleError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "business_rule_violation", "message": str(e)},
        )
    except ResearchCancellationError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error": "agent_unavailable", "message": str(e)},
        )

    return {
        "job_id": updated["id"],
        "conversation_id": updated["conversation_id"],
        "request_json": updated["request_json"],
        "status": updated["status"],
        "current_version": updated["current_version"],
        "created_at": updated["created_at"],
        "updated_at": updated["updated_at"],
    }


@router.post("/{job_id}/complement", response_model=ResearchJobResponse)
def complement_research_job(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
    payload: ResearchJobComplementRequest = Body(...),
) -> dict[str, Any]:
    """Resume a ``needs_clarification`` job with user-pasted text material (S1).

    The agent emitted a structured resource_request while researching; the user
    pastes the requested material here. The backend creates a complement attempt
    (continuation model), carries the material in the dispatch payload, advances
    the job ``needs_clarification`` -> ``researching`` via CAS on ``current_status``,
    and the poller persists the regenerated report.

    Raises:
        HTTPException: 404 when the job is missing or its conversation is not
            owned; 409 when the job is not awaiting clarification or the CAS
            loses the race; 503 when the Agent client is unconfigured.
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

    try:
        updated = research_job_service.dispatch_complement_research(
            db_pool=db_pool,
            data_agent_client=getattr(request.app.state, "data_agent_client", None),
            job_id=job_id,
            user_id=current_user["id"],
            material=payload.material,
            current_status=payload.current_status,
        )
    except ResourceNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "resource_not_found", "message": str(e)},
        )
    except BusinessRuleError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "business_rule_violation", "message": str(e)},
        )
    except DataAgentConfigurationError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error": "data_agent_unconfigured", "message": str(e)},
        )

    return {
        "job_id": updated["id"],
        "conversation_id": updated["conversation_id"],
        "request_json": updated["request_json"],
        "status": updated["status"],
        "current_version": updated["current_version"],
        "created_at": updated["created_at"],
        "updated_at": updated["updated_at"],
    }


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


def _fetch_agent_progress(
    data_agent_client: Any,
    attempts: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Best-effort passthrough of the live execution's Agent progress (F6 T3).

    The Agent persists the current research graph node per execution (migration 006)
    and exposes it on ``GET /v1/research-executions/{id}``. The backend keeps no copy,
    so this reads it from the Agent for the latest attempt's execution and forwards it
    unchanged. Returns ``None`` whenever progress is unavailable (no Agent client, no
    attempt with an execution id, non-200 response, or a body without progress), so the
    status endpoint never fails because progress is missing.
    """
    if data_agent_client is None or not attempts:
        return None
    latest = None
    for attempt in attempts:
        if not attempt.get("agent_research_id"):
            continue
        if latest is None or attempt.get("attempt_no", 0) >= latest.get("attempt_no", 0):
            latest = attempt
    if latest is None:
        return None
    try:
        response = data_agent_client.get_research_execution(latest["agent_research_id"])
    except Exception:
        return None
    if getattr(response, "status_code", None) != 200:
        return None
    try:
        body = response.json()
    except Exception:
        return None
    if not isinstance(body, dict):
        return None
    progress = body.get("progress")
    return progress if isinstance(progress, dict) else None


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
        "progress": _fetch_agent_progress(data_agent_client, assembled["attempts"]),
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


def _map_validation_outcome(outcome: dict[str, Any]) -> dict[str, Any]:
    """Map a repository validation-outcome row to the ValidationOutcomeResponse shape."""
    return {
        "outcome_id": outcome["id"],
        "job_id": outcome["job_id"],
        "marketplace": outcome["marketplace"],
        "title_stem": outcome["title_stem"],
        "outcome_sales": outcome.get("outcome_sales"),
        "outcome_revenue": outcome.get("outcome_revenue"),
        "outcome_notes": outcome.get("outcome_notes"),
        "recorded_at": outcome["recorded_at"],
    }


@router.post(
    "/{job_id}/validation-outcomes",
    response_model=ValidationOutcomeResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_validation_outcome(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
    payload: ValidationOutcomeCreateRequest = Body(...),
) -> dict[str, Any]:
    """Record a real post-publish validation outcome for a ResearchJob (R7 loop, T2/S4).

    Upsert-safe: re-recording the same (marketplace, title_stem) outcome updates
    the stored row. Unlike candidate persistence during finalization (a
    soft-fail projection in the service), this is a direct client write where
    the observation is the request's whole purpose: persistence errors surface
    as HTTP errors, so no service soft-fail layer applies here.

    Raises:
        HTTPException: 404 when the job does not exist or its conversation is
            not owned; 422 on invalid outcome fields (repository validation).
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

    try:
        stored = store_validation_outcome(
            pool=db_pool,
            job_id=job_id,
            marketplace=payload.marketplace,
            title_stem=payload.title_stem,
            outcome_sales=payload.outcome_sales,
            outcome_revenue=payload.outcome_revenue,
            outcome_notes=payload.outcome_notes,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"error": "validation_error", "message": str(exc)},
        )

    return _map_validation_outcome(stored)


@router.get("/{job_id}/validation-outcomes", response_model=list[ValidationOutcomeResponse])
def get_research_job_validation_outcomes(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Owner-scoped validation outcomes for one ResearchJob (R7 loop read path, T2/S4).

    Read-only listing of the stored post-publish observations for this job,
    newest first. A job without outcomes returns an empty list, not an error.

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

    outcomes = get_validation_outcomes_for_job(db_pool, job_id)
    return [_map_validation_outcome(outcome) for outcome in outcomes]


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
