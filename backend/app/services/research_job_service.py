"""Service layer for ResearchJob submission, Agent dispatch, and result delivery."""

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from uuid import UUID, uuid4
from urllib.parse import urlparse

import httpx
from psycopg_pool import ConnectionPool

from app.repositories.conversation_repository import get_conversation
from app.repositories.research_job_repository import (
    RESEARCH_ARTIFACT_REPORT_STATUSES,
    atomic_finalize_attempt_result,
    create_research_job,
    create_research_job_attempt,
    get_latest_research_job_attempt,
    get_recent_conversation_decisions,
    get_recent_validation_outcomes,
    get_research_artifact_version,
    get_research_job_attempts_for_job,
    get_research_job_by_id,
    record_initial_agent_dispatch,
    store_research_candidates,
    transition_attempt_to_reconciliation,
    update_research_job_attempt_status,
    update_research_job_status,
)
from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.services.data_agent_client import DataAgentClient, DataAgentConfigurationError

logger = logging.getLogger(__name__)

# Job states that still track a live Agent execution and may be synchronized.
_JOB_SYNCABLE_STATUSES = frozenset({
    "submitted",
    "researching",
    "needs_clarification",
    "reconciliation_required",
})

# Job states where the result flow is settled; no Agent polling is needed.
_JOB_TERMINAL_STATUSES = frozenset({
    "review_required",
    "approved",
    "rejected",
    "failed",
    "cancelled",
})

# Attempt states that represent an execution the Agent may still finalize.
_LIVE_ATTEMPT_STATUSES = frozenset({"running", "outcome_unknown"})

# Report schema identifier stored on finalized artifacts.
_REPORT_SCHEMA_VERSION = "1.0"


def _valid_accepted_response(response: httpx.Response, payload: dict) -> bool:
    if response.status_code != 202:
        return False

    try:
        body = response.json()
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False

    for key in ("job_id", "attempt_id", "execution_id"):
        if body.get(key) != payload[key]:
            return False
    if body.get("contract_version") != "1.0" or body.get("state") not in {"accepted", "running"}:
        return False

    location = response.headers.get("Location")
    if not location:
        return False
    return urlparse(location).path == f"/v1/research-executions/{payload['execution_id']}"


def _build_prior_research(
    db_pool: ConnectionPool,
    conversation_id: UUID,
    previous_job_id: UUID | None,
) -> dict | None:
    """Build the optional prior_research context for research continuation (T2 S2).

    Returns None when previous_job_id is absent. Raises ResourceNotFoundError when
    the previous job does not exist, and BusinessRuleError when it belongs to a
    different conversation or has no finalized result artifact yet.
    """
    if previous_job_id is None:
        return None

    previous_job = get_research_job_by_id(pool=db_pool, job_id=previous_job_id)
    if previous_job is None:
        raise ResourceNotFoundError(
            "No se encontró la investigación previa o no pertenece al usuario."
        )
    if previous_job["conversation_id"] != conversation_id:
        raise BusinessRuleError(
            "La investigación previa debe pertenecer a la misma conversación."
        )

    previous_result = get_research_job_result(db_pool, previous_job_id)
    artifact = previous_result["result"] if previous_result else None
    report = artifact.get("report_jsonb") if artifact else None
    if not report:
        raise BusinessRuleError(
            "La investigación previa aún no tiene un resultado; no se puede profundizar."
        )

    evidence_count = report.get("evidence_count")
    if not isinstance(evidence_count, int):
        evidence_count = len(report.get("evidence") or [])

    return {
        "previous_job_id": str(previous_job_id),
        "executive_summary": report.get("executive_summary") or "",
        "findings": report.get("findings") or [],
        "scores": report.get("scores") or [],
        "limitations": report.get("limitations") or [],
        "evidence_count": evidence_count,
    }


def create_research_job_from_initial_request(
    db_pool: ConnectionPool,
    data_agent_client: DataAgentClient | None,
    conversation_id: UUID,
    user_id: UUID,
    market: str,
    target_segment: str,
    objective: str,
    geography: str | None,
    language: str,
    max_results_per_query: int,
    previous_job_id: UUID | None = None,
    research_type: str = "market_validation",
) -> dict:
    """Create an owner-scoped job, persist its attempt, and dispatch one Agent execution.

    An accepted dispatch starts a bounded background poller (start_research_polling)
    that persists the report via sync_research_job_with_agent.
    """
    conversation = get_conversation(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id,
    )
    if conversation is None:
        raise ResourceNotFoundError("No se encontró la conversación o no pertenece al usuario.")

    if data_agent_client is None:
        raise DataAgentConfigurationError("Data Agent client is not initialized.")
    data_agent_client.ensure_service_auth_configured()

    prior_research = _build_prior_research(db_pool, conversation_id, previous_job_id)

    request_json = {
        "market": market,
        "target_segment": target_segment,
        "objective": objective,
        "geography": geography,
        "language": language,
        "max_results_per_query": max_results_per_query,
        "research_type": research_type,
    }
    job = create_research_job(
        pool=db_pool,
        job_id=uuid4(),
        conversation_id=conversation_id,
        request_json=request_json,
        current_version=None,
    )

    attempt_id = uuid4()
    execution_id = uuid4()
    deadline_at = datetime.now(timezone.utc) + timedelta(minutes=15)
    payload = {
        "contract_version": "1.0",
        "job_id": str(job["id"]),
        "attempt_id": str(attempt_id),
        "execution_id": str(execution_id),
        "deadline_at": deadline_at.isoformat(timespec="seconds").replace("+00:00", "Z"),
        **request_json,
    }
    if prior_research is not None:
        payload["prior_research"] = prior_research
        # B6b: additive prior_decisions for continuation runs (absent on first
        # runs). Best-effort: a read failure is logged and the field omitted.
        try:
            payload["prior_decisions"] = get_recent_conversation_decisions(
                pool=db_pool, conversation_id=conversation_id
            )
        except Exception:  # noqa: BLE001 - continuation context is best-effort
            logger.exception("Prior decisions read failed for conversation %s", conversation_id)
        # T3/S4: additive validation_outcomes for continuation runs (absent on
        # first runs). Best-effort: a read failure is logged and the field omitted.
        try:
            payload["validation_outcomes"] = get_recent_validation_outcomes(
                pool=db_pool, conversation_id=conversation_id
            )
        except Exception:  # noqa: BLE001 - continuation context is best-effort
            logger.exception("Validation outcomes read failed for conversation %s", conversation_id)
    canonical_payload = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    request_digest = sha256(canonical_payload.encode("utf-8")).hexdigest()
    create_research_job_attempt(
        pool=db_pool,
        attempt_id=attempt_id,
        job_id=job["id"],
        attempt_no=1,
        agent_research_id=str(execution_id),
        request_digest=request_digest,
    )

    outcome = "accepted"
    error_message = None
    try:
        response = data_agent_client.submit_research_execution(
            payload,
            idempotency_key=str(execution_id),
        )
        if not _valid_accepted_response(response, payload):
            outcome = "unknown"
            error_message = "Agent response did not confirm the submitted execution identity."
    except httpx.HTTPStatusError as error:
        status_code = error.response.status_code
        # A conflict or server failure may follow durable acceptance; keep the stable ID for reconciliation.
        if status_code == 409 or status_code >= 500:
            outcome = "unknown"
            error_message = f"Agent dispatch outcome is uncertain (HTTP {status_code})."
        else:
            outcome = "rejected"
            error_message = f"Agent rejected the execution request (HTTP {status_code})."
    except httpx.HTTPError:
        outcome = "unknown"
        error_message = "Agent dispatch outcome is uncertain after a transport error."

    dispatch_state = record_initial_agent_dispatch(
        pool=db_pool,
        job_id=job["id"],
        attempt_id=attempt_id,
        outcome=outcome,
        error_message=error_message,
    )
    job["status"] = dispatch_state["job_status"]

    if dispatch_state["job_status"] == "researching":
        # Persist the report even if no client ever queries the job again.
        start_research_polling(
            db_pool=db_pool,
            data_agent_client=data_agent_client,
            job_id=job["id"],
        )

    return job


def _canonical_digest(payload: dict) -> str:
    """SHA-256 digest of the canonical JSON form (matches dispatch digest convention)."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()


def _mark_attempt_and_job_failed(db_pool: ConnectionPool, job: dict, attempt: dict, error_message: str) -> None:
    """Map a terminal Agent failure to attempt/job failed states (CAS-guarded)."""
    update_research_job_attempt_status(
        db_pool,
        attempt["id"],
        status="failed",
        current_status=attempt["status"],
        ended_at=datetime.now(timezone.utc),
        error_message=error_message,
    )
    update_research_job_status(
        db_pool,
        job["id"],
        status="failed",
        current_status=job["status"],
    )


def _mark_attempt_and_job_cancelled(db_pool: ConnectionPool, job: dict, attempt: dict, error_message: str) -> None:
    """Map an Agent-side cancellation to attempt failed + job cancelled (CAS-guarded).

    F5: a user-initiated cancel must settle the job as ``cancelled`` (not ``failed``),
    so the result is honest about why the research stopped.
    """
    update_research_job_attempt_status(
        db_pool,
        attempt["id"],
        status="failed",
        current_status=attempt["status"],
        ended_at=datetime.now(timezone.utc),
        error_message=error_message,
    )
    update_research_job_status(
        db_pool,
        job["id"],
        status="cancelled",
        current_status=job["status"],
    )


def _persist_candidates_best_effort(
    db_pool: ConnectionPool,
    job_id: UUID,
    attempt: dict,
    report: dict,
) -> None:
    """Persist report candidates (B8) without ever failing finalization.

    Soft-fail by design: the report blob remains the source of truth, so a
    persistence error is logged and swallowed.
    """
    candidates = report.get("candidates")
    if not candidates:
        return
    try:
        store_research_candidates(
            pool=db_pool,
            job_id=job_id,
            execution_id=attempt.get("agent_research_id"),
            candidates=candidates,
        )
    except Exception:  # noqa: BLE001 - candidate persistence must never fail finalization
        logger.exception(
            "Candidate persistence failed for job %s; report blob remains source of truth", job_id
        )


def sync_research_job_with_agent(
    db_pool: ConnectionPool,
    data_agent_client: DataAgentClient,
    job_id: UUID,
) -> dict:
    """Poll the Agent once for a job's live execution and persist its outcome.

    Maps contract-v1 execution states onto the approved ResearchFlow states:
    - succeeded -> atomic_finalize_attempt_result (attempt succeeded + immutable artifact + job review_required)
    - succeeded with a non-empty resource_request -> the same atomic finalization but the job
      settles as needs_clarification (research-human-in-the-loop S1: the agent asked the user
      for material; an empty/absent request keeps the normal flow unchanged)
    - failed/cancelled -> attempt and job failed
    - HTTP 404 -> reconciliation_required (execution not known to the Agent)
    - HTTP 410 -> failed (result retention expired before retrieval)
    - accepted/running/cancellation_requested -> no state change

    Transport errors and non-conforming responses never mutate state; they are
    retried on a later poll. Returns the freshest known job snapshot.
    """
    job = get_research_job_by_id(db_pool, job_id)
    if job is None:
        raise ResourceNotFoundError("No se encontró el ResearchJob solicitado.")

    if job["status"] not in _JOB_SYNCABLE_STATUSES:
        return job

    attempt = get_latest_research_job_attempt(db_pool, job_id)
    if attempt is None or attempt["status"] not in _LIVE_ATTEMPT_STATUSES:
        return job

    execution_id = attempt.get("agent_research_id")
    if not execution_id:
        return job

    try:
        response = data_agent_client.get_research_execution(execution_id)
    except (httpx.HTTPError, ValueError):
        # Transport problem: keep current state, retry on the next poll.
        return job

    if response.status_code == 404:
        transition_attempt_to_reconciliation(
            db_pool,
            attempt_id=attempt["id"],
            error_message="Agent execution not found while polling.",
        )
        return get_research_job_by_id(db_pool, job_id) or job

    if response.status_code == 410:
        _mark_attempt_and_job_failed(
            db_pool,
            job,
            attempt,
            "Agent result retention expired before retrieval (EXECUTION_RESULT_EXPIRED).",
        )
        return get_research_job_by_id(db_pool, job_id) or job

    if response.status_code != 200:
        return job

    try:
        body = response.json()
    except ValueError:
        return job

    if (
        not isinstance(body, dict)
        or body.get("contract_version") != "1.0"
        or str(body.get("execution_id")) != str(execution_id)
    ):
        # Non-conforming response: never mutate state from unverified payloads.
        return job

    state = body.get("state")

    if state == "succeeded":
        result = body.get("result")
        if isinstance(result, dict) and result:
            report_status = result.get("report_status")
            if report_status not in RESEARCH_ARTIFACT_REPORT_STATUSES:
                report_status = "completed"
            # research-human-in-the-loop S1: a non-empty resource_request diverts the
            # settled job to needs_clarification; absent/empty/malformed requests keep
            # the normal review_required flow byte-for-byte.
            resource_request = result.get("resource_request")
            items = (
                resource_request.get("items")
                if isinstance(resource_request, dict)
                else None
            )
            final_job_status = (
                "needs_clarification"
                if isinstance(items, list) and items
                else "review_required"
            )
            finalized = atomic_finalize_attempt_result(
                db_pool,
                attempt_id=attempt["id"],
                artifact_id=uuid4(),
                job_id=job["id"],
                report_jsonb=result,
                content_digest=_canonical_digest(result),
                new_version=(job["current_version"] or 0) + 1,
                schema_version=_REPORT_SCHEMA_VERSION,
                report_status=report_status,
                final_job_status=final_job_status,
            )
            if finalized:
                _persist_candidates_best_effort(db_pool, job["id"], attempt, result)
        else:
            _mark_attempt_and_job_failed(
                db_pool,
                job,
                attempt,
                "Agent reported success without a result payload.",
            )
        return get_research_job_by_id(db_pool, job_id) or job

    if state in ("failed", "cancelled"):
        error = body.get("error") if isinstance(body.get("error"), dict) else {}
        code = error.get("code") or str(state).upper()
        marker = (
            _mark_attempt_and_job_cancelled
            if state == "cancelled"
            else _mark_attempt_and_job_failed
        )
        marker(db_pool, job, attempt, f"Agent execution {state}: {code}")
        return get_research_job_by_id(db_pool, job_id) or job

    # accepted / running / cancellation_requested: still in flight.
    return job


# Job statuses from which a user-initiated cancel is a valid transition to ``cancelled``.
_CANCELLABLE_JOB_STATUSES = frozenset({"submitted", "researching", "needs_clarification"})


def dispatch_complement_research(
    db_pool: ConnectionPool,
    data_agent_client: DataAgentClient,
    job_id: UUID,
    user_id: UUID,
    material: str,
    current_status: str,
) -> dict:
    """Resume a ``needs_clarification`` job with user-pasted text material (S1).

    Creates a complement attempt on the same job (continuation model on the
    previous result artifact) carrying the material inside ``prior_research``,
    advances the job ``needs_clarification`` -> ``researching`` via CAS, and
    dispatches one Agent execution. An accepted dispatch starts the bounded
    poller that persists the regenerated report via sync_research_job_with_agent.

    Raises ``ResourceNotFoundError`` when the job/conversation is unknown,
    ``BusinessRuleError`` when the job is not awaiting clarification, has no
    finalized prior result, or the CAS loses the race, and
    ``DataAgentConfigurationError`` when the Agent client is unavailable.
    """
    job = get_research_job_by_id(db_pool, job_id)
    if job is None:
        raise ResourceNotFoundError("No se encontró el ResearchJob solicitado.")

    conversation = get_conversation(
        pool=db_pool,
        conversation_id=job["conversation_id"],
        user_id=user_id,
    )
    if conversation is None:
        raise ResourceNotFoundError("No se encontró la conversación o no pertenece al usuario.")

    if data_agent_client is None:
        raise DataAgentConfigurationError("Data Agent client is not initialized.")
    data_agent_client.ensure_service_auth_configured()

    if job["status"] != "needs_clarification":
        raise BusinessRuleError(
            "Solo se puede complementar una investigación en estado needs_clarification."
        )

    # Continuation context: the job's own finalized request report, plus the
    # user material the agent integrates when regenerating.
    prior_research = _build_prior_research(db_pool, job["conversation_id"], job["id"])
    prior_research["user_material"] = material

    attempts = get_research_job_attempts_for_job(db_pool, job_id)
    attempt_id = uuid4()
    execution_id = uuid4()
    deadline_at = datetime.now(timezone.utc) + timedelta(minutes=15)
    payload = {
        "contract_version": "1.0",
        "job_id": str(job["id"]),
        "attempt_id": str(attempt_id),
        "execution_id": str(execution_id),
        "deadline_at": deadline_at.isoformat(timespec="seconds").replace("+00:00", "Z"),
        **job["request_json"],
        "prior_research": prior_research,
    }
    canonical_payload = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    request_digest = sha256(canonical_payload.encode("utf-8")).hexdigest()
    create_research_job_attempt(
        pool=db_pool,
        attempt_id=attempt_id,
        job_id=job["id"],
        attempt_no=len(attempts) + 1,
        agent_research_id=str(execution_id),
        request_digest=request_digest,
    )

    # CAS advance BEFORE dispatch: a stale current_status never reaches the Agent.
    try:
        updated = update_research_job_status(
            db_pool,
            job["id"],
            status="researching",
            current_status=current_status,
        )
    except ValueError as exc:
        raise BusinessRuleError(str(exc))
    if not updated:
        raise BusinessRuleError(
            "El estado actual del job no coincide con current_status; reintentá con el estado vigente."
        )

    outcome = "accepted"
    error_message = None
    try:
        response = data_agent_client.submit_research_execution(
            payload,
            idempotency_key=str(execution_id),
        )
        if not _valid_accepted_response(response, payload):
            outcome = "unknown"
            error_message = "Agent response did not confirm the submitted execution identity."
    except httpx.HTTPStatusError as error:
        status_code = error.response.status_code
        # A conflict or server failure may follow durable acceptance; keep the stable ID for reconciliation.
        if status_code == 409 or status_code >= 500:
            outcome = "unknown"
            error_message = f"Agent dispatch outcome is uncertain (HTTP {status_code})."
        else:
            outcome = "rejected"
            error_message = f"Agent rejected the execution request (HTTP {status_code})."
    except httpx.HTTPError:
        outcome = "unknown"
        error_message = "Agent dispatch outcome is uncertain after a transport error."

    if outcome == "accepted":
        update_research_job_attempt_status(
            db_pool,
            attempt_id,
            status="running",
            current_status="prepared",
            started_at=datetime.now(timezone.utc),
        )
        # Persist the regenerated report even if no client ever queries the job again.
        start_research_polling(
            db_pool=db_pool,
            data_agent_client=data_agent_client,
            job_id=job["id"],
        )
    else:
        attempt_status = "failed" if outcome == "rejected" else "outcome_unknown"
        update_research_job_attempt_status(
            db_pool,
            attempt_id,
            status=attempt_status,
            current_status="prepared",
            ended_at=datetime.now(timezone.utc) if attempt_status == "failed" else None,
            error_message=error_message,
        )
        job_status = "failed" if outcome == "rejected" else "reconciliation_required"
        if not update_research_job_status(
            db_pool,
            job["id"],
            status=job_status,
            current_status="researching",
        ):
            logger.warning(
                "Complement job status CAS miss for job %s; live state changed concurrently", job_id
            )

    return get_research_job_by_id(db_pool, job_id) or job


class ResearchCancellationError(RuntimeError):
    """Raised when the Agent cannot honour a cancellation request (maps to HTTP 502)."""


def cancel_research_job(
    db_pool: ConnectionPool,
    data_agent_client: DataAgentClient,
    job_id: UUID,
) -> dict:
    """Cancel a live research job: push the cancel to the Agent and settle the job.

    Only jobs in a cancellable status with a live Agent attempt can be cancelled.
    Maps the Agent response onto backend states:
    - 200/202 -> attempt failed + job ``cancelled`` (CAS-guarded).
    - 404     -> attempt reconciliation (Agent no longer tracks the execution).
    - other   -> ``ResearchCancellationError`` (honest failure, no state change).

    Raises ``ResourceNotFoundError`` when the job is unknown and ``BusinessRuleError``
    when the job is not cancellable or the CAS loses the race.
    """
    job = get_research_job_by_id(db_pool, job_id)
    if job is None:
        raise ResourceNotFoundError("No se encontró el ResearchJob solicitado.")

    if job["status"] not in _CANCELLABLE_JOB_STATUSES:
        raise BusinessRuleError(
            "La investigación no se puede cancelar en su estado actual."
        )

    attempt = get_latest_research_job_attempt(db_pool, job_id)
    if (
        attempt is None
        or attempt["status"] not in _LIVE_ATTEMPT_STATUSES
        or not attempt.get("agent_research_id")
    ):
        raise BusinessRuleError("La investigación no tiene una ejecución activa cancelable.")

    try:
        response = data_agent_client.cancel_research_execution(attempt["agent_research_id"])
    except (httpx.HTTPError, ValueError) as exc:
        raise ResearchCancellationError(
            "El agente de investigación no está disponible para cancelar."
        ) from exc

    if response.status_code in (200, 202):
        update_research_job_attempt_status(
            db_pool,
            attempt["id"],
            status="failed",
            current_status=attempt["status"],
            ended_at=datetime.now(timezone.utc),
            error_message="Cancelled by user.",
        )
        updated = update_research_job_status(
            db_pool,
            job["id"],
            status="cancelled",
            current_status=job["status"],
        )
        if not updated:
            raise BusinessRuleError(
                "El estado del job cambió concurrentemente; la cancelación no se aplicó."
            )
        return get_research_job_by_id(db_pool, job_id) or job

    if response.status_code == 404:
        transition_attempt_to_reconciliation(
            db_pool,
            attempt_id=attempt["id"],
            error_message="Agent execution not found while cancelling.",
        )
        return get_research_job_by_id(db_pool, job_id) or job

    raise ResearchCancellationError(
        f"El agente de investigación rechazó la cancelación (HTTP {response.status_code})."
    )


def poll_research_execution_until_terminal(
    db_pool: ConnectionPool,
    data_agent_client: DataAgentClient,
    job_id: UUID,
    interval_seconds: float = 5.0,
    max_polls: int = 240,
    sleep=time.sleep,
) -> dict | None:
    """Poll a job's Agent execution until the job reaches a terminal state.

    Bounded by max_polls (default 240 polls x 5s ≈ 20 minutes, beyond the
    15-minute execution deadline). Unexpected errors abort the loop; per-poll
    transport issues are handled inside sync_research_job_with_agent.
    """
    job = None
    for _ in range(max_polls):
        job = sync_research_job_with_agent(db_pool, data_agent_client, job_id)
        if job["status"] in _JOB_TERMINAL_STATUSES:
            return job
        sleep(interval_seconds)
    return job


def start_research_polling(
    db_pool: ConnectionPool,
    data_agent_client: DataAgentClient,
    job_id: UUID,
) -> threading.Thread:
    """Launch a bounded daemon thread that polls until the job settles.

    Keeps report persistence independent of any client querying the job.
    Failures are logged and stop the loop; they never crash the service.
    """

    def _run() -> None:
        try:
            poll_research_execution_until_terminal(db_pool, data_agent_client, job_id)
        except Exception:  # noqa: BLE001 - a poller must never kill the service
            logger.exception("Research polling failed for job %s", job_id)

    thread = threading.Thread(target=_run, name=f"research-poll-{job_id}", daemon=True)
    thread.start()
    return thread


def get_research_job_result(db_pool: ConnectionPool, job_id: UUID) -> dict | None:
    """Assemble the retrievable result view: job + attempts + current artifact."""
    job = get_research_job_by_id(db_pool, job_id)
    if job is None:
        return None
    attempts = get_research_job_attempts_for_job(db_pool, job_id)
    artifact = None
    if job["current_version"]:
        artifact = get_research_artifact_version(db_pool, job_id, job["current_version"])
    return {"job": job, "attempts": attempts, "result": artifact}
