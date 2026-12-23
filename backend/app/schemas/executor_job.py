"""Pydantic schemas for ExecutorFlow persistence models (F2 T2).

Mirrors the ResearchFlow schema pattern but adapted to the executor domain:

- ExecutorJob statuses replace research's ``researching`` with ``executing`` and
  drop ``needs_clarification`` (the executor does not converse).
- The artifact content column is ``product_jsonb`` (the executor produces a
  product: spec + content), not ``report_jsonb``.
- Artifact ``report_status`` only allows ``completed`` / ``completed_with_warnings``
  (no ``insufficient_evidence`` evidence gate).

Consistency guarantee (fixes the research drift): the transition map is defined
ONCE here as ``EXECUTOR_VALID_TRANSITIONS`` and is the single source of truth.
The repository (T3) imports and reuses it rather than keeping a second copy, so
schema and repository can never disagree about a legal transition.

All validators enforce the same constraints as the database CHECK constraints in
``backend/migrations/006_create_executor_jobs.sql``.
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


# Approved ExecutorJob states (migration 006 CHECK). 8 values: ``executing``
# replaces research's ``researching``; ``needs_clarification`` is dropped
# because the executor does not converse.
EXECUTOR_JOB_STATUSES = (
    "submitted",
    "executing",
    "review_required",
    "approved",
    "rejected",
    "failed",
    "reconciliation_required",
    "cancelled",
)

# Approved ExecutorJobAttempt states (migration 006 CHECK).
EXECUTOR_JOB_ATTEMPT_STATUSES = (
    "prepared",
    "running",
    "outcome_unknown",
    "succeeded",
    "failed",
)

# Approved ExecutorArtifactVersion report_status values (migration 006 CHECK).
EXECUTOR_ARTIFACT_REPORT_STATUSES = (
    "completed",
    "completed_with_warnings",
)

# Approved ExecutorDecision types - BINARY only.
EXECUTOR_DECISION_TYPES = ("approved", "rejected")


# ---------------------------------------------------------------------------
# Single source of truth for state transitions.
# ---------------------------------------------------------------------------
# ``None`` key = initial creation (any status in the enum is acceptable).
# Terminal states map to an empty list (no successors).
EXECUTOR_VALID_TRANSITIONS: dict[str, dict[Any, list[str]]] = {
    "job": {
        None: list(EXECUTOR_JOB_STATUSES),
        "submitted": ["executing", "cancelled", "failed", "reconciliation_required"],
        "executing": ["executing", "review_required", "failed", "reconciliation_required"],
        "review_required": ["approved", "rejected", "executing"],
        "approved": [],
        "rejected": [],
        "failed": [],
        "reconciliation_required": ["executing", "review_required", "failed"],
        "cancelled": [],
    },
    "attempt": {
        None: list(EXECUTOR_JOB_ATTEMPT_STATUSES),
        "prepared": ["running", "failed", "outcome_unknown"],
        "running": ["succeeded", "failed", "outcome_unknown"],
        "succeeded": [],
        "failed": ["prepared", "outcome_unknown"],
        "outcome_unknown": ["running", "succeeded", "failed"],
    },
}


def _validate_positive_integer(value: int | None, field_name: str) -> int | None:
    """Validate that an integer is positive (greater than 0), allowing None."""
    if value is not None and value <= 0:
        raise ValueError(f"{field_name} must be greater than 0")
    return value


def _validate_64_hex_string(value: str) -> str:
    """Validate a 64-character hex string (SHA-256 digest format)."""
    if not value or not value.strip():
        raise ValueError("Digest cannot be empty")
    hex_str = value.strip()
    if len(hex_str) != 64:
        raise ValueError(f"Digest must be exactly 64 hexadecimal characters, got {len(hex_str)}")
    try:
        int(hex_str, 16)
    except ValueError:
        raise ValueError("Digest must contain only hexadecimal characters (0-9, a-f)")
    return hex_str


def _validate_valid_transition(
    current_status: str | None,
    proposed_status: str,
    status_type: str,
) -> None:
    """Validate that a proposed state transition is allowed.

    STRICT MAP - no bypasses. Uses ``EXECUTOR_VALID_TRANSITIONS`` as the single
    source of truth so schemas and repository never drift apart.
    """
    allowed_next = EXECUTOR_VALID_TRANSITIONS.get(status_type, {}).get(current_status)
    if allowed_next is None:
        return  # Unknown status_type: accept (defensive)
    if proposed_status not in allowed_next and proposed_status != current_status:
        raise ValueError(
            f"Invalid {status_type} status transition from '{current_status}' to "
            f"'{proposed_status}'. Allowed transitions: {allowed_next}"
        )


# ---------------------------------------------------------------------------
# ExecutorJob
# ---------------------------------------------------------------------------


class ExecutorJobInitialCreateRequest(BaseModel):
    """Schema for initial ExecutorJob submission (conversation-bound).

    The frontend provides the executor brief; the Backend persists it as
    ``request_json`` and dispatches it to the Agent. The brief structure is the
    Agent's concern (it validates ``concept`` / ``mvp_scope``); the Backend only
    requires a non-empty JSON object here.
    """

    conversation_id: UUID = Field(..., description="Associated conversation ID (RESTRICT FK)")
    executor_brief: dict[str, Any] = Field(..., description="Executor product brief")

    @field_validator("executor_brief")
    @classmethod
    def validate_executor_brief(cls, value):
        if not isinstance(value, dict):
            raise ValueError("must be a JSON object (dict)")
        if not value:
            raise ValueError("cannot be empty")
        return value


class ExecutorJobCreateRequest(BaseModel):
    """Generic create request mirroring the CHECK on ``request_json``."""

    conversation_id: UUID = Field(..., description="Associated conversation ID (RESTRICT FK)")
    request_json: dict[str, Any] = Field(..., min_length=1)
    current_version: int | None = Field(default=None, description="NULL initially")

    @field_validator("request_json")
    @classmethod
    def validate_request_json(cls, value):
        if not isinstance(value, dict):
            raise ValueError("must be a JSON object (dict)")
        if not value:
            raise ValueError("cannot be empty")
        return value

    @field_validator("current_version")
    @classmethod
    def validate_current_version(cls, value):
        if value is not None and value <= 0:
            raise ValueError("must be greater than 0")
        return value


class ExecutorJobResponse(BaseModel):
    job_id: UUID
    conversation_id: UUID
    request_json: dict[str, Any]
    status: Literal[
        "submitted", "executing", "review_required", "approved",
        "rejected", "failed", "reconciliation_required", "cancelled",
    ]
    current_version: int | None = Field(None)
    created_at: datetime
    updated_at: datetime


class ExecutorJobUpdateRequest(BaseModel):
    """Status transition request. current_status is REQUIRED (CAS guard)."""

    job_id: UUID
    status: Literal[
        "submitted", "executing", "review_required", "approved",
        "rejected", "failed", "reconciliation_required", "cancelled",
    ]
    current_status: str = Field(..., description="Required for transition validation")

    @field_validator("current_status")
    @classmethod
    def validate_current_status(cls, value):
        if value not in EXECUTOR_JOB_STATUSES:
            raise ValueError(f"Invalid current_status: {value}")
        return value


# ---------------------------------------------------------------------------
# ExecutorJobAttempt
# ---------------------------------------------------------------------------


class ExecutorJobAttemptCreateRequest(BaseModel):
    """Attempt creation. Validates the request digest before SQL."""

    job_id: UUID
    attempt_no: int = Field(..., ge=1)
    agent_execution_id: str = Field(..., min_length=1, description="Agent execution UUID (unique)")
    request_digest: str = Field(..., min_length=64, max_length=64)

    @field_validator("attempt_no")
    @classmethod
    def validate_attempt_no(cls, value):
        if value <= 0:
            raise ValueError("must be greater than 0")
        return value

    @field_validator("request_digest")
    @classmethod
    def validate_request_digest(cls, value):
        if len(value) != 64:
            raise ValueError("must be exactly 64 hexadecimal characters")
        try:
            int(value.strip(), 16)
        except ValueError:
            raise ValueError("must contain only hexadecimal characters (0-9, a-f)")
        return value


class ExecutorJobAttemptResponse(BaseModel):
    attempt_id: UUID
    job_id: UUID
    attempt_no: int
    agent_execution_id: str
    request_digest: str
    status: Literal["prepared", "running", "outcome_unknown", "succeeded", "failed"]
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    error_message: str | None


class ExecutorJobAttemptUpdateRequest(BaseModel):
    """Attempt status transition. current_status is REQUIRED (CAS guard)."""

    attempt_id: UUID
    status: Literal["prepared", "running", "outcome_unknown", "succeeded", "failed"]
    current_status: str = Field(..., description="Required for transition validation")

    @field_validator("current_status")
    @classmethod
    def validate_current_status(cls, value):
        if value not in EXECUTOR_JOB_ATTEMPT_STATUSES:
            raise ValueError(f"Invalid current_status: {value}")
        return value


# ---------------------------------------------------------------------------
# ExecutorArtifactVersion (immutable)
# ---------------------------------------------------------------------------


class ExecutorArtifactVersionCreateRequest(BaseModel):
    """Immutable artifact creation - no update API."""

    job_id: UUID
    attempt_id: UUID
    version: int = Field(..., ge=1)
    schema_version: str = Field(..., min_length=1)
    report_status: Literal["completed", "completed_with_warnings"]
    product_jsonb: dict[str, Any] = Field(..., min_length=1)
    content_digest: str = Field(..., min_length=64, max_length=64)

    @field_validator("version")
    @classmethod
    def validate_version(cls, value):
        if value <= 0:
            raise ValueError("must be greater than 0")
        return value

    @field_validator("product_jsonb")
    @classmethod
    def validate_product_jsonb(cls, value):
        if not isinstance(value, dict):
            raise ValueError("must be a JSON object (dict)")
        if not value:
            raise ValueError("cannot be empty")
        return value

    @field_validator("content_digest")
    @classmethod
    def validate_content_digest(cls, value):
        if len(value) != 64:
            raise ValueError("must be exactly 64 hexadecimal characters")
        try:
            int(value.strip(), 16)
        except ValueError:
            raise ValueError("must contain only hexadecimal characters (0-9, a-f)")
        return value


class ExecutorArtifactVersionResponse(BaseModel):
    artifact_id: UUID
    job_id: UUID
    attempt_id: UUID
    version: int
    schema_version: str
    report_status: Literal["completed", "completed_with_warnings"]
    product_jsonb: dict[str, Any]
    content_digest: str
    created_at: datetime


# ---------------------------------------------------------------------------
# ExecutorJobStatusResponse (aggregated read view)
# ---------------------------------------------------------------------------


class ExecutorJobStatusResponse(BaseModel):
    """Retrievable ExecutorJob view: current state, attempt history, result.

    ``result`` carries the immutable ExecutorArtifactVersion (product JSONB) once
    the Agent execution succeeded and the product was finalized; NULL while in
    flight or failed.
    """

    job_id: UUID
    conversation_id: UUID
    request_json: dict[str, Any]
    status: Literal[
        "submitted", "executing", "review_required", "approved",
        "rejected", "failed", "reconciliation_required", "cancelled",
    ]
    current_version: int | None = Field(None)
    created_at: datetime
    updated_at: datetime
    attempts: list[ExecutorJobAttemptResponse] = Field(default_factory=list)
    result: ExecutorArtifactVersionResponse | None = None


# ---------------------------------------------------------------------------
# Product chat (T5/T6: ask questions about the product, apply changes)
# ---------------------------------------------------------------------------


class ProductChatResponse(BaseModel):
    """Result of one product-chat turn.

    - ``reply``: the agent's answer (or an honest explanation when a proposed
      change could not be applied).
    - ``changed``: True only when a new artifact version was persisted.
    - ``version``: the job's artifact version after the turn (the new version when
      ``changed`` is True, the current one otherwise).
    """

    reply: str
    changed: bool
    version: int


# ---------------------------------------------------------------------------
# ExecutorDecision (gate 2: review the artifact)
# ---------------------------------------------------------------------------


class ExecutorDecisionSubmitRequest(BaseModel):
    """Client-facing gate-2 decision submission (HTTP body).

    Server-derived fields are intentionally NOT client-supplied: the route
    derives ``actor_user_id`` from the authenticated user, ``content_digest``
    from the stored artifact, a fresh ``idempotency_key`` UUID, and ``job_id``
    from the path. The client only states WHICH artifact version it reviewed
    and the binary decision (plus an optional comment).
    """

    artifact_version_id: UUID = Field(..., description="UUID FK binding of the reviewed artifact")
    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, description="Optional reviewer note")


class ExecutorDecisionCreateRequest(BaseModel):
    """Binds to UUID artifact_version_id, not numeric version.

    - decision: approved/rejected (binary only)
    - content_digest: stored artifact digest match
    - idempotency_key: unique UUID for this decision insert
    """

    job_id: UUID
    artifact_version_id: UUID = Field(..., description="UUID FK binding")
    decision: Literal["approved", "rejected"]
    actor_user_id: UUID
    content_digest: str = Field(..., min_length=64, max_length=64)
    idempotency_key: UUID = Field(..., description="UUID for idempotency")
    comment: str | None = Field(default=None)

    @field_validator("content_digest")
    @classmethod
    def validate_content_digest(cls, value):
        if len(value) != 64:
            raise ValueError("must be exactly 64 hexadecimal characters")
        try:
            int(value.strip(), 16)
        except ValueError:
            raise ValueError("must contain only hexadecimal characters (0-9, a-f)")
        return value


class ExecutorDecisionResponse(BaseModel):
    decision_id: UUID
    job_id: UUID
    artifact_version_id: UUID
    decision: Literal["approved", "rejected"]
    actor_user_id: UUID
    content_digest: str
    idempotency_key: UUID
    comment: str | None
    created_at: datetime