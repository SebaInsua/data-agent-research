from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import uuid

from fastapi import APIRouter, HTTPException, Request, Header, status
from fastapi.responses import JSONResponse
from app.schemas.research import (
    ResearchRequest,
    ResearchResponse,
)
from app.services.research_execution_store import (
    ResearchExecutionStore,
    compute_idempotency_key_digest,
)

# ==============================================================================
# Router for legacy /research/* endpoints (Preserved)
# ==============================================================================

legacy_router = APIRouter()


def _get_service_token() -> bytes | None:
    """Lazy load service bearer token on first use."""
    global _SERVICE_BEARER_TOKEN, _SERVICE_BEARER_TOKEN_BYTES
    if _SERVICE_BEARER_TOKEN is None:
        _SERVICE_BEARER_TOKEN = os.getenv("DATA_AGENT_SERVICE_BEARER_TOKEN")
        if _SERVICE_BEARER_TOKEN:
            _SERVICE_BEARER_TOKEN_BYTES = _SERVICE_BEARER_TOKEN.encode("utf-8")
        else:
            _SERVICE_BEARER_TOKEN_BYTES = None
    return _SERVICE_BEARER_TOKEN_BYTES


def constant_time_compare(a: bytes, b: bytes) -> bool:
    """Constant-time comparison to prevent timing attacks."""
    return hmac.compare_digest(a, b)


@legacy_router.post("/run", response_model=ResearchResponse)
async def run_research(request: ResearchRequest, http_request: Request):
    graph = getattr(http_request.app.state, "research_graph", None)
    if graph is None:
        raise HTTPException(status_code=503, detail="Research workflow no disponible.")
    # S1 (research-wave-7): el legacy /research/run no tiene idempotency key;
    # un thread_id fijo en el payload hacía que PostgresSaver acumulara estado
    # entre ejecuciones (evidencia re-mezclada y facts del checkpoint anterior
    # reapareciendo en reportes posteriores). Hilo de checkpoint fresco por
    # llamada; la respuesta conserva el thread_id original para correlación.
    config = {
        "configurable": {
            "thread_id": uuid.uuid4().hex,
            "checkpoint_ns": "research",
        }
    }
    result = await graph.ainvoke(request.model_dump(), config=config)
    return ResearchResponse(
        research_id=request.research_id,
        thread_id=request.thread_id,
        status=result.get("status", "unknown"),
        report=result.get("report"),
        errors=result.get("errors", []),
    )


async def check_request_size(request: Request, max_bytes: int = 64 * 1024) -> bytes | None:
    """Check raw HTTP body size before Pydantic decoding."""
    body_bytes = await request.body()
    if len(body_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail={
                "type": "https://api.example.com/errors/payload-too-large",
                "title": "Payload Too Large",
                "status": 413,
                "detail": f"Request exceeds {max_bytes // 1024} KiB limit ({len(body_bytes)} bytes)",
                "instance": "/v1/research-executions",
                "code": "PAYLOAD_TOO_LARGE",
                "retryable": False,
            }
        )
    return body_bytes


# ==============================================================================
# Router for contract v1.0 durable execution endpoints at ROOT /v1/...
# ==============================================================================

execution_router = APIRouter()

_SERVICE_BEARER_TOKEN = None
_SERVICE_BEARER_TOKEN_BYTES = None


@execution_router.post("/v1/research-executions")
async def create_research_execution(
    request: Request,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
):
    """Create new research execution (POST /v1/research-executions)."""
    token_bytes = _get_service_token()
    if not token_bytes:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "type": "https://api.example.com/errors/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Service bearer token not configured (DATA_AGENT_SERVICE_BEARER_TOKEN env var required)",
                "instance": "/v1/research-executions",
                "code": "UNAUTHORIZED",
                "retryable": False,
            }
        )

    auth_header = request.headers.get("authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "type": "https://api.example.com/errors/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Missing or invalid Authorization header (expected: Bearer <token>)",
                "instance": "/v1/research-executions",
                "code": "UNAUTHORIZED",
                "retryable": False,
            }
        )

    provided_token = auth_header[7:].encode("utf-8")
    if not constant_time_compare(provided_token, token_bytes):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "type": "https://api.example.com/errors/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Invalid service bearer token",
                "instance": "/v1/research-executions",
                "code": "UNAUTHORIZED",
                "retryable": False,
            }
        )

    body_bytes = await check_request_size(request, max_bytes=64 * 1024)

    try:
        body_dict = json.loads(body_bytes.decode("utf-8"))
    except json.JSONDecodeError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "type": "https://api.example.com/errors/invalid-request",
                "title": "Invalid Request",
                "status": 400,
                "detail": f"Invalid JSON body: {str(e)}",
                "instance": "/v1/research-executions",
                "code": "INVALID_REQUEST",
                "retryable": False,
            }
        )

    contract_version = body_dict.get("contract_version")
    if contract_version != "1.0":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "type": "https://api.example.com/errors/unsupported-contract-version",
                "title": "Unsupported Version",
                "status": 400,
                "detail": f"Unsupported contract_version: {contract_version}, expected '1.0'",
                "instance": "/v1/research-executions",
                "code": "UNSUPPORTED_CONTRACT_VERSION",
                "retryable": False,
            }
        )

    execution_id = body_dict.get("execution_id")
    job_id = body_dict.get("job_id")
    attempt_id = body_dict.get("attempt_id")
    deadline_at_str = body_dict.get("deadline_at")

    if not all([execution_id, job_id, attempt_id, deadline_at_str]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "type": "https://api.example.com/errors/invalid-request",
                "title": "Invalid Request",
                "status": 400,
                "detail": "Missing required fields: execution_id, job_id, attempt_id, deadline_at",
                "instance": "/v1/research-executions",
                "code": "INVALID_REQUEST",
                "retryable": False,
            }
        )

    try:
        deadline_at = datetime.fromisoformat(deadline_at_str.replace("Z", "+00:00"))
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "type": "https://api.example.com/errors/invalid-request",
                "title": "Invalid Request",
                "status": 400,
                "detail": f"Invalid deadline_at format: {str(e)}",
                "instance": "/v1/research-executions",
                "code": "INVALID_REQUEST",
                "retryable": False,
            }
        )

    now = datetime.now(timezone.utc)
    time_diff = deadline_at - now
    if time_diff.total_seconds() <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "type": "https://api.example.com/errors/invalid-request",
                "title": "Invalid Request",
                "status": 400,
                "detail": "Deadline must be in the future",
                "instance": "/v1/research-executions",
                "code": "INVALID_REQUEST",
                "retryable": False,
            }
        )

    deadline_minutes = time_diff.total_seconds() / 60
    if deadline_minutes > 30:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "type": "https://api.example.com/errors/invalid-request",
                "title": "Invalid Request",
                "status": 400,
                "detail": f"Deadline exceeds maximum of 30 minutes (requested {deadline_minutes:.0f})",
                "instance": "/v1/research-executions",
                "code": "INVALID_REQUEST",
                "retryable": False,
            }
        )

    if not idempotency_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "type": "https://api.example.com/errors/invalid-request",
                "title": "Invalid Request",
                "status": 400,
                "detail": "Missing required Idempotency-Key header per contract v1.0",
                "instance": "/v1/research-executions",
                "code": "INVALID_REQUEST",
                "retryable": False,
            }
        )

    key_digest = compute_idempotency_key_digest(idempotency_key)

    store = getattr(request.app.state, "research_execution_store", None)
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "type": "https://api.example.com/errors/capacity-unavailable",
                "title": "Capacity Unavailable",
                "status": 503,
                "detail": "Research execution store not initialized (PostgresSaver checkpointer required)",
                "instance": "/v1/research-executions",
                "code": "CAPACITY_UNAVAILABLE",
                "retryable": True,
            }
        )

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
                    "state": existing.get("state", "accepted"),
                    "created_at": existing["created_at"],
                    "deadline_at": existing["deadline_at"],
                },
                headers={"Location": f"/v1/research-executions/{existing_execution_id}"}
            )

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "type": "https://api.example.com/errors/idempotency-conflict",
                "title": "Idempotency Conflict",
                "status": 409,
                "detail": f"Execution with Idempotency-Key already exists (execution_id={existing_execution_id}, state={existing['state']})",
                "instance": "/v1/research-executions",
                "code": "IDEMPOTENCY_CONFLICT",
                "retryable": False,
                "existing_execution_id": existing_execution_id,
                "existing_state": existing.get("state"),
            }
        )

    if store.check_execution_id_exists(execution_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "type": "https://api.example.com/errors/invalid-request",
                "title": "Invalid Request",
                "status": 409,
                "detail": f"Execution ID {execution_id} already exists",
                "instance": "/v1/research-executions",
                "code": "INVALID_REQUEST",
                "retryable": False,
            }
        )

    collision = store.check_job_attempt_collision(job_id, attempt_id)
    if collision:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "type": "https://api.example.com/errors/idempotency-conflict",
                "title": "Idempotency Conflict",
                "status": 409,
                "detail": f"Execution with (job_id={job_id}, attempt_id={attempt_id}) already exists",
                "instance": "/v1/research-executions",
                "code": "IDEMPOTENCY_CONFLICT",
                "retryable": False,
                "existing_execution_id": collision["execution_id"],
                "existing_state": collision["state"],
            }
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
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "type": "https://api.example.com/errors/internal-error",
                "title": "Internal Server Error",
                "status": 500,
                "detail": f"Database error: {str(e)}",
                "instance": "/v1/research-executions",
                "code": "INTERNAL_ERROR",
                "retryable": True,
            }
        )

    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "contract_version": "1.0",
            "execution_id": created["execution_id"],
            "job_id": created["job_id"],
            "attempt_id": created["attempt_id"],
            "state": "accepted",
            "created_at": created["created_at"],
            "deadline_at": created["deadline_at"],
        },
        headers={"Location": f"/v1/research-executions/{created['execution_id']}"}
    )


@execution_router.get("/v1/research-executions/{execution_id}")
async def get_research_execution(request: Request, execution_id: str):
    """Poll research execution state (GET /v1/research-executions/{execution_id})."""
    token_bytes = _get_service_token()
    if not token_bytes:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "type": "https://api.example.com/errors/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Service bearer token not configured (DATA_AGENT_SERVICE_BEARER_TOKEN env var required)",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "UNAUTHORIZED",
                "retryable": False,
            }
        )

    auth_header = request.headers.get("authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "type": "https://api.example.com/errors/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Missing or invalid Authorization header (expected: Bearer <token>)",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "UNAUTHORIZED",
                "retryable": False,
            }
        )

    provided_token = auth_header[7:].encode("utf-8")
    if not constant_time_compare(provided_token, token_bytes):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "type": "https://api.example.com/errors/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Invalid service bearer token",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "UNAUTHORIZED",
                "retryable": False,
            }
        )

    store = getattr(request.app.state, "research_execution_store", None)
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "type": "https://api.example.com/errors/capacity-unavailable",
                "title": "Capacity Unavailable",
                "status": 503,
                "detail": "Research execution store not initialized (PostgresSaver checkpointer required)",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "CAPACITY_UNAVAILABLE",
                "retryable": True,
            }
        )

    try:
        execution = store.get_execution(execution_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "type": "https://api.example.com/errors/not-found",
                "title": "Not Found",
                "status": 404,
                "detail": f"Execution {execution_id} not found (invalid format)",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "NOT_FOUND",
                "retryable": False,
            }
        )

    if not execution:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "type": "https://api.example.com/errors/not-found",
                "title": "Not Found",
                "status": 404,
                "detail": f"Execution {execution_id} not found",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "NOT_FOUND",
                "retryable": False,
            }
        )

    current_time = datetime.now(timezone.utc)
    execution, was_purged = store.enforce_expiry_and_create_tombstone(execution_id, current_time)

    if was_purged:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={
                "type": "https://api.example.com/errors/execution-result-expired",
                "title": "Execution Result Expired",
                "status": 410,
                "detail": f"Full result retention horizon has expired for execution_id={execution_id}.",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "EXECUTION_RESULT_EXPIRED",
                "retryable": False,
            }
        )

    response_data = {
        "contract_version": "1.0",
        "execution_id": execution["execution_id"],
        "job_id": execution["job_id"],
        "attempt_id": execution["attempt_id"],
        "state": execution["state"],
        "created_at": execution["created_at"],
        "deadline_at": execution["deadline_at"],
        "progress": {
            "current_node": execution.get("current_node"),
            "node_updated_at": execution.get("node_updated_at"),
        },
    }

    if execution.get("started_at"):
        response_data["started_at"] = execution["started_at"]
    if execution.get("ended_at"):
        response_data["ended_at"] = execution["ended_at"]

    if execution["state"] == "succeeded" and execution.get("result_body"):
        response_data["result"] = execution["result_body"]

    if execution["state"] in ("failed", "cancelled") and execution.get("error_code"):
        response_data["error"] = {
            "code": execution["error_code"],
            "message": f"Execution {execution['state']}: {execution['error_code']}",
            "retryable": False,
        }

    return JSONResponse(status_code=200, content=response_data)


@execution_router.delete("/v1/research-executions/{execution_id}")
async def cancel_research_execution(request: Request, execution_id: str):
    """Request cooperative cancellation of research execution (DELETE /v1/research-executions/{execution_id})."""
    token_bytes = _get_service_token()
    if not token_bytes:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "type": "https://api.example.com/errors/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Service bearer token not configured (DATA_AGENT_SERVICE_BEARER_TOKEN env var required)",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "UNAUTHORIZED",
                "retryable": False,
            }
        )

    auth_header = request.headers.get("authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "type": "https://api.example.com/errors/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Missing or invalid Authorization header (expected: Bearer <token>)",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "UNAUTHORIZED",
                "retryable": False,
            }
        )

    provided_token = auth_header[7:].encode("utf-8")
    if not constant_time_compare(provided_token, token_bytes):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "type": "https://api.example.com/errors/unauthorized",
                "title": "Unauthorized",
                "status": 401,
                "detail": "Invalid service bearer token",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "UNAUTHORIZED",
                "retryable": False,
            }
        )

    store = getattr(request.app.state, "research_execution_store", None)
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "type": "https://api.example.com/errors/capacity-unavailable",
                "title": "Capacity Unavailable",
                "status": 503,
                "detail": "Research execution store not initialized (PostgresSaver checkpointer required)",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "CAPACITY_UNAVAILABLE",
                "retryable": True,
            }
        )

    try:
        execution = store.get_execution(execution_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "type": "https://api.example.com/errors/not-found",
                "title": "Not Found",
                "status": 404,
                "detail": f"Execution {execution_id} not found (invalid format)",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "NOT_FOUND",
                "retryable": False,
            }
        )

    if not execution:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "type": "https://api.example.com/errors/not-found",
                "title": "Not Found",
                "status": 404,
                "detail": f"Execution {execution_id} not found",
                "instance": f"/v1/research-executions/{execution_id}",
                "code": "NOT_FOUND",
                "retryable": False,
            }
        )

    is_terminal = execution["state"] in ("succeeded", "failed", "cancelled")
    if is_terminal:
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
        content=response_data
    )


# Backward compatibility: keep router alias for legacy code that imports it
router = legacy_router
