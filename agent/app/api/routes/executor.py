"""Contract executor-execution endpoints (POST/GET/DELETE /v1/executor-executions).

Mirror of the research execution routes, adapted to the executor stage. Service-to-service
bearer auth reuses the research token loader (DATA_AGENT_SERVICE_BEARER_TOKEN). See
odd/tasks/executor-agent.md S4. DELETE cooperative cancellation per
odd/tasks/executor-high-impact.md S2 (the worker honors cancellation_requested at
section boundaries).
"""

from datetime import datetime, timezone
import hashlib
import json
import uuid

from fastapi import APIRouter, HTTPException, Request, Header, status
from fastapi.responses import JSONResponse

from app.services.executor_execution_store import (
    ExecutorExecutionStore,
    compute_idempotency_key_digest,
)
from app.api.routes.research import _get_service_token, constant_time_compare

executor_execution_router = APIRouter()

EXECUTOR_INSTANCE = "/v1/executor-executions"
MAX_REQUEST_BYTES = 64 * 1024
# E2E finding (job daec5951): a full recipe book needs ~28 min of content; the
# 30-min cap rejected the backend's 40-min deadline at claim time. 60 min keeps
# the runaway guard while leaving room for local-model throughput.
MAX_DEADLINE_MINUTES = 60


def _http_error(status_code: int, code: str, title: str, detail: str, instance: str, retryable: bool = False, **extra):
    payload = {
        "type": f"https://api.example.com/errors/{code.lower().replace('_', '-')}",
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": instance,
        "code": code,
        "retryable": retryable,
    }
    payload.update(extra)
    raise HTTPException(status_code=status_code, detail=payload)


def _require_bearer(request: Request, instance: str) -> None:
    token_bytes = _get_service_token()
    if not token_bytes:
        _http_error(
            status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED", "Unauthorized",
            "Service bearer token not configured (DATA_AGENT_SERVICE_BEARER_TOKEN env var required)",
            instance,
        )

    auth_header = request.headers.get("authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        _http_error(
            status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED", "Unauthorized",
            "Missing or invalid Authorization header (expected: Bearer <token>)",
            instance,
        )

    provided_token = auth_header[7:].encode("utf-8")
    if not constant_time_compare(provided_token, token_bytes):
        _http_error(
            status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED", "Unauthorized",
            "Invalid service bearer token",
            instance,
        )


def _get_store(request: Request, instance: str) -> ExecutorExecutionStore:
    store = getattr(request.app.state, "executor_execution_store", None)
    if store is None:
        _http_error(
            status.HTTP_503_SERVICE_UNAVAILABLE, "CAPACITY_UNAVAILABLE", "Capacity Unavailable",
            "Executor execution store not initialized",
            instance, retryable=True,
        )
    return store


def _parse_deadline(deadline_at_str: str, instance: str) -> datetime:
    try:
        deadline_at = datetime.fromisoformat(deadline_at_str.replace("Z", "+00:00"))
    except ValueError as e:
        _http_error(
            status.HTTP_400_BAD_REQUEST, "INVALID_REQUEST", "Invalid Request",
            f"Invalid deadline_at format: {str(e)}", instance,
        )

    now = datetime.now(timezone.utc)
    time_diff = deadline_at - now
    if time_diff.total_seconds() <= 0:
        _http_error(
            status.HTTP_400_BAD_REQUEST, "INVALID_REQUEST", "Invalid Request",
            "Deadline must be in the future", instance,
        )

    deadline_minutes = time_diff.total_seconds() / 60
    if deadline_minutes > MAX_DEADLINE_MINUTES:
        _http_error(
            status.HTTP_400_BAD_REQUEST, "INVALID_REQUEST", "Invalid Request",
            f"Deadline exceeds maximum of {MAX_DEADLINE_MINUTES} minutes (requested {deadline_minutes:.0f})", instance,
        )
    return deadline_at


@executor_execution_router.post("/v1/executor-executions")
async def create_executor_execution(
    request: Request,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
):
    """Create a new executor execution (POST /v1/executor-executions)."""
    _require_bearer(request, EXECUTOR_INSTANCE)

    body_bytes = await request.body()
    if len(body_bytes) > MAX_REQUEST_BYTES:
        _http_error(
            status.HTTP_413_CONTENT_TOO_LARGE, "PAYLOAD_TOO_LARGE", "Payload Too Large",
            f"Request exceeds {MAX_REQUEST_BYTES // 1024} KiB limit ({len(body_bytes)} bytes)",
            EXECUTOR_INSTANCE,
        )

    try:
        body_dict = json.loads(body_bytes.decode("utf-8"))
    except json.JSONDecodeError as e:
        _http_error(
            status.HTTP_400_BAD_REQUEST, "INVALID_REQUEST", "Invalid Request",
            f"Invalid JSON body: {str(e)}", EXECUTOR_INSTANCE,
        )

    if body_dict.get("contract_version") != "1.0":
        _http_error(
            status.HTTP_400_BAD_REQUEST, "UNSUPPORTED_CONTRACT_VERSION", "Unsupported Version",
            f"Unsupported contract_version: {body_dict.get('contract_version')}, expected '1.0'",
            EXECUTOR_INSTANCE,
        )

    execution_id = body_dict.get("execution_id")
    job_id = body_dict.get("job_id")
    attempt_id = body_dict.get("attempt_id")
    deadline_at_str = body_dict.get("deadline_at")
    brief = body_dict.get("brief")

    if not all([execution_id, job_id, attempt_id, deadline_at_str]) or not isinstance(brief, dict):
        _http_error(
            status.HTTP_400_BAD_REQUEST, "INVALID_REQUEST", "Invalid Request",
            "Missing required fields: execution_id, job_id, attempt_id, deadline_at, brief (object)",
            EXECUTOR_INSTANCE,
        )

    # Strict UUID validation: the store parses these as UUID bytes, so a non-UUID would
    # raise ValueError inside the store and surface as a 500. Reject malformed IDs here.
    for field_name, field_value in (
        ("execution_id", execution_id),
        ("job_id", job_id),
        ("attempt_id", attempt_id),
    ):
        try:
            uuid.UUID(hex=str(field_value))
        except (ValueError, TypeError):
            _http_error(
                status.HTTP_400_BAD_REQUEST, "INVALID_REQUEST", "Invalid Request",
                f"Field {field_name} must be a valid UUID",
                EXECUTOR_INSTANCE,
            )

    deadline_at = _parse_deadline(deadline_at_str, EXECUTOR_INSTANCE)

    if not idempotency_key:
        _http_error(
            status.HTTP_400_BAD_REQUEST, "INVALID_REQUEST", "Invalid Request",
            "Missing required Idempotency-Key header", EXECUTOR_INSTANCE,
        )

    key_digest = compute_idempotency_key_digest(idempotency_key)
    store = _get_store(request, EXECUTOR_INSTANCE)

    existing = store.check_idempotency_key_exists(key_digest)
    if existing:
        existing_request_digest = existing.get("request_digest")
        existing_execution_id = existing.get("execution_id")
        existing_job_id = existing.get("job_id")
        existing_attempt_id = existing.get("attempt_id")

        body_json = json.dumps(body_dict, sort_keys=True, separators=(",", ":"))
        request_digest = hashlib.sha256(body_json.encode("utf-8")).hexdigest()

        if (request_digest == existing_request_digest and
            execution_id == existing_execution_id and
            job_id == existing_job_id and
            attempt_id == existing_attempt_id):
            return JSONResponse(
                status_code=status.HTTP_202_ACCEPTED,
                content={
                    "contract_version": "1.0",
                    "execution_id": existing_execution_id,
                    "job_id": existing_job_id,
                    "attempt_id": existing_attempt_id,
                    "state": existing.get("state", "queued"),
                    "created_at": existing["created_at"],
                    "deadline_at": existing["deadline_at"],
                },
                headers={"Location": f"{EXECUTOR_INSTANCE}/{existing_execution_id}"},
            )

        _http_error(
            status.HTTP_409_CONFLICT, "IDEMPOTENCY_CONFLICT", "Idempotency Conflict",
            f"Execution with Idempotency-Key already exists (execution_id={existing_execution_id}, state={existing['state']})",
            EXECUTOR_INSTANCE, retryable=False,
            existing_execution_id=existing_execution_id,
            existing_state=existing.get("state"),
        )

    if store.check_execution_id_exists(execution_id):
        _http_error(
            status.HTTP_409_CONFLICT, "INVALID_REQUEST", "Invalid Request",
            f"Execution ID {execution_id} already exists", EXECUTOR_INSTANCE,
        )

    collision = store.check_job_attempt_collision(job_id, attempt_id)
    if collision:
        _http_error(
            status.HTTP_409_CONFLICT, "IDEMPOTENCY_CONFLICT", "Idempotency Conflict",
            f"Execution with (job_id={job_id}, attempt_id={attempt_id}) already exists",
            EXECUTOR_INSTANCE, retryable=False,
            existing_execution_id=collision["execution_id"],
            existing_state=collision["state"],
        )

    try:
        created = store.create_execution(
            execution_id=execution_id,
            job_id=job_id,
            attempt_id=attempt_id,
            idempotency_key=idempotency_key,
            request_body=body_dict,
            deadline_at=deadline_at,
        )
    except RuntimeError as e:
        _http_error(
            status.HTTP_500_INTERNAL_SERVER_ERROR, "INTERNAL_ERROR", "Internal Server Error",
            f"Database error: {str(e)}", EXECUTOR_INSTANCE, retryable=True,
        )

    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "contract_version": "1.0",
            "execution_id": created["execution_id"],
            "job_id": created["job_id"],
            "attempt_id": created["attempt_id"],
            "state": "queued",
            "created_at": created["created_at"],
            "deadline_at": created["deadline_at"],
        },
        headers={"Location": f"{EXECUTOR_INSTANCE}/{created['execution_id']}"},
    )


@executor_execution_router.get("/v1/executor-executions/{execution_id}")
async def get_executor_execution(request: Request, execution_id: str):
    """Poll executor execution state (GET /v1/executor-executions/{execution_id})."""
    instance = f"{EXECUTOR_INSTANCE}/{execution_id}"
    _require_bearer(request, instance)

    store = _get_store(request, instance)

    try:
        execution = store.get_execution(execution_id)
    except ValueError:
        _http_error(
            status.HTTP_404_NOT_FOUND, "NOT_FOUND", "Not Found",
            f"Execution {execution_id} not found (invalid format)", instance,
        )

    if not execution:
        _http_error(
            status.HTTP_404_NOT_FOUND, "NOT_FOUND", "Not Found",
            f"Execution {execution_id} not found", instance,
        )

    current_time = datetime.now(timezone.utc)
    execution, was_purged = store.enforce_expiry_and_create_tombstone(execution_id, current_time)

    if was_purged:
        _http_error(
            status.HTTP_410_GONE, "EXECUTION_RESULT_EXPIRED", "Execution Result Expired",
            f"Full result retention horizon has expired for execution_id={execution_id}.", instance,
        )

    response_data = {
        "contract_version": "1.0",
        "execution_id": execution["execution_id"],
        "job_id": execution["job_id"],
        "attempt_id": execution["attempt_id"],
        "state": execution["state"],
        "created_at": execution["created_at"],
        "deadline_at": execution["deadline_at"],
    }

    if execution.get("started_at"):
        response_data["started_at"] = execution["started_at"]
    if execution.get("ended_at"):
        response_data["ended_at"] = execution["ended_at"]

    # S3 (odd/tasks/executor-high-impact.md): real-time progress, exposed only when
    # the row carries it (migration 007 applied and a node has reported).
    if execution.get("current_node"):
        response_data["current_node"] = execution["current_node"]
    if execution.get("node_updated_at"):
        response_data["node_updated_at"] = execution["node_updated_at"]

    if execution["state"] == "succeeded" and execution.get("result_body"):
        response_data["result"] = execution["result_body"]

    if execution["state"] in ("failed", "cancelled") and execution.get("error_code"):
        # S10 (odd/tasks/executor-quality-wave-2.md): source the message from the
        # persisted error_body (canonical JSON {"code", "message"}, TEXT column) so
        # the failure detail crosses the wire to the backend; fall back to the
        # previous synthesized string for pre-change rows, NULL bodies, or
        # unparsable content (the GET never breaks on a malformed body).
        persisted_message = None
        error_body = execution.get("error_body")
        if isinstance(error_body, dict):
            persisted_message = error_body.get("message")
        elif isinstance(error_body, str) and error_body.strip():
            try:
                parsed = json.loads(error_body)
                if isinstance(parsed, dict):
                    persisted_message = parsed.get("message")
            except ValueError:
                persisted_message = None
        if isinstance(persisted_message, str) and persisted_message.strip():
            message = persisted_message
        else:
            message = f"Execution {execution['state']}: {execution['error_code']}"
        response_data["error"] = {
            "code": execution["error_code"],
            "message": message,
            "retryable": False,
        }

    return JSONResponse(status_code=200, content=response_data)


@executor_execution_router.delete("/v1/executor-executions/{execution_id}")
async def cancel_executor_execution(request: Request, execution_id: str):
    """Request cooperative cancellation of an executor execution.

    Mirrors the research DELETE convention: bearer auth, 404 for unknown executions,
    200 unchanged for terminal states, 202 once the cancellation request is recorded.
    Strict UUID validation maps to 400 INVALID_REQUEST (the executor POST convention),
    so a malformed id never reaches the store. See odd/tasks/executor-high-impact.md S2.
    """
    instance = f"{EXECUTOR_INSTANCE}/{execution_id}"
    _require_bearer(request, instance)

    try:
        uuid.UUID(hex=str(execution_id))
    except (ValueError, TypeError):
        _http_error(
            status.HTTP_400_BAD_REQUEST, "INVALID_REQUEST", "Invalid Request",
            "Field execution_id must be a valid UUID", instance,
        )

    store = _get_store(request, instance)

    try:
        execution = store.get_execution(execution_id)
    except ValueError:
        _http_error(
            status.HTTP_404_NOT_FOUND, "NOT_FOUND", "Not Found",
            f"Execution {execution_id} not found (invalid format)", instance,
        )

    if not execution:
        _http_error(
            status.HTTP_404_NOT_FOUND, "NOT_FOUND", "Not Found",
            f"Execution {execution_id} not found", instance,
        )

    # Terminal executions cannot be cancelled: report the current state unchanged (200).
    # request_cancellation itself never raises a conflict, so no 409 path exists here.
    if execution["state"] in ("succeeded", "failed", "cancelled"):
        response_data = {
            "contract_version": "1.0",
            "execution_id": execution["execution_id"],
            "job_id": execution["job_id"],
            "attempt_id": execution["attempt_id"],
            "state": execution["state"],
            "created_at": execution["created_at"],
            "deadline_at": execution["deadline_at"],
        }
        if execution.get("started_at"):
            response_data["started_at"] = execution["started_at"]
        return JSONResponse(status_code=200, content=response_data)

    success, updated = store.request_cancellation(execution_id)

    response_data = {
        "contract_version": "1.0",
        "execution_id": updated["execution_id"],
        "job_id": updated["job_id"],
        "attempt_id": updated["attempt_id"],
        "state": updated["state"],
        "created_at": updated["created_at"],
        "deadline_at": updated["deadline_at"],
    }
    if updated.get("started_at"):
        response_data["started_at"] = updated["started_at"]

    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content=response_data,
    )