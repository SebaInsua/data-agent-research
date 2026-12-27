"""Pydantic schemas for ResearchFlow persistence models (approved design).

This module defines validation and serialization schemas for ResearchJob,
ResearchJobAttempt, ResearchArtifactVersion, and ResearchDecision entities.
All validators enforce the same constraints as the database CHECK constraints.

Approved ResearchFlow Model (Defect fixes applied):
- ResearchJob: conversation_id, request_json, status, current_version (nullable), timestamps
- ResearchJobAttempt: attempt_no, agent_research_id (unique), request_digest, timing/error metadata  
- ResearchArtifactVersion: version, schema_version, report_status, report_jsonb (immutable), content_digest (64-hex)
- ResearchDecision: approved/rejected, artifact_version_id (UUID FK binding), actor_user_id, decision_digest

Defect 1: current_version nullable initially
Defect 2: Strict transition map, require expected status for updates  
Defect 3: Artifact immutable - no update API
Defect 4: Decision binds to UUID artifact_version_id, validates job/artifact match
Defect 5: Input validation before SQL (JSONB, hex digests, boundaries)
Defect 6: Repository doesn't claim FK enforcement (DB DDL handles this)
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


# Approved ResearchJob states
RESEARCH_JOB_STATUSES = (
    "submitted",
    "researching",
    "needs_clarification",
    "review_required",
    "approved",
    "rejected",
    "failed",
    "reconciliation_required",
    "cancelled",
)

# Approved ResearchJobAttempt states
RESEARCH_JOB_ATTEMPT_STATUSES = (
    "prepared",
    "running",
    "outcome_unknown",
    "succeeded",
    "failed",
)

# Approved ResearchArtifactVersion report_status values
RESEARCH_ARTIFACT_REPORT_STATUSES = (
    "completed",
    "completed_with_warnings",
    "insufficient_evidence",
)

# Approved ResearchDecision types - BINARY only (not planner commands)
RESEARCH_DECISION_TYPES = ("approved", "rejected")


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
    status_type: str
) -> None:
    """Validate that a proposed state transition is allowed.

    STRICT MAP - no bypasses, all transitions require explicit path.
    Does not accept any status jump just because it's in the enum.
    Transition must follow defined allowed paths per approved design.
    """
    valid_transitions = {
        "job": {
            None: RESEARCH_JOB_STATUSES,
            "submitted": [
                "researching", "needs_clarification", "cancelled", "failed", "reconciliation_required"
            ],  # Direct review_required remains forbidden
            "researching": [
                "researching", 
                "needs_clarification", 
                "review_required", 
                "failed", 
                "reconciliation_required",
                "cancelled",  # F5: user-initiated cancel while research is running
            ],
            "needs_clarification": ["researching", "cancelled"],  # NO back to submitted
            "review_required": ["approved", "rejected", "researching"],
            "approved": [],  # Terminal state
            "rejected": [],  # Terminal state
            "failed": [],  # Terminal state (pending product policy)
            "reconciliation_required": ["researching", "review_required", "failed"],  # NO direct approved/rejected
            "cancelled": [],  # Terminal state
        },
        "attempt": {
            None: RESEARCH_JOB_ATTEMPT_STATUSES,
            "prepared": ["running", "failed", "outcome_unknown"],
            "running": ["succeeded", "failed", "outcome_unknown"],
            "succeeded": [],  # Terminal state
            "failed": ["prepared", "outcome_unknown"],
            "outcome_unknown": ["running", "succeeded", "failed"],  # Can restart to running
        },
    }
    
    allowed_next = valid_transitions.get(status_type, {}).get(current_status)
    if allowed_next is None:
        return  # Accept for initial creation
    
    if proposed_status not in allowed_next and proposed_status != current_status:
        raise ValueError(
            f"Invalid {status_type} status transition from '{current_status}' to '{proposed_status}'. "
            f"Allowed transitions: {allowed_next}"
        )



class ResearchJobInitialCreateRequest(BaseModel):
    """Schema for initial ResearchJob submission (first integration stage).
    
    Aligned with Data Agent's ResearchRequest:
    - market: length 2..200
    - target_segment: length 2..200  
    - objective: length 5..1000
    - geography: optional, max 120 chars
    - language: default 'es'
    - max_results_per_query: default 5, range 1..10
    - research_type: optional, default 'market_validation'; 'niche_discovery' enables autonomous niche discovery
    """
    
    conversation_id: UUID = Field(..., description="Associated conversation ID")
    market: str = Field(..., min_length=2, max_length=200, description="Target market domain")
    target_segment: str = Field(..., min_length=2, max_length=200, description="Target audience segment")
    objective: str = Field(..., min_length=5, max_length=1000, description="Research objective")
    geography: str | None = Field(default=None, max_length=120, description="Geographic region (optional)")
    language: str = Field(default="es", description="Language code (default 'es')")
    max_results_per_query: int = Field(default=5, ge=1, le=10, description="Max results per query (default 5, range 1..10)")
    previous_job_id: UUID | None = Field(default=None, description="Optional reference to a completed research job in the same conversation to deepen (research continuation)")
    research_type: Literal["market_validation", "niche_discovery"] = Field(
        default="market_validation",
        description="Research type: market_validation (default, existing behavior) or niche_discovery (autonomous profitable-niche ranking)",
    )


class ResearchJobCreateRequest(BaseModel):
    """Defect 1: current_version nullable initially."""
    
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


class ResearchJobResponse(BaseModel):
    job_id: UUID
    conversation_id: UUID
    request_json: dict[str, Any]
    status: Literal["submitted", "researching", "needs_clarification", "review_required", "approved", "rejected", "failed", "reconciliation_required", "cancelled"]
    current_version: int | None = Field(None)
    created_at: datetime
    updated_at: datetime


class ResearchJobUpdateRequest(BaseModel):
    """Defect 2: Requires expected current state. current_status is REQUIRED."""
    
    job_id: UUID
    status: Literal["submitted", "researching", "needs_clarification", "review_required", "approved", "rejected", "failed", "reconciliation_required", "cancelled"]
    current_status: str = Field(..., description="Required for transition validation")

    @field_validator("current_status")
    @classmethod
    def validate_current_status(cls, value):
        if value not in RESEARCH_JOB_STATUSES:
            raise ValueError(f"Invalid current_status: {value}")
        return value


class ResearchJobComplementRequest(BaseModel):
    """Request body to resume a ``needs_clarification`` job with user-pasted text (S1).

    Mirrors the CAS convention of ResearchJobUpdateRequest: ``current_status`` is
    the expected live job status; a stale value is a 409 conflict. The material is
    plain pasted text (zip flow deferred, no OCR in the pipeline).
    """

    material: str = Field(
        ..., min_length=1, max_length=5000,
        description="Texto pegado por el usuario para integrar en la investigación.",
    )
    current_status: str = Field(..., description="Required for CAS transition validation")

    @field_validator("material")
    @classmethod
    def validate_material(cls, value):
        if not value or not value.strip():
            raise ValueError("material cannot be empty")
        return value.strip()

    @field_validator("current_status")
    @classmethod
    def validate_current_status(cls, value):
        if value not in RESEARCH_JOB_STATUSES:
            raise ValueError(f"Invalid current_status: {value}")
        return value


class ResearchJobAttemptCreateRequest(BaseModel):
    """Defect 5: Validates digest before SQL."""
    
    job_id: UUID
    attempt_no: int = Field(..., ge=1)
    agent_research_id: str = Field(..., min_length=1)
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


class ResearchJobAttemptResponse(BaseModel):
    attempt_id: UUID
    job_id: UUID
    attempt_no: int
    agent_research_id: str
    request_digest: str
    status: Literal["prepared", "running", "outcome_unknown", "succeeded", "failed"]
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    error_message: str | None


class ResearchJobAttemptUpdateRequest(BaseModel):
    """Defect 2: Requires expected current state. current_status is REQUIRED."""
    
    attempt_id: UUID
    status: Literal["prepared", "running", "outcome_unknown", "succeeded", "failed"]
    current_status: str = Field(..., description="Required for transition validation")

    @field_validator("current_status")
    @classmethod
    def validate_current_status(cls, value):
        if value not in RESEARCH_JOB_ATTEMPT_STATUSES:
            raise ValueError(f"Invalid current_status: {value}")
        return value


class ResearchArtifactVersionCreateRequest(BaseModel):
    """Defect 3: Immutable artifact - no update API."""
    
    job_id: UUID
    attempt_id: UUID
    version: int = Field(..., ge=1)
    schema_version: str = Field(..., min_length=1)
    report_status: Literal["completed", "completed_with_warnings", "insufficient_evidence"]
    report_jsonb: dict[str, Any] = Field(..., min_length=1)
    content_digest: str = Field(..., min_length=64, max_length=64)

    @field_validator("version")
    @classmethod
    def validate_version(cls, value):
        if value <= 0:
            raise ValueError("must be greater than 0")
        return value

    @field_validator("report_jsonb")
    @classmethod
    def validate_report_jsonb(cls, value):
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


class ResearchArtifactVersionResponse(BaseModel):
    artifact_id: UUID
    job_id: UUID
    attempt_id: UUID
    version: int
    schema_version: str
    report_status: Literal["completed", "completed_with_warnings", "insufficient_evidence"]
    report_jsonb: dict[str, Any]
    content_digest: str
    created_at: datetime


class ResearchJobStatusResponse(BaseModel):
    """Retrievable ResearchJob view: current state, attempt history, and result artifact.

    `result` carries the immutable ResearchArtifactVersion (report JSONB) once the
    Agent execution succeeded and the report was finalized; NULL while in flight or failed.
    """

    job_id: UUID
    conversation_id: UUID
    request_json: dict[str, Any]
    status: Literal["submitted", "researching", "needs_clarification", "review_required", "approved", "rejected", "failed", "reconciliation_required", "cancelled"]
    current_version: int | None = Field(None)
    created_at: datetime
    updated_at: datetime
    attempts: list[ResearchJobAttemptResponse] = Field(default_factory=list)
    result: ResearchArtifactVersionResponse | None = None
    progress: dict[str, Any] | None = Field(
        None,
        description=(
            "Live Agent progress passthrough (F6 T3): the current research graph node and "
            "when it last changed. None when the Agent does not report it (older Agent or "
            "migration 006 not applied)."
        ),
    )


class ResearchCandidateResponse(BaseModel):
    """Scored candidate history row (B8 read path, T2/S4).

    Projection of a `research_candidates` row (migration 004) returned by the
    read-only candidate-history endpoints. The report blob remains the source
    of truth; this shape exposes the stored scored candidate for trend
    comparison across research runs. Nullable commercial metrics stay NULL
    when the report lacked them.
    """

    candidate_id: int
    job_id: UUID
    execution_id: str | None = None
    marketplace: str
    title_stem: str
    price: float | None = None
    currency: str | None = None
    sales_count: int | None = None
    reviews_count: int | None = None
    sellability: float
    validated_marketplaces: int
    multi_marketplace_validated: bool
    evidence_urls: list[str] = Field(default_factory=list)
    created_at: datetime


class ValidationOutcomeCreateRequest(BaseModel):
    """Request body to record a post-publish validation outcome (R7 loop, T2/S4).

    Keyed by (job_id from the path, marketplace, title_stem). The optional
    observed fields carry the real sales result fed back into research; they
    stay NULL until the outcome is observed.
    """

    marketplace: str = Field(..., description="Marketplace the item was published on.")
    title_stem: str = Field(..., description="Candidate title stem being validated.")
    outcome_sales: int | None = Field(default=None, description="Observed post-publish sales count (non-negative).")
    outcome_revenue: float | None = Field(default=None, description="Observed post-publish revenue (non-negative).")
    outcome_notes: str | None = Field(default=None, description="Free-form observation notes.")


class ValidationOutcomeResponse(BaseModel):
    """Stored validation outcome row (R7 loop read path, T2/S4).

    Projection of a `research_validation_outcomes` row (migration 005) returned
    by the validation-outcome endpoints. Nullable observed fields stay NULL
    until the outcome is observed. The candidates table remains the sellability
    source of truth; this shape exposes what actually happened after publish.
    """

    outcome_id: int
    job_id: UUID
    marketplace: str
    title_stem: str
    outcome_sales: int | None = None
    outcome_revenue: float | None = None
    outcome_notes: str | None = None
    recorded_at: datetime


class ResearchDecisionCreateRequest(BaseModel):
    """Defect 4: Binds to UUID artifact_version_id, not numeric version.
    Defect 6: idempotency_key is now UUID type.

    Approved model fields:
    - decision: approved/rejected (binary only)
    - content_digest: stored artifact digest match
    - idempotency_key: unique UUID for this decision insert
    """
    
    job_id: UUID
    artifact_version_id: UUID = Field(..., description="UUID FK binding")
    decision: Literal["approved", "rejected"]  # Binary decision (not planner commands)
    actor_user_id: UUID
    content_digest: str = Field(..., min_length=64, max_length=64)  # Must match artifact
    idempotency_key: UUID = Field(..., description="UUID for idempotency")
    comment: str | None = Field(default=None)

    @field_validator("content_digest")
    @classmethod
    def validate_content_digest(cls, value):
        """Must be exactly 64 hex characters matching artifact content."""
        if len(value) != 64:
            raise ValueError("must be exactly 64 hexadecimal characters")
        try:
            int(value.strip(), 16)
        except ValueError:
            raise ValueError("must contain only hexadecimal characters (0-9, a-f)")
        return value


class ResearchDecisionResponse(BaseModel):
    decision_id: UUID
    job_id: UUID
    artifact_version_id: UUID
    decision: Literal["approved", "rejected"]  # Binary decision
    actor_user_id: UUID
    content_digest: str  # Stored artifact digest (for verification)
    idempotency_key: UUID  # UUID key for this decision insert
    comment: str | None
    created_at: datetime
