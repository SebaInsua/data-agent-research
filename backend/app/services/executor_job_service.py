"""Service operations for ExecutorFlow orchestration (F2 T5).

Mirrors the ResearchFlow job service, adapted to the executor domain:

- An accepted dispatch starts a bounded background poller
  (``start_executor_polling``) that persists the product via
  ``sync_executor_job_with_agent``.
- Job status ``executing`` replaces ``researching``; there is no
  ``needs_clarification`` (the executor does not converse).
- The attempt column is ``agent_execution_id``; the artifact content column is
  ``product_jsonb`` and ``report_status`` only allows ``completed`` /
  ``completed_with_warnings`` (derived from the product's warnings/errors).
- Polling is bounded: 5.0s interval x 240 polls (~20 min) > the 15-min Agent
  deadline, so the poller always observes a terminal state.
"""

import json
import os
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
from psycopg_pool import ConnectionPool

from app.repositories.conversation_repository import get_conversation
from app.repositories.executor_job_repository import (
    EXECUTOR_ARTIFACT_REPORT_STATUSES,
    atomic_finalize_attempt_result,
    create_executor_job,
    create_executor_job_attempt,
    get_executor_job_by_id,
    get_latest_executor_job_attempt,
    get_unresolved_attempts,
    record_initial_agent_dispatch,
    transition_attempt_to_reconciliation,
    update_executor_job_attempt_status,
    update_executor_job_status,
)
from app.core.exceptions import ResourceNotFoundError
from app.services.data_agent_client import DataAgentClient, DataAgentConfigurationError

logger = logging.getLogger(__name__)

# Job states from which a poll/sync may still observe an Agent transition.
_JOB_SYNCABLE_STATUSES = frozenset({"submitted", "executing", "reconciliation_required"})

# Job states that end polling (the review gate and every terminal state).
_JOB_TERMINAL_STATUSES = frozenset(
    {"review_required", "approved", "rejected", "failed", "cancelled"}
)

# Attempt states that represent an in-flight Agent execution.
_LIVE_ATTEMPT_STATUSES = frozenset({"running", "outcome_unknown"})

_REPORT_SCHEMA_VERSION = "1.0"


def _canonical_digest(payload: dict) -> str:
    """SHA-256 digest of the canonical JSON form (dispatch digest convention)."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()


def _valid_accepted_response(response: httpx.Response, payload: dict) -> bool:
    """Confirm the Agent 202 echoed the exact submitted execution identity.

    The executor route returns ``state`` ``queued`` (or ``running`` once
    claimed); anything else is not a confirmed submission.
    """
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
    if body.get("contract_version") != "1.0":
        return False
    if body.get("state") not in ("queued", "running"):
        return False
    location = response.headers.get("Location")
    if not location:
        return False
    if urlparse(location).path != f"/v1/executor-executions/{payload['execution_id']}":
        return False
    return True


def _derive_report_status(product: dict) -> str:
    """Honest report status from the product's own warnings/errors.

    The executor product carries no ``report_status`` field, so degradation is
    reflected here: any warning or error yields ``completed_with_warnings``.
    """
    report_status = (
        "completed_with_warnings"
        if (product.get("warnings") or product.get("errors"))
        else "completed"
    )
    if report_status not in EXECUTOR_ARTIFACT_REPORT_STATUSES:
        return "completed"
    return report_status


def _mark_attempt_and_job_failed(db_pool, job, attempt, error_message) -> None:
    """CAS-transition both the attempt and the job to ``failed``."""
    now = datetime.now(timezone.utc)
    update_executor_job_attempt_status(
        pool=db_pool,
        attempt_id=attempt["id"],
        status="failed",
        current_status=attempt["status"],
        ended_at=now,
        error_message=error_message,
    )
    update_executor_job_status(
        pool=db_pool,
        job_id=job["id"],
        status="failed",
        current_status=job["status"],
    )


def create_executor_job_from_initial_request(
    db_pool: ConnectionPool,
    data_agent_client: DataAgentClient | None,
    conversation_id: UUID,
    user_id: UUID,
    executor_brief: dict,
) -> dict:
    """Create an owner-scoped executor job, persist its attempt, and dispatch one Agent execution.

    An accepted dispatch starts a bounded background poller (``start_executor_polling``)
    that persists the product via ``sync_executor_job_with_agent``.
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

    # The brief is persisted as-is (top-level concept/mvp_scope) and dispatched
    # under the Agent's contract key ``brief``.
    request_json = executor_brief
    job = create_executor_job(
        pool=db_pool,
        job_id=uuid4(),
        conversation_id=conversation_id,
        request_json=request_json,
        current_version=None,
    )

    attempt_id = uuid4()
    execution_id = uuid4()
    # The agent accepts deadlines up to 60 minutes (MAX_DEADLINE_MINUTES);
    # the default keeps the historical 15-minute budget when
    # EXECUTOR_JOB_DEADLINE_MINUTES is unset.
    deadline_minutes = int(os.getenv("EXECUTOR_JOB_DEADLINE_MINUTES", "15"))
    deadline_at = datetime.now(timezone.utc) + timedelta(minutes=deadline_minutes)
    payload = {
        "contract_version": "1.0",
        "job_id": str(job["id"]),
        "attempt_id": str(attempt_id),
        "execution_id": str(execution_id),
        "deadline_at": deadline_at.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "brief": executor_brief,
    }
    request_digest = _canonical_digest(payload)
    create_executor_job_attempt(
        pool=db_pool,
        attempt_id=attempt_id,
        job_id=job["id"],
        attempt_no=1,
        agent_execution_id=str(execution_id),
        request_digest=request_digest,
    )

    outcome = "accepted"
    error_message = None
    try:
        response = data_agent_client.submit_executor_execution(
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

    if dispatch_state["job_status"] == "executing":
        # Persist the product even if no client ever queries the job again.
        start_executor_polling(
            db_pool=db_pool,
            data_agent_client=data_agent_client,
            job_id=job["id"],
        )

    return job


def sync_executor_job_with_agent(db_pool: ConnectionPool, data_agent_client: DataAgentClient, job_id: UUID) -> dict:
    """Perform a single Agent poll and persist any observed transition.

    Never mutates from unverified payloads (contract/identity mismatch) or on
    transport problems; those return the job unchanged.
    """
    job = get_executor_job_by_id(pool=db_pool, job_id=job_id)
    if job is None:
        raise ResourceNotFoundError("No se encontró el job del ejecutor.")

    if job["status"] not in _JOB_SYNCABLE_STATUSES:
        return job

    attempt = get_latest_executor_job_attempt(pool=db_pool, job_id=job_id)
    if attempt is None or attempt["status"] not in _LIVE_ATTEMPT_STATUSES:
        return job

    execution_id = attempt.get("agent_execution_id")
    if not execution_id:
        return job

    try:
        response = data_agent_client.get_executor_execution(execution_id)
    except (httpx.HTTPError, ValueError):
        return job

    if response.status_code == 404:
        transition_attempt_to_reconciliation(
            pool=db_pool,
            attempt_id=attempt["id"],
            error_message="Agent execution not found while polling.",
        )
        return get_executor_job_by_id(pool=db_pool, job_id=job_id)

    if response.status_code == 410:
        _mark_attempt_and_job_failed(
            db_pool, job, attempt,
            "Agent result retention expired before retrieval (EXECUTION_RESULT_EXPIRED).",
        )
        return get_executor_job_by_id(pool=db_pool, job_id=job_id)

    if response.status_code != 200:
        return job

    try:
        body = response.json()
    except ValueError:
        return job

    if not isinstance(body, dict):
        return job
    if body.get("contract_version") != "1.0":
        return job
    if str(body.get("execution_id")) != str(execution_id):
        return job

    state = body.get("state")

    if state == "succeeded":
        result = body.get("result")
        if isinstance(result, dict) and result:
            atomic_finalize_attempt_result(
                pool=db_pool,
                attempt_id=attempt["id"],
                artifact_id=uuid4(),
                job_id=job["id"],
                product_jsonb=result,
                content_digest=_canonical_digest(result),
                new_version=(job["current_version"] or 0) + 1,
                schema_version=_REPORT_SCHEMA_VERSION,
                report_status=_derive_report_status(result),
            )
            return get_executor_job_by_id(pool=db_pool, job_id=job_id)
        _mark_attempt_and_job_failed(
            db_pool, job, attempt,
            "Agent reported success without a result payload.",
        )
        return get_executor_job_by_id(pool=db_pool, job_id=job_id)

    if state in ("failed", "cancelled"):
        error = body.get("error")
        error = error if isinstance(error, dict) else {}
        code = error.get("code") or str(state).upper()
        # S10 (odd/tasks/executor-quality-wave-2.md): surface the Agent's error
        # message alongside the code when present, so the persisted failure detail
        # (not just the code) reaches the attempt's error_message.
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            detail = f"Agent execution {state} [{code}]: {message.strip()}"
        else:
            detail = f"Agent execution {state}: {code}"
        _mark_attempt_and_job_failed(db_pool, job, attempt, detail)
        return get_executor_job_by_id(pool=db_pool, job_id=job_id)

    # queued / running / cancellation_requested: nothing durable to persist yet.
    return job


def poll_executor_execution_until_terminal(
    db_pool: ConnectionPool,
    data_agent_client: DataAgentClient,
    job_id: UUID,
    interval_seconds: float = 5.0,
    max_polls: int = 240,
    sleep=time.sleep,
) -> dict | None:
    """Poll the Agent until the job reaches a terminal state or the budget is exhausted.

    240 x 5.0s ~= 20 min, which exceeds the 15-min Agent deadline, so the poller
    always observes a terminal state before giving up.
    """
    job = None
    for _ in range(max_polls):
        job = sync_executor_job_with_agent(db_pool, data_agent_client, job_id)
        if job is None:
            return None
        if job.get("status") in _JOB_TERMINAL_STATUSES:
            return job
        sleep(interval_seconds)
    return job


def recover_unresolved_executor_jobs(db_pool: ConnectionPool, data_agent_client: DataAgentClient) -> int:
    """Startup re-sweep of unresolved executor attempts (S12).

    Odd/tasks/executor-quality-wave-2.md S12: the per-job poller is a daemon thread,
    so a backend restart leaves every in-flight job without a poller; lazy sync on
    GET was the only recovery path, and a job nobody queries stayed 'executing'
    forever. This re-syncs each unresolved attempt's job (running / outcome_unknown)
    against the Agent once. A per-job failure is logged and skipped; it never breaks
    the sweep. Returns the number of jobs synced.
    """
    attempts = get_unresolved_attempts(pool=db_pool)
    synced = 0
    seen_job_ids = set()
    for attempt in attempts:
        job_id = attempt["job_id"]
        key = str(job_id)
        if key in seen_job_ids:
            # One sync per job: sync_executor_job_with_agent resolves the job's
            # latest attempt, so sibling attempts of the same job need no second pass.
            continue
        seen_job_ids.add(key)
        try:
            sync_executor_job_with_agent(db_pool, data_agent_client, job_id)
            synced += 1
        except Exception:
            logger.exception("Startup recovery sync failed for job %s", job_id)
    return synced


def start_executor_polling(db_pool: ConnectionPool, data_agent_client: DataAgentClient, job_id: UUID) -> threading.Thread:
    """Spawn a daemon thread that polls the job until it reaches a terminal state."""

    def _run():
        try:
            poll_executor_execution_until_terminal(db_pool, data_agent_client, job_id)
        except Exception:  # noqa: BLE001 - a poller must never crash the process
            logger.exception("Executor polling failed for job %s", job_id)

    thread = threading.Thread(target=_run, name=f"executor-poll-{job_id}", daemon=True)
    thread.start()
    return thread