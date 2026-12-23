"""Authenticated ExecutorJob routes: submit, list, status/result, product PDF, and gate-2 decisions.

Mirrors the research_jobs route pattern adapted to the executor domain:

- POST /executor-jobs validates conversation ownership (via the service), persists
  a job + attempt, dispatches the executor brief to the Data Agent executor, and
  starts a bounded background poller that finalizes the product atomically.
- GET /executor-jobs?conversation_id=... lists owner-scoped job summaries, newest first.
- GET /executor-jobs/{job_id} returns owner-scoped state with attempt history and the
  finalized product artifact, lazily synchronized with the Agent.
- GET /executor-jobs/{job_id}/product renders the LATEST artifact version
  (product_jsonb) into a sellable PDF (cover, table of contents, body, ficha
tecnica) and returns it as an attachment download. The render is a pure read of
  stored data (no side effect).
- GET /executor-jobs/{job_id}/product-bundle mirrors the product route but ships
  the ZIP bundle (producto.pdf + imagenes/ + bonuses/ + README.txt) as an
  attachment download (T5, spec S2).
- GET /executor-jobs/{job_id}/product-bundle-files lists the bundle members with
  preview kinds (pdf/image/text) and sizes (spec S5).
- GET /executor-jobs/{job_id}/product-bundle-file?path= serves one bundle member
  inline for preview; the path must be an exact archive member (no traversal).
- POST /executor-jobs/{job_id}/product-chat answers questions about the product
  and applies valid agent-proposed changes as a new artifact version (T5/T6).
- POST /executor-jobs/{job_id}/decisions records the gate-2 review decision
  (approved/rejected) for the job's current artifact version: a CAS status
  transition followed by the decision row.
- GET /executor-jobs/{job_id}/decisions lists the recorded decisions.
"""

import io
import json
import re
import unicodedata
import zipfile
from uuid import UUID, uuid4

import logging
from fastapi import APIRouter, Depends, Request, HTTPException, Response, status, Body, Query
from typing import Any

from app.api.dependencies import get_current_user
from app.repositories.conversation_repository import get_conversation
from app.repositories.executor_job_repository import (
    create_executor_decision,
    get_decision_for_version,
    get_executor_artifact_version,
    get_executor_decisions_for_job,
    get_executor_job_attempts_for_job,
    get_executor_jobs_by_conversation_id,
    get_executor_job_by_id,
    get_latest_executor_artifact_version,
    update_executor_job_status,
)
from app.schemas.executor_job import (
    ExecutorDecisionResponse,
    ExecutorDecisionSubmitRequest,
    ExecutorJobInitialCreateRequest,
    ExecutorJobResponse,
    ExecutorJobStatusResponse,
    ProductChatResponse,
)
from app.services.executor_job_service import (
    create_executor_job_from_initial_request,
    sync_executor_job_with_agent,
)
from app.services.product_builder import build_product_pdf
from app.services.product_bundle import build_product_bundle
from app.services.product_chat_service import (
    MAX_PRODUCT_CHAT_MESSAGE_CHARS,
    send_product_message,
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


def _slugify(text: str) -> str:
    """Normalize a product title to an ASCII, filename-safe slug."""
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized).strip("-").lower()
    return slug or "producto"


def _product_base_name(product_jsonb: dict, job_id: UUID) -> str:
    """Derive the filename stem from the artifact title, falling back to the job id."""
    spec = (product_jsonb or {}).get("spec") or {}
    title = str(spec.get("title") or "").strip()
    return _slugify(title) if title else f"producto-{job_id}"


def _product_filename(product_jsonb: dict, job_id: UUID) -> str:
    """Derive a download filename from the artifact title, falling back to the job id."""
    return f"{_product_base_name(product_jsonb, job_id)}.pdf"


def _as_product_dict(product_jsonb: Any) -> dict:
    """Accept the artifact payload as a dict or a JSON string (jsonb driver variance)."""
    if isinstance(product_jsonb, str):
        return json.loads(product_jsonb)
    return product_jsonb or {}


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


@router.get("/{job_id}/product")
def download_executor_product(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> Response:
    """Render the finalized artifact into a sellable PDF and return it as a download.

    Owner-scoped via ``_require_owned_job``. The PDF is built deterministically from
    the LATEST artifact version's ``product_jsonb`` (cover, table of contents, body
    sections, ficha tecnica) by ``product_builder``; the render is a pure read of
    stored data with no side effect, so it is a GET. The latest version is queried
    directly (not ``current_version``) so the viewer always shows the freshest
    product even when the job pointer lags behind. The executor's honest content
    warnings (e.g. declared recipe count below the promised count) are surfaced in
    the ficha, never fabricated away.
    """
    db_pool = request.app.state.db_pool
    _require_owned_job(request, job_id, current_user)

    artifact = get_latest_executor_artifact_version(db_pool, job_id)
    if artifact is None or not artifact.get("product_jsonb"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "business_rule_violation",
                "message": "El job no tiene un artefacto finalizado para generar el producto.",
            },
        )

    product_jsonb = _as_product_dict(artifact["product_jsonb"])
    try:
        pdf_bytes = build_product_pdf(product_jsonb)
    except Exception:
        logger.exception("Product PDF build failed for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "internal_error", "message": "No se pudo generar el PDF del producto."},
        )

    filename = _product_filename(product_jsonb, job_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{job_id}/product-bundle")
def download_executor_product_bundle(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> Response:
    """Render the finalized artifact into the ZIP product bundle and download it.

    Mirrors ``download_executor_product``: owner-scoped via ``_require_owned_job``,
    built from the LATEST artifact version's ``product_jsonb``, 409 when there is
    no finished artifact, 500 on build failure. The bundle (``producto.pdf``,
    ``imagenes/``, ``bonuses/``, ``README.txt``) is a pure read of stored data;
    stock image fetches degrade to None without an API key or on network trouble
    (see ``app.services.stock_images``), so the build never fails on image issues.
    """
    db_pool = request.app.state.db_pool
    _require_owned_job(request, job_id, current_user)

    artifact = get_latest_executor_artifact_version(db_pool, job_id)
    if artifact is None or not artifact.get("product_jsonb"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "business_rule_violation",
                "message": "El job no tiene un artefacto finalizado para generar el producto.",
            },
        )

    product_jsonb = _as_product_dict(artifact["product_jsonb"])
    bundle_bytes = _bundle_bytes(product_jsonb, job_id)

    filename = f"{_product_base_name(product_jsonb, job_id)}-bundle.zip"
    return Response(
        content=bundle_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


_BUNDLE_FILE_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "image": "image/jpeg",
    "text": "text/plain; charset=utf-8",
}


def _bundle_file_kind(path: str) -> str:
    """Preview kind for a bundle member: pdf, image, or text (by extension)."""
    lowered = path.lower()
    if lowered.endswith(".pdf"):
        return "pdf"
    if lowered.endswith((".jpg", ".jpeg", ".png")):
        return "image"
    return "text"


def _bundle_bytes(product_jsonb: dict, job_id: UUID) -> bytes:
    """Build the ZIP bundle; map any build failure to a 500 (shared by the
    bundle download and the preview routes)."""
    try:
        return build_product_bundle(product_jsonb)
    except Exception:
        logger.exception("Product bundle build failed for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "internal_error", "message": "No se pudo generar el paquete ZIP del producto."},
        )


def _finalized_product_jsonb(request: Request, job_id: UUID, current_user: dict) -> dict:
    """Owner-scoped artifact fetch for the preview routes (404/409 rules)."""
    _require_owned_job(request, job_id, current_user)
    artifact = get_latest_executor_artifact_version(request.app.state.db_pool, job_id)
    if artifact is None or not artifact.get("product_jsonb"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "business_rule_violation",
                "message": "El job no tiene un artefacto finalizado para generar el producto.",
            },
        )
    return _as_product_dict(artifact["product_jsonb"])


@router.get("/{job_id}/product-bundle-files")
def list_executor_product_bundle_files(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """List the files inside the product bundle with preview metadata (spec S5).

    Mirrors ``download_executor_product_bundle``'s ownership and business rules
    (404/409/500). The bundle is rebuilt per request; stock images are disk-cached
    (``app.services.stock_images``), so repeat previews are cheap. Each member
    reports ``path``, ``kind`` (pdf/image/text) and ``size`` in bytes.
    """
    product_jsonb = _finalized_product_jsonb(request, job_id, current_user)
    bundle_bytes = _bundle_bytes(product_jsonb, job_id)
    with zipfile.ZipFile(io.BytesIO(bundle_bytes)) as archive:
        files = [
            {"path": info.filename, "kind": _bundle_file_kind(info.filename), "size": info.file_size}
            for info in archive.infolist()
        ]
    return {"files": files}


@router.get("/{job_id}/product-bundle-file")
def get_executor_product_bundle_file(
    job_id: UUID,
    request: Request,
    file_path: str = Query(..., alias="path"),
    current_user: dict = Depends(get_current_user),
) -> Response:
    """Serve one bundle file inline for frontend preview (spec S5).

    ``path`` must be an exact member of the bundle (404 otherwise): the name is
    looked up in the archive, so path traversal cannot escape it. The content
    type follows the preview kind and the disposition is inline, so the frontend
    can embed PDFs in an iframe and images in an <img> via blob object URLs.
    """
    product_jsonb = _finalized_product_jsonb(request, job_id, current_user)
    bundle_bytes = _bundle_bytes(product_jsonb, job_id)
    with zipfile.ZipFile(io.BytesIO(bundle_bytes)) as archive:
        if file_path not in archive.namelist():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"error": "not_found", "message": "El archivo no pertenece al paquete del producto."},
            )
        content = archive.read(file_path)
    kind = _bundle_file_kind(file_path)
    filename = file_path.rsplit("/", 1)[-1]
    return Response(
        content=content,
        media_type=_BUNDLE_FILE_MEDIA_TYPES[kind],
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.post("/{job_id}/product-chat", response_model=ProductChatResponse)
def product_chat(
    job_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
    payload: dict = Body(...),
) -> dict[str, Any]:
    """Product chat (T5/T6): answer a question about the product, apply changes.

    Owner-scoped via ``_require_owned_job`` (404). The body ``{"message": str}`` is
    validated manually so every invalid body is a 400 (missing key, non-string,
    blank after stripping, or longer than ``MAX_PRODUCT_CHAT_MESSAGE_CHARS``).
    The job's latest artifact is loaded (409 when there is none); the reply is
    obtained through the same agent graph integration used by ``POST /chat``.
    Messages are not persisted (D3 revised: client-side in v1).

    A valid agent-proposed artifact is persisted as a new ``executor_artifact_versions``
    row (version = current + 1) with the job pointer advanced and the job status
    left untouched (D2: approved stays approved in v1). Invalid JSON, a shape
    violation, or an artifact too large for the context budget yield 200 with
    ``changed=False`` and an honest reply - never a fabricated or corrupted
    artifact. A DB failure while persisting an already validated artifact is a 500.
    """
    db_pool = request.app.state.db_pool
    job = _require_owned_job(request, job_id, current_user)

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_request", "message": "El cuerpo debe ser un objeto JSON."},
        )
    message = payload.get("message")
    if not isinstance(message, str):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_request", "message": "El campo 'message' debe ser un texto."},
        )
    message = message.strip()
    if not message:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_request", "message": "El mensaje no puede estar vacío."},
        )
    if len(message) > MAX_PRODUCT_CHAT_MESSAGE_CHARS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "invalid_request",
                "message": f"El mensaje no puede superar {MAX_PRODUCT_CHAT_MESSAGE_CHARS} caracteres.",
            },
        )

    artifact = get_latest_executor_artifact_version(db_pool, job_id)
    if artifact is None or not artifact.get("product_jsonb"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "business_rule_violation",
                "message": "El job no tiene un artefacto finalizado para chatear.",
            },
        )

    graph = request.app.state.graph
    if graph is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error": "agent_unavailable", "message": "El agente no está disponible."},
        )

    try:
        return send_product_message(db_pool, graph, job, artifact, message)
    except Exception:
        logger.exception("Product chat failed for job %s", job_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "internal_error", "message": "No se pudo procesar el mensaje del producto."},
        )


def _persist_executor_decision(
    db_pool, job_id, payload, artifact, current_user
) -> dict[str, Any]:
    """Persist the gate-2 decision row, mapping repository errors to HTTP status.

    Shared by the normal path (after the CAS transition) and the idempotent
    re-decision path (job already in the decided state). The repository precheck
    accepts a job that is already in the requested decided state, so this is safe
    to call for both.
    """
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
    return decision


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

    # Idempotent re-decision: the job is already in the requested decided state.
    # Decided states are terminal in EXECUTOR_VALID_TRANSITIONS, so re-running the
    # CAS transition would 409. Instead, return the recorded decision when present,
    # or persist it directly; the repository precheck accepts an already-decided job.
    if job["status"] == payload.decision:
        existing = get_decision_for_version(db_pool, job_id, payload.artifact_version_id)
        if existing is not None:
            return _map_decision(existing)
        return _map_decision(
            _persist_executor_decision(db_pool, job_id, payload, artifact, current_user)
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

    return _map_decision(
        _persist_executor_decision(db_pool, job_id, payload, artifact, current_user)
    )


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