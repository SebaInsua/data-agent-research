"""Repository operations for ResearchFlow persistence (approved design).

This module provides psycopg-based database operations for ResearchJob,
ResearchJobAttempt, ResearchArtifactVersion, and ResearchDecision entities.

IMPORTANT: This repository has NO table-creation DDL methods.
Table creation is the responsibility of the separate T2 migration file.
All SQL queries use parameterized statements to prevent injection attacks.

Approved ResearchFlow Model:
- ResearchJob: conversation_id (RESTRICT), request_json, status, current_version (nullable)
- ResearchJobAttempt: attempt_no, agent_research_id (unique), request_digest (64-hex)
- ResearchArtifactVersion: version (positive), schema_version, report_status, report_jsonb, content_digest (64-hex) - IMMUTABLE
- ResearchDecision: approved/rejected, artifact_version_id (UUID FK binding), actor_user_id, idempotency_key

Constraints enforced by DB DDL (NOT repository):
- RESTRICT FKs for conversation, parent links, decision/version/actor relations
- One decision per version (unique constraint on job_id + artifact_version_id)
- Unique job/version combination (via UNIQUE INDEX)
- Unique job/attempt_no combination
- Unique agent_research_id (global uniqueness)

Note: Repository does NOT claim FK enforcement - DB DDL handles this.
Repository validates business logic and uses compare-and-set patterns.
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

# Rollback sentinel - raised after partial writes to trigger transaction rollback
# Never swallowed; caller must decide how to interpret post-rollback failure
class PartialWriteRollbackRequired(Exception):
    """Raised when a write has occurred but subsequent validation fails.
    
    Used to force exception-based rollback in psycopg context manager.
    Must be re-raised outside with_pool.context() to trigger full rollback.
    """
    pass


# Approved ResearchJob states - must match schema enum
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

# Approved ResearchDecision types - BINARY only
RESEARCH_DECISION_TYPES = ("approved", "rejected")


def _validate_valid_transition(
    current_status: str | None, 
    proposed_status: str, 
    status_type: str
) -> None:
    """Validate that a proposed state transition is allowed.
    
    STRICT MAP - no bypasses, all transitions require explicit path.
    Does not accept any status jump just because it's in the enum.
    Transition must follow defined allowed paths per approved design.
    Must validate current_status is provided for updates (not None).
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
            "reconciliation_required": ["researching", "review_required", "failed"],  # NO approved/rejected directly
            "cancelled": [],  # Terminal state
        },
        "attempt": {
            None: RESEARCH_JOB_ATTEMPT_STATUSES,
            "prepared": ["running", "failed", "outcome_unknown"],
            "running": ["succeeded", "failed", "outcome_unknown"],
            "succeeded": [],  # Terminal state
            "failed": ["outcome_unknown"],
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


def get_research_job_by_id(pool: ConnectionPool, job_id: UUID) -> dict | None:
    """Get a ResearchJob by its ID.
    
    Args:
        pool: Database connection pool
        job_id: Research job ID to look up
        
    Returns:
        Dict with job fields if found, None otherwise
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, conversation_id, request_json, status, current_version,
                   created_at, updated_at
            FROM research_jobs
            WHERE id = %s
            """,
            (job_id,),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def get_research_job_by_conversation_id(
    pool: ConnectionPool, 
    conversation_id: UUID
) -> list[dict]:
    """Get all ResearchJobs for a conversation.
    
    Args:
        pool: Database connection pool
        conversation_id: Conversation ID to filter by
        
    Returns:
        List of dicts with job fields
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, conversation_id, request_json, status, current_version,
                   created_at, updated_at
            FROM research_jobs
            WHERE conversation_id = %s
            ORDER BY created_at DESC
            """,
            (conversation_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


def create_research_job(
    pool: ConnectionPool,
    job_id: UUID,
    conversation_id: UUID,
    request_json: dict[str, Any],
    current_version: int | None = None,
) -> dict:
    """Create a new ResearchJob record.

    Defect 5 fix: Uses psycopg Jsonb wrapper for dict JSONB values.
    
    Args:
        pool: Database connection pool
        job_id: Unique identifier for the research job
        conversation_id: Associated conversation ID (RESTRICT FK)
        request_json: Normalized JSON request object (must be valid non-empty dict)
        current_version: Initial version number (NULL initially, default: None)
        
    Returns:
        Dict containing the created record's fields
        
    Raises:
        ValueError: If request_json is not a valid dict
    """
    if not isinstance(request_json, dict):
        raise ValueError("request_json must be a valid dict")
    if not request_json:
        raise ValueError("request_json cannot be empty")

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO research_jobs 
                (id, conversation_id, request_json, status, current_version)
            VALUES (%s, %s, %s, 'submitted', %s)
            RETURNING id, conversation_id, request_json, status, current_version,
                      created_at, updated_at
            """,
            (
                job_id,
                conversation_id,
                Jsonb(request_json),
                current_version),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def update_research_job_status(
    pool: ConnectionPool,
    job_id: UUID,
    status: str,
    current_status: str | None = None,
) -> bool:
    """Update a ResearchJob's status with transition validation.

    Defect 2 fix: Required expected current state for all updates.
    Uses compare-and-set SQL WHERE status = %s pattern (NOT COALESCE bypass).
    
    STRICT: Does NOT accept any status jump just because it is in enum.
    Must follow defined allowed transitions per approved design.
    Requires explicit current_status parameter to prevent bypass attacks.

    Args:
        pool: Database connection pool
        job_id: Research job ID to update
        status: New status value (must be valid and allowed transition)
        current_status: Current status for validation - REQUIRED for updates
        
    Returns:
        True if record was updated, False if not found or invalid
        
    Raises:
        ValueError: If transition is not allowed or current_status missing
    """
    # Defect 2 fix: current_status required for transitions (not optional bypass)
    if current_status is None:
        raise ValueError("current_status is required for status transitions")
    
    _validate_valid_transition(current_status, status, "job")
    
    if status not in RESEARCH_JOB_STATUSES:
        raise ValueError(f"Invalid research job status: {status}. "
                         f"Must be one of: {RESEARCH_JOB_STATUSES}")

    with pool.connection() as connection:
        # Defect 2 fix: CAS check without COALESCE bypass - exact match required
        cursor = connection.execute(
            """
            UPDATE research_jobs
            SET status = %s, updated_at = NOW()
            WHERE id = %s AND status = %s
            """,
            (status, job_id, current_status),
        )
        return cursor.rowcount > 0


def update_research_job_current_version(
    pool: ConnectionPool,
    job_id: UUID,
    new_version: int,
) -> bool:
    """Update a ResearchJob's current version.

    Requires matching artifact exists at (job_id, new_version),
    and only advances from NULL or lower value.

    Args:
        pool: Database connection pool
        job_id: Research job ID to update
        new_version: New version number (must exist as artifact)
        
    Returns:
        True if record was updated, False otherwise
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE research_jobs
            SET current_version = %s, updated_at = NOW()
            WHERE id = %s 
              AND (current_version IS NULL OR current_version < %s)
              AND EXISTS (
                SELECT 1 FROM research_artifact_versions
                WHERE job_id = %s AND version = %s
              )
            """,
            (new_version, job_id, new_version, job_id, new_version),
        )
        return cursor.rowcount > 0


def get_research_job_attempts_for_job(
    pool: ConnectionPool,
    job_id: UUID,
) -> list[dict]:
    """Get all ResearchJobAttempts for a given ResearchJob.

    Args:
        pool: Database connection pool
        job_id: Parent ResearchJob ID
        
    Returns:
        List of dicts with attempt fields, ordered by attempt_no ASC
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_no, agent_research_id, request_digest, 
                   status, created_at, updated_at, started_at, ended_at, error_message
            FROM research_job_attempts
            WHERE job_id = %s
            ORDER BY attempt_no ASC
            """,
            (job_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


def create_research_job_attempt(
    pool: ConnectionPool,
    attempt_id: UUID,
    job_id: UUID,
    attempt_no: int,
    agent_research_id: str,
    request_digest: str,
) -> dict:
    """Create a new ResearchJobAttempt record.

    Args:
        pool: Database connection pool
        attempt_id: Unique identifier for this attempt
        job_id: Parent ResearchJob ID (foreign key)
        attempt_no: Positive integer, unique per job
        agent_research_id: Unique globally across all jobs
        request_digest: 64-character hex digest of the request content
        
    Returns:
        Dict containing the created record's fields
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO research_job_attempts 
                (id, job_id, attempt_no, agent_research_id, request_digest, status)
            VALUES (%s, %s, %s, %s, %s, 'prepared')
            RETURNING id, job_id, attempt_no, agent_research_id, request_digest,
                      status, created_at, updated_at
            """,
            (attempt_id, job_id, attempt_no, agent_research_id, request_digest),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def get_attempt_by_agent_research_id(
    pool: ConnectionPool,
    agent_research_id: str,
) -> dict | None:
    """Get a ResearchJobAttempt by its unique agent_research_id.

    Args:
        pool: Database connection pool
        agent_research_id: Unique research task identifier
        
    Returns:
        Dict with attempt fields if found, None otherwise
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_no, agent_research_id, request_digest, 
                   status, created_at, updated_at, started_at, ended_at, error_message
            FROM research_job_attempts
            WHERE agent_research_id = %s
            """,
            (agent_research_id,),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def update_research_job_attempt_status(
    pool: ConnectionPool,
    attempt_id: UUID,
    status: str,
    current_status: str | None = None,
    started_at: datetime | None = None,
    ended_at: datetime | None = None,
    error_message: str | None = None,
) -> bool:
    """Update a ResearchJobAttempt's status with transition validation.

    Defect 2 fix: Required expected current state for all updates.
    Uses compare-and-set SQL WHERE status = %s pattern (NOT COALESCE bypass).

    Args:
        pool: Database connection pool
        attempt_id: Attempt ID to update
        status: New status value (must be valid and allowed transition)
        current_status: Current status for validation - REQUIRED for updates
        started_at: When running state began (if applicable)
        ended_at: When attempt completed (if applicable)
        error_message: Error message if failed (if applicable)
        
    Returns:
        True if record was updated, False otherwise
        
    Raises:
        ValueError: If transition is not allowed or current_status missing
    """
    # Defect 2 fix: current_status required for transitions (not optional bypass)
    if current_status is None:
        raise ValueError("current_status is required for status transitions")
    
    _validate_valid_transition(current_status, status, "attempt")
    
    if status not in RESEARCH_JOB_ATTEMPT_STATUSES:
        raise ValueError(f"Invalid research job attempt status: {status}. "
                         f"Must be one of: {RESEARCH_JOB_ATTEMPT_STATUSES}")

    with pool.connection() as connection:
        # Defect 2 fix: CAS check without COALESCE bypass - exact match required
        cursor = connection.execute(
            """
            UPDATE research_job_attempts
            SET status = %s,
                updated_at = NOW(),
                started_at = COALESCE(%s, started_at),
                ended_at = COALESCE(%s, ended_at),
                error_message = COALESCE(%s, error_message)
            WHERE id = %s AND status = %s
            """,
            (status, started_at, ended_at, error_message, attempt_id, current_status),
        )
        return cursor.rowcount > 0


def record_initial_agent_dispatch(
    pool: ConnectionPool,
    job_id: UUID,
    attempt_id: UUID,
    outcome: str,
    error_message: str | None = None,
) -> dict[str, str]:
    """Atomically map the initial Agent POST outcome to attempt and job states."""
    states = {
        "accepted": ("running", "researching"),
        "rejected": ("failed", "failed"),
        "unknown": ("outcome_unknown", "reconciliation_required"),
    }
    if outcome not in states:
        raise ValueError(f"Unsupported Agent dispatch outcome: {outcome}")

    attempt_status, job_status = states[outcome]
    with pool.connection() as connection:
        attempt_cursor = connection.execute(
            """
            UPDATE research_job_attempts
            SET status = %s,
                updated_at = NOW(),
                started_at = CASE WHEN %s = 'running' THEN COALESCE(started_at, NOW()) ELSE started_at END,
                ended_at = CASE WHEN %s = 'failed' THEN NOW() ELSE ended_at END,
                error_message = %s
            WHERE id = %s AND job_id = %s AND status = 'prepared'
            """,
            (attempt_status, attempt_status, attempt_status, error_message, attempt_id, job_id),
        )
        if attempt_cursor.rowcount != 1:
            raise ValueError("Initial Agent dispatch requires a prepared attempt for this job")

        job_cursor = connection.execute(
            """
            UPDATE research_jobs
            SET status = %s, updated_at = NOW()
            WHERE id = %s AND status = 'submitted'
            """,
            (job_status, job_id),
        )
        if job_cursor.rowcount != 1:
            raise ValueError("Initial Agent dispatch requires a submitted research job")

    return {"attempt_status": attempt_status, "job_status": job_status}


def get_latest_research_job_attempt(
    pool: ConnectionPool,
    job_id: UUID,
) -> dict | None:
    """Get the most recent ResearchJobAttempt for a given ResearchJob.

    Args:
        pool: Database connection pool
        job_id: Parent ResearchJob ID
        
    Returns:
        Dict with attempt fields if found, None otherwise
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_no, agent_research_id, request_digest, 
                   status, created_at, updated_at, started_at, ended_at, error_message
            FROM research_job_attempts
            WHERE job_id = %s
            ORDER BY attempt_no DESC
            LIMIT 1
            """,
            (job_id,),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def get_research_artifact_version(
    pool: ConnectionPool,
    job_id: UUID,
    version: int,
) -> dict | None:
    """Get a ResearchArtifactVersion by job_id and version.

    Args:
        pool: Database connection pool
        job_id: Parent ResearchJob ID
        version: Version number to look up
        
    Returns:
        Dict with artifact version fields if found, None otherwise
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_id, version, schema_version, report_status, 
                   report_jsonb, content_digest, created_at
            FROM research_artifact_versions
            WHERE job_id = %s AND version = %s
            """,
            (job_id, version),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def get_research_artifact_version_for_attempt(
    pool: ConnectionPool,
    attempt_id: UUID,
) -> list[dict]:
    """Get all ResearchArtifactVersions for a given ResearchJobAttempt.

    Args:
        pool: Database connection pool
        attempt_id: Parent ResearchJobAttempt ID
        
    Returns:
        List of dicts with artifact version fields, ordered by version ASC
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_id, version, schema_version, report_status, 
                   report_jsonb, content_digest, created_at
            FROM research_artifact_versions
            WHERE attempt_id = %s
            ORDER BY version ASC
            """,
            (attempt_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


def get_research_artifact_version_by_digest(
    pool: ConnectionPool,
    content_digest: str,
) -> list[dict]:
    """Get ResearchArtifactVersions by their content digest.

    Useful for deduplication checks (same content = same digest).

    Args:
        pool: Database connection pool
        content_digest: 64-character hex digest to search for
        
    Returns:
        List of dicts with artifact version fields
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_id, version, schema_version, report_status, 
                   report_jsonb, content_digest, created_at
            FROM research_artifact_versions
            WHERE content_digest = %s
            """,
            (content_digest,),
        )
        return [dict(row) for row in cursor.fetchall()]


def create_research_artifact_version(
    pool: ConnectionPool,
    artifact_id: UUID,
    job_id: UUID,
    attempt_id: UUID,
    version: int,
    schema_version: str,
    report_status: str,
    report_jsonb: dict[str, Any],
    content_digest: str,
) -> dict:
    """Create a new ResearchArtifactVersion record with relational guard.

    Validates before insert:
    - version must be positive (> 0)
    - schema_version must be nonempty string
    - report_status must be valid enum value
    - content_digest must be 64-hex string
    - Uses SQL JOIN to prove attempt.job_id matches supplied job_id

    Defect 5 fix: Uses psycopg Jsonb wrapper for dict JSONB values.
    
    Args:
        pool: Database connection pool
        artifact_id: Unique identifier for this artifact version
        job_id: Parent ResearchJob ID (RESTRICT FK)
        attempt_id: Parent ResearchJobAttempt ID (RESTRICT FK)
        version: Positive integer, unique per job+attempt
        schema_version: Report format schema identifier (must be nonempty)
        report_status: completed/completed_with_warnings/insufficient_evidence
        report_jsonb: Immutable JSONB research report content (must be valid dict)
        content_digest: 64-character hex digest for immutability
        
    Returns:
        Dict containing the created record's fields
        
    Raises:
        ValueError: If validation fails or no matching attempt/job found
    """
    if not isinstance(report_jsonb, dict):
        raise ValueError("report_jsonb must be a valid dict")
    if not report_jsonb:
        raise ValueError("report_jsonb cannot be empty")
    if version <= 0:
        raise ValueError("version must be greater than 0")
    if not schema_version or not schema_version.strip():
        raise ValueError("schema_version must be nonempty")
    if report_status not in RESEARCH_ARTIFACT_REPORT_STATUSES:
        raise ValueError(f"Invalid report_status: {report_status}")
    if len(content_digest) != 64:
        raise ValueError("content_digest must be exactly 64 characters")
    try:
        int(content_digest.strip(), 16)
    except ValueError:
        raise ValueError("content_digest must contain only hex chars")

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO research_artifact_versions 
                (id, job_id, attempt_id, version, schema_version, report_status, 
                 report_jsonb, content_digest)
            SELECT %s, %s, %s, %s, %s, %s, %s, %s
            FROM research_job_attempts
            WHERE id = %s AND job_id = %s
            RETURNING id, job_id, attempt_id, version, schema_version, report_status, 
                      report_jsonb, content_digest, created_at
            """,
            (artifact_id, job_id, attempt_id, version, schema_version, 
             report_status, Jsonb(report_jsonb), content_digest, attempt_id, job_id),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


# Defect 3 fix: REMOVED - No artifact update API exists (artifacts immutable)
# The function update_research_artifact_report_status has been deleted.


def transition_attempt_to_reconciliation(
    pool: ConnectionPool,
    attempt_id: UUID,
    error_message: str | None = None,
) -> bool:
    """Mark running/outcome_unknown attempt for reconciliation by marking both attempt and job.
    
    Atomic transaction updating BOTH records with strict rollback on failure:
    1. Update attempt status to 'outcome_unknown' (recoverable state, not terminal)
    2. Update job status to 'reconciliation_required' (job-level recovery needed)
    
    STRICT: Raises PartialWriteRollbackRequired after ANY write failure to ensure rollback.
    Returns False only when no records matched (no changes made).
    Returns True only when BOTH updates succeeded atomically.
    
    Note: reconciliation_required is a JOB-level status per migration schema.
    Attempts use 'outcome_unknown' for recoverable interrupted states.

    Args:
        pool: Database connection pool
        attempt_id: Attempt ID to mark for reconciliation
        error_message: Optional error message explaining why reconciliation is needed
        
    Returns:
        True if both records updated, False otherwise (including CAS failure)
        
    Raises:
        ValueError: If transition not allowed from current status
        PartialWriteRollbackRequired: Raised after any partial write to force rollback
    """
    with pool.connection() as connection:
        # Step 1: Mark attempt as outcome_unknown (recoverable state)
        cursor = connection.execute(
            """
            UPDATE research_job_attempts
            SET status = 'outcome_unknown',
                updated_at = NOW(),
                error_message = COALESCE(%s, error_message)
            WHERE id = %s 
              AND status IN ('running', 'outcome_unknown')
            """,
            (error_message, attempt_id),
        )
        if cursor.rowcount == 0:
            return False
        
        # Step 2: Mark associated job as reconciliation_required (job-level recovery)
        # STRICT: Only allow transition from researching or already reconciliation_required states.
        # review_required is NOT an allowed starting state for this transition.
        cursor = connection.execute(
            """
            UPDATE research_jobs
            SET status = 'reconciliation_required',
                updated_at = NOW()
            WHERE id = (
                SELECT job_id FROM research_job_attempts WHERE id = %s
            )
              AND status IN ('researching', 'reconciliation_required')
            """,
            (attempt_id,),
        )
        if cursor.rowcount == 0:
            # Job update failed - raise PartialWriteRollbackRequired to trigger rollback
            raise PartialWriteRollbackRequired(
                f"Attempt updated but job update failed (CAS mismatch or status invalid). "
                f"Partial write detected: attempt_id={attempt_id} marked as outcome_unknown but job not transitioned."
            )
        
        return True


def get_unresolved_attempts(pool: ConnectionPool) -> list[dict]:
    """Get all ResearchJobAttempts needing recovery or reconciliation.
    
    Returns attempts in 'running' (actively executing but possibly hung),
    'outcome_unknown' (external work completed, status unclear due to interruption).
    After transition_attempt_to_reconciliation fix, these are the only statuses
    that indicate recoverable interrupted states.
    
    Args:
        pool: Database connection pool
        
    Returns:
        List of dicts with keys: attempt_id, job_id, attempt_no, status
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id as attempt_id, job_id, attempt_no, status
            FROM research_job_attempts
            WHERE status IN ('running', 'outcome_unknown')
            ORDER BY created_at ASC
            """,
            (),
        )
        return [dict(row) for row in cursor.fetchall()]


def get_reconciliation_candidates(
    pool: ConnectionPool,
    job_id: UUID,
) -> list[dict]:
    """Get potential candidates for reconciliation for a specific ResearchJob.
    
    Returns (attempt, artifact) pairs where:
    - attempt.job_id == supplied job_id (same-job constraint enforced by JOIN)
    - attempt.status IN ('running', 'outcome_unknown') (recoverable state after fix)
    
    Useful for recovering from interrupted workflows where external work status is unclear.

    Args:
        pool: Database connection pool
        job_id: ResearchJob ID to reconcile
        
    Returns:
        List of dicts with keys: attempt_id, attempt_job_id, attempt_status,
        artifact_id, artifact_version, artifact_report_status (artifact may be NULL)
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT aj.id as attempt_id, 
                   aj.job_id as attempt_job_id, 
                   aj.status as attempt_status,
                   ar.id as artifact_id,
                   ar.version as artifact_version,
                   ar.report_status as artifact_report_status
            FROM research_job_attempts aj
            LEFT JOIN research_artifact_versions ar 
                ON aj.id = ar.attempt_id AND ar.job_id = aj.job_id
            WHERE aj.job_id = %s
              AND aj.status IN ('running', 'outcome_unknown')
            ORDER BY aj.attempt_no ASC, ar.version ASC
            """,
            (job_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


def _row_value(row, index: int, name: str):
    """Read a column from a fetched row, supporting both row shapes.

    The application pool uses row_factory=dict_row (rows are dicts), while some
    unit-test fakes return positional tuples. Named access first, index fallback.
    """
    if isinstance(row, dict):
        return row[name]
    return row[index]


def atomic_finalize_attempt_result(
    pool: ConnectionPool,
    attempt_id: UUID,
    artifact_id: UUID,
    job_id: UUID,
    report_jsonb: dict[str, Any],
    content_digest: str,
    new_version: int,
    schema_version: str,  # Required - no default (caller provides evidence metadata)
    report_status: str,   # Required - no default (caller preserves warnings/evidence state)
    final_job_status: str = "review_required",  # Settled job status (T2 research-human-in-the-loop)
) -> dict | None:
    """Atomically finalize ResearchJobAttempt with corresponding persisted state.
    
    Single pool.connection() transaction with strict CAS checks and same-job validation:
    1. Verify attempt exists AND has valid finalization status (running/outcome_unknown) - CAS
    2. Verify job exists AND is researching OR reconciliation_required, get current_version - CAS  
    3. Update attempt to 'succeeded' status ONLY if still in running/outcome_unknown
    4. Create ResearchArtifactVersion with report_jsonb and JOIN guard for same-job validation
    5. Update job's current_version to new_version AND transition to final_job_status
       (default 'review_required'; 'needs_clarification' settles a resource_request pause,
       validated against the strict transition map)
    
    All-or-nothing semantics: any failure within the transaction triggers full rollback.
    Strict preconditions:
    - attempt.status IN ('running', 'outcome_unknown') (valid finalization states per _validate_valid_transition)
    - job.status IN ('researching', 'reconciliation_required') (actively researching OR reconciliation state)
    - artifact.job_id == attempt.job_id == supplied job_id (same-job validation via JOIN)
    
    Args:
        pool: Database connection pool
        attempt_id: Attempt ID to finalize (must be running/outcome_unknown status)
        artifact_id: UUID for new ResearchArtifactVersion
        job_id: Parent ResearchJob ID
        report_jsonb: Immutable JSONB research report content (non-empty dict)
        content_digest: 64-character hex digest for immutability verification
        new_version: Positive integer version number (must not conflict with existing)
        schema_version: Report schema identifier (default: 'v1.0', caller-provided nonempty string, no whitelist validation)
        report_status: Report processing status - completed/completed_with_warnings/insufficient_evidence 
                      (default: 'completed', allow override to preserve warnings/evidence state)
    final_job_status: Job status settled on success (default 'review_required'). Must be a valid
                      ResearchJob status and an allowed transition from the captured job status.
        
    Returns:
        Dict containing created artifact's fields if successful, None if CAS checks fail or conflict
        
    Raises:
        ValueError: If validation fails or state preconditions not met
        PartialWriteRollbackRequired: Raised when write occurred but subsequent step fails (triggers rollback)
    """
    # Validate inputs before SQL - strict type and format checks
    if not isinstance(report_jsonb, dict):
        raise ValueError("report_jsonb must be a valid dict")
    if not report_jsonb:
        raise ValueError("report_jsonb cannot be empty")
    if new_version <= 0:
        raise ValueError("new_version must be greater than 0")
    if len(content_digest) != 64:
        raise ValueError("content_digest must be exactly 64 characters")
    try:
        int(content_digest.strip(), 16)
    except ValueError:
        raise ValueError("content_digest must contain only hex chars")
    
    # Validate schema_version is nonempty string (caller-provided, no hardcoded whitelist)
    if not schema_version or not schema_version.strip():
        raise ValueError("schema_version must be a nonempty string")
    if report_status not in RESEARCH_ARTIFACT_REPORT_STATUSES:
        raise ValueError(f"Invalid report_status: {report_status}. Must be one of: {RESEARCH_ARTIFACT_REPORT_STATUSES}")

    if final_job_status not in RESEARCH_JOB_STATUSES:
        raise ValueError(
            f"Invalid final job status: {final_job_status}. Must be one of: {RESEARCH_JOB_STATUSES}"
        )

    try:
        with pool.connection() as connection:
            # Step 1: CAS check - verify attempt exists AND has valid finalization status (running/outcome_unknown)
            cursor = connection.execute(
                """
                SELECT id, job_id, status
                FROM research_job_attempts
                WHERE id = %s AND status IN ('running', 'outcome_unknown')
                FOR UPDATE
                """,
                (attempt_id,),
            )
            attempt_result = cursor.fetchone()
            
            if not attempt_result:
                # Attempt doesn't exist or not in valid finalization state (prepared is NOT valid)
                return None
            
            attempt_job_id = _row_value(attempt_result, 1, "job_id")  # From attempt SELECT
            
            # Step 2: CAS check - verify job exists AND is researching OR reconciliation_required, capture status+version for final CAS
            cursor = connection.execute(
                """
                SELECT id, status, current_version
                FROM research_jobs
                WHERE id = %s AND status IN ('researching', 'reconciliation_required')
                FOR UPDATE
                """,
                (job_id,),
            )
            job_result = cursor.fetchone()
            
            if not job_result:
                # Job doesn't exist or not in valid finalization state
                return None
            
            # Capture values for exact CAS in Step 5
            job_id_from_db = _row_value(job_result, 0, "id")
            captured_job_status = _row_value(job_result, 1, "status")
            expected_current_version = _row_value(job_result, 2, "current_version")
            
            # Validate same-job constraint between supplied job_id and DB rows (normalize str/UUID comparison)
            # Check against both attempt_job_id and job_id_from_db for consistency
            if str(attempt_job_id) != str(job_id) or str(job_id_from_db) != str(job_id):
                raise ValueError(
                    f"Same-job validation failed: attempt.job={attempt_job_id}, DB.job={job_id_from_db}, supplied={job_id}"
                )

            # Validate the settled status against the strict transition map BEFORE any write
            # (researching/reconciliation_required captured above; ValueError -> None, no writes).
            _validate_valid_transition(captured_job_status, final_job_status, "job")
            
            # Step 3: Update attempt to 'succeeded' status with timing
            # Only proceed if still in valid running/outcome_unknown state (prevents race)
            cursor = connection.execute(
                """
                UPDATE research_job_attempts
                SET status = 'succeeded',
                    ended_at = NOW()
                WHERE id = %s AND status IN ('running', 'outcome_unknown')
                """,
                (attempt_id,),
            )
            if cursor.rowcount == 0:
                # Lost race condition - attempt status changed before our UPDATE
                return None
            
            # Step 4: Create ResearchArtifactVersion with relational JOIN guard
            # Proves artifact's attempt belongs to same job as artifact's job_id via FK validation
            cursor = connection.execute(
                """
                INSERT INTO research_artifact_versions 
                    (id, job_id, attempt_id, version, schema_version, report_status,
                     report_jsonb, content_digest)
                SELECT %s, %s, %s, %s, %s, %s, %s, %s
                FROM research_job_attempts aj
                WHERE aj.id = %s AND aj.job_id = %s
                  AND NOT EXISTS (
                    SELECT 1 FROM research_artifact_versions ar 
                    WHERE ar.job_id = %s AND ar.version = %s
                  )
                RETURNING id, job_id, attempt_id, version, schema_version, report_status,
                          report_jsonb, content_digest, created_at
                """,
                (
                    artifact_id, job_id, attempt_id, new_version,
                    schema_version, report_status, Jsonb(report_jsonb), content_digest,
                    attempt_id, job_id,  # For JOIN validation (attempt belongs to this job)
                    job_id, new_version,  # For unique version check
                ),
            )
            artifact_row = cursor.fetchone()
            
            if not artifact_row:
                # Could be: no matching attempt/job relation OR version already exists for this job
                raise PartialWriteRollbackRequired(
                    "Artifact insert failed after partial write - rollback required"
                )
            
            # Step 5: Update job's current_version AND transition to the settled final status
            # Use captured status/version from Step 2 for exact CAS check (includes NULL case)
            cursor = connection.execute(
                """
                UPDATE research_jobs
                SET current_version = %s,
                    status = %s,
                    updated_at = NOW()
                WHERE id = %s 
                  AND status = %s
                  AND current_version IS NOT DISTINCT FROM %s
                  AND (current_version IS NULL OR current_version < %s)
                """,
                (new_version, final_job_status, job_id, captured_job_status, expected_current_version, new_version),
            )
            final_update_rowcount = cursor.rowcount
            
            if final_update_rowcount == 0:
                # CAS failed after partial writes - raise to trigger rollback
                raise PartialWriteRollbackRequired(
                    f"Final job update failed after partial write (attempt+succeeded+artifact inserted). "
                    f"CAS check failed: captured id={job_id_from_db}, captured status={captured_job_status}, "
                    f"captured current_version={expected_current_version}. "
                    f"This indicates a race condition or invalid state - full rollback required."
                )
            # All steps succeeded - return created artifact data
            fields = ['id', 'job_id', 'attempt_id', 'version', 'schema_version', 
                      'report_status', 'report_jsonb', 'content_digest', 'created_at']
            return {field: _row_value(artifact_row, i, field) for i, field in enumerate(fields)}
    except PartialWriteRollbackRequired as e:
        # Rollback has already been triggered by exception raised after partial write
        # Re-raise to ensure caller knows transaction was rolled back
        raise
    except ValueError as e:
        # Validation errors - not a rollback scenario, just return None
        return None
    except Exception as e:
        # psycopg context manager will automatically rollback transaction on any exception
        raise


def get_research_decisions_for_job(
    pool: ConnectionPool,
    job_id: UUID,
) -> list[dict]:
    """Get all ResearchDecisions for a given ResearchJob.

    Args:
        pool: Database connection pool
        job_id: Parent ResearchJob ID
        
    Returns:
        List of dicts with decision fields, ordered by created_at DESC
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, artifact_version_id, decision, actor_user_id, 
                   content_digest, idempotency_key, comment, created_at
            FROM research_decisions
            WHERE job_id = %s
            ORDER BY created_at DESC
            """,
            (job_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


def get_decision_for_version(
    pool: ConnectionPool,
    job_id: UUID,
    artifact_version_id: UUID,
) -> dict | None:
    """Get a ResearchDecision for a specific artifact version.

    Enforces one decision per version constraint.

    Args:
        pool: Database connection pool
        job_id: Parent ResearchJob ID
        artifact_version_id: UUID of artifact version to get decision for
        
    Returns:
        Dict with decision fields if found, None otherwise
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, artifact_version_id, decision, actor_user_id, 
                   content_digest, idempotency_key, comment, created_at
            FROM research_decisions
            WHERE job_id = %s AND artifact_version_id = %s
            """,
            (job_id, artifact_version_id),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def create_research_decision(
    pool: ConnectionPool,
    decision_id: UUID,
    job_id: UUID,
    artifact_version_id: UUID,  # UUID FK binding (not numeric version)
    decision: str,
    actor_user_id: UUID,
    content_digest: str,  # Must match stored artifact digest
    idempotency_key: UUID,  # UUID for idempotency
    comment: str | None = None,
) -> dict:
    """Create a new ResearchDecision record with transactional locking pre-check.

    Implements strict validation with row lock before INSERT:
    - Lock job row FOR UPDATE OF j to prevent race conditions
    - Requires artifact exists AND belongs to this specific job (via JOIN)
    - Requires job.status='review_required'
    - Requires artifact.version == job.current_version (exact match)
    - Requires artifact.content_digest == supplied content_digest (stored vs requested)
    - Requires conversation.user_id == actor_user_id (actor owns conversation)
    - Must be decision in (approved, rejected) only
    - Idempotency key must be unique UUID

    All validations must pass before INSERT; any mismatch raises ValueError.
    Uses explicit SELECT ... FOR UPDATE pattern for atomicity.
    """
    if decision not in RESEARCH_DECISION_TYPES:
        raise ValueError(f"Invalid research decision: {decision}. Must be approved/rejected")

    with pool.connection() as connection:
        # Pre-check with row lock - locks job row FOR UPDATE OF j
        cursor = connection.execute(
            """
            SELECT a.id, a.version, j.status, j.current_version, c.user_id, a.content_digest
            FROM research_artifact_versions a
            JOIN research_jobs j ON j.id = a.job_id AND j.id = %s
            JOIN conversations c ON c.id = j.conversation_id
            WHERE a.id = %s AND a.job_id = %s
            FOR UPDATE OF j
            """,
            (job_id, artifact_version_id, job_id),
        )
        result = cursor.fetchone()
        
        if not result:
            raise ValueError("Artifact not found or does not belong to this job")
        
        artifact_id, artifact_version, job_status, job_current_version, conversation_user_id, stored_digest = result
        
        # Job must be review_required — or already in the exact decision state.
        # The status route persists this row AFTER the CAS transition moved the
        # job to approved/rejected (B6a); one-decision-per-artifact stays
        # enforced by the unique constraint on artifact_version_id.
        if job_status not in ('review_required', decision):
            raise ValueError(f"Job must be review_required, got {job_status}")
        
        # Artifact version must match job's current_version exactly
        if artifact_version != job_current_version:
            raise ValueError(
                f"Artifact version mismatch: artifact version={artifact_version}, "
                f"job current_version={job_current_version}"
            )
        
        # Actor must own conversation
        if str(conversation_user_id) != str(actor_user_id):
            raise ValueError("Actor does not own this job's conversation")
        
        # Digest must match stored artifact content
        if stored_digest != content_digest:
            raise ValueError(
                f"Digest mismatch: supplied={content_digest}, "
                f"stored={stored_digest}"
            )
        
        # All checks passed - perform INSERT with UUID idempotency_key
        cursor = connection.execute(
            """
            INSERT INTO research_decisions 
                (id, job_id, artifact_version_id, decision, actor_user_id, 
                 content_digest, idempotency_key, comment)
            VALUES (%s, %s, %s, %s, %s, %s, %s::uuid, %s)
            RETURNING id, job_id, artifact_version_id, decision, actor_user_id,
                      content_digest, idempotency_key, comment, created_at
            """,
            (decision_id, job_id, artifact_version_id, decision, 
             actor_user_id, content_digest, idempotency_key, comment),
        )
        ret = cursor.fetchone()
        if ret:
            # Convert tuple result to dict with field names
            fields = ['id', 'job_id', 'artifact_version_id', 'decision', 
                     'actor_user_id', 'content_digest', 'idempotency_key',
                     'comment', 'created_at']
            return {fields[i]: ret[i] for i in range(len(fields))}
        return None


_CANDIDATE_INSERT_SQL = """
            INSERT INTO research_candidates
                (job_id, execution_id, marketplace, title_stem, price, currency,
                 sales_count, reviews_count, sellability, validated_marketplaces,
                 multi_marketplace_validated, evidence_urls)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (job_id, marketplace, title_stem) DO UPDATE SET
                execution_id = EXCLUDED.execution_id,
                price = EXCLUDED.price,
                currency = EXCLUDED.currency,
                sales_count = EXCLUDED.sales_count,
                reviews_count = EXCLUDED.reviews_count,
                sellability = EXCLUDED.sellability,
                validated_marketplaces = EXCLUDED.validated_marketplaces,
                multi_marketplace_validated = EXCLUDED.multi_marketplace_validated,
                evidence_urls = EXCLUDED.evidence_urls
            RETURNING job_id
"""


def store_research_candidates(
    pool: ConnectionPool,
    job_id: UUID,
    execution_id: str | None,
    candidates: list[dict],
) -> int:
    """Persist research candidates for a job (B8), upsert-safe.

    One row per (job_id, marketplace, title_stem): re-delivering the same
    report updates the existing row instead of duplicating it
    (ON CONFLICT ... DO UPDATE against the UNIQUE constraint in
    backend/migrations/004_add_research_candidates.sql).

    Validates the candidate list before any SQL runs (repository convention:
    ValueError on invalid input). Returns the count of stored rows (each
    candidate maps to exactly one inserted or updated row).

    The report blob remains the source of truth; this table is a projection
    for cross-run candidate history. Callers that must not fail finalization
    on persistence errors are expected to catch exceptions (soft-fail).
    """
    if not isinstance(candidates, list):
        raise ValueError("candidates must be a list of dicts")

    rows = []
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            raise ValueError(f"candidate at index {index} must be a dict")

        marketplace = candidate.get("marketplace")
        if not isinstance(marketplace, str) or not marketplace.strip():
            raise ValueError(f"candidate at index {index} must have a non-empty marketplace")

        title_stem = candidate.get("title_stem")
        if not isinstance(title_stem, str) or not title_stem.strip():
            raise ValueError(f"candidate at index {index} must have a non-empty title_stem")

        sellability = candidate.get("sellability")
        if (
            isinstance(sellability, bool)
            or not isinstance(sellability, (int, float))
            or not (0 <= sellability <= 10)
        ):
            raise ValueError(
                f"candidate at index {index} sellability must be a number in 0-10"
            )

        evidence_urls = candidate.get("evidence_urls")
        if evidence_urls is None:
            evidence_urls = []
        if not isinstance(evidence_urls, list):
            raise ValueError(f"candidate at index {index} evidence_urls must be a list")

        validated_marketplaces = candidate.get("validated_marketplaces")
        if validated_marketplaces is None:
            validated_marketplaces = 1

        rows.append((
            job_id,
            execution_id,
            marketplace,
            title_stem,
            candidate.get("price"),
            candidate.get("currency"),
            candidate.get("sales_count"),
            candidate.get("reviews_count"),
            sellability,
            validated_marketplaces,
            bool(candidate.get("multi_marketplace_validated")),
            Jsonb(evidence_urls),
        ))

    if not rows:
        return 0

    stored = 0
    with pool.connection() as connection:
        for params in rows:
            cursor = connection.execute(_CANDIDATE_INSERT_SQL, params)
            if cursor.fetchone() is not None:
                stored += 1
    return stored


_CANDIDATE_SELECT_SQL_FIELDS = """
                id, job_id, execution_id, marketplace, title_stem, price, currency,
                sales_count, reviews_count, sellability, validated_marketplaces,
                multi_marketplace_validated, evidence_urls, created_at
"""


def get_research_candidates_for_job(
    pool: ConnectionPool,
    job_id: UUID,
) -> list[dict]:
    """Read the scored candidates stored for one job (B8 read path, T2/S4).

    Read-only counterpart of ``store_research_candidates``: never writes or
    deletes candidate rows. Orders best candidates first (sellability DESC,
    then created_at DESC) so a client can rank a job's history directly.

    Args:
        pool: Database connection pool
        job_id: Owning ResearchJob ID

    Returns:
        List of dicts with candidate fields; empty list when the job has no
        stored candidates (not an error).
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            f"""
            SELECT {_CANDIDATE_SELECT_SQL_FIELDS}
            FROM research_candidates
            WHERE job_id = %s
            ORDER BY sellability DESC, created_at DESC
            """,
            (job_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


_RECENT_CANDIDATES_LIMIT_MAX = 50


def get_recent_research_candidates(
    pool: ConnectionPool,
    user_id: UUID,
    limit: int = 20,
) -> list[dict]:
    """Recent scored candidates across the owner's research jobs (B8, T2/S4).

    Trend-comparison read: newest first (ORDER BY created_at DESC) across all
    jobs of conversations owned by ``user_id`` (owner scoping enforced by the
    conversations join). Bounded by ``limit``, capped at 50 rows, mirroring
    ``get_recent_conversation_decisions``. Read-only.

    Args:
        pool: Database connection pool
        user_id: Authenticated user whose jobs' candidates are listed
        limit: Maximum rows to return (clamped to 1..50)

    Returns:
        List of dicts with candidate fields, newest first; empty list when no
        candidates exist yet.
    """
    bounded_limit = max(1, min(int(limit), _RECENT_CANDIDATES_LIMIT_MAX))
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT c.id, c.job_id, c.execution_id, c.marketplace, c.title_stem,
                   c.price, c.currency, c.sales_count, c.reviews_count,
                   c.sellability, c.validated_marketplaces,
                   c.multi_marketplace_validated, c.evidence_urls, c.created_at
            FROM research_candidates c
            JOIN research_jobs j ON j.id = c.job_id
            JOIN conversations conv ON conv.id = j.conversation_id
            WHERE conv.user_id = %s
            ORDER BY c.created_at DESC
            LIMIT %s
            """,
            (user_id, bounded_limit),
        )
        return [dict(row) for row in cursor.fetchall()]


_RECENT_DECISIONS_LIMIT_MAX = 50


def get_recent_conversation_decisions(
    pool: ConnectionPool,
    conversation_id: UUID,
    limit: int = 20,
) -> list[dict]:
    """Recent research decisions for a conversation (B6b), newest first.

    Shaped for the agent wire contract: [{"decision": ..., "market": ...}],
    where market is the job's request_json market (text or None). Bounded by
    limit, capped at 50 rows.
    """
    bounded_limit = max(1, min(int(limit), _RECENT_DECISIONS_LIMIT_MAX))
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT d.decision, j.request_json->>'market' AS market
            FROM research_decisions d
            JOIN research_jobs j ON j.id = d.job_id
            WHERE j.conversation_id = %s
            ORDER BY d.created_at DESC
            LIMIT %s
            """,
            (conversation_id, bounded_limit),
        )
        rows = cursor.fetchall()

    decisions = []
    for row in rows:
        if isinstance(row, dict):
            decisions.append({"decision": row["decision"], "market": row["market"]})
        else:
            decisions.append({"decision": row[0], "market": row[1]})
    return decisions


# =============================================================================
# T2/S4 (R7 validation loop): research_validation_outcomes persistence
# =============================================================================

_VALIDATION_OUTCOME_INSERT_SQL = """
            INSERT INTO research_validation_outcomes
                (job_id, marketplace, title_stem, outcome_sales, outcome_revenue, outcome_notes)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (job_id, marketplace, title_stem) DO UPDATE SET
                outcome_sales = EXCLUDED.outcome_sales,
                outcome_revenue = EXCLUDED.outcome_revenue,
                outcome_notes = EXCLUDED.outcome_notes
            RETURNING id, job_id, marketplace, title_stem, outcome_sales,
                      outcome_revenue, outcome_notes, recorded_at
"""


def store_validation_outcome(
    pool: ConnectionPool,
    job_id: UUID,
    marketplace: str,
    title_stem: str,
    outcome_sales: int | None,
    outcome_revenue: float | None,
    outcome_notes: str | None,
) -> dict:
    """Persist one post-publish validation outcome (R7 loop, T2/S4), upsert-safe.

    One row per (job_id, marketplace, title_stem): re-recording the same
    outcome updates the existing row instead of duplicating it (ON CONFLICT ...
    DO UPDATE against the UNIQUE constraint in
    backend/migrations/005_add_research_validation_outcomes.sql).

    Validates the input before any SQL runs (repository convention: ValueError
    on invalid input). Returns the persisted row dict (RETURNING), shaped for
    the validation-outcome response model.

    Unlike candidate persistence during finalization (soft-fail projection),
    this is a direct write whose whole purpose is the observation: callers
    decide failure semantics; the repository never swallows errors.
    """
    if not isinstance(marketplace, str) or not marketplace.strip():
        raise ValueError("marketplace must be a non-empty string")

    if not isinstance(title_stem, str) or not title_stem.strip():
        raise ValueError("title_stem must be a non-empty string")

    if outcome_sales is not None:
        if (
            isinstance(outcome_sales, bool)
            or not isinstance(outcome_sales, int)
            or outcome_sales < 0
        ):
            raise ValueError("outcome_sales must be a non-negative integer or None")

    if outcome_revenue is not None:
        if (
            isinstance(outcome_revenue, bool)
            or not isinstance(outcome_revenue, (int, float))
            or outcome_revenue < 0
        ):
            raise ValueError("outcome_revenue must be a non-negative number or None")

    if outcome_notes is not None and not isinstance(outcome_notes, str):
        raise ValueError("outcome_notes must be a string or None")

    with pool.connection() as connection:
        cursor = connection.execute(
            _VALIDATION_OUTCOME_INSERT_SQL,
            (job_id, marketplace, title_stem, outcome_sales, outcome_revenue, outcome_notes),
        )
        row = cursor.fetchone()

    if row is None:  # Defensive: RETURNING must always yield the upserted row.
        raise ValueError("validation outcome was not persisted")
    return dict(row)


_VALIDATION_OUTCOME_SELECT_SQL_FIELDS = """
                id, job_id, marketplace, title_stem, outcome_sales, outcome_revenue,
                outcome_notes, recorded_at
"""


def get_validation_outcomes_for_job(
    pool: ConnectionPool,
    job_id: UUID,
) -> list[dict]:
    """Read the stored validation outcomes for one job (R7 loop read path, T2/S4).

    Read-only counterpart of ``store_validation_outcome``: never writes or
    deletes outcome rows. Orders newest first (recorded_at DESC) so the
    validation loop consumes the freshest observations first.

    Args:
        pool: Database connection pool
        job_id: Owning ResearchJob ID

    Returns:
        List of dicts with outcome fields; empty list when the job has no
        stored outcomes (not an error).
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            f"""
            SELECT {_VALIDATION_OUTCOME_SELECT_SQL_FIELDS}
            FROM research_validation_outcomes
            WHERE job_id = %s
            ORDER BY recorded_at DESC
            """,
            (job_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


_RECENT_VALIDATION_LIMIT_MAX = 20


def get_recent_validation_outcomes(
    pool: ConnectionPool,
    conversation_id: UUID,
    limit: int = 20,
) -> list[dict]:
    """Recent validation outcomes across a conversation's jobs (R7 loop read path, T3/S4).

    Read-path counterpart of the validation loop: newest first
    (ORDER BY recorded_at DESC) across all jobs of ``conversation_id``,
    mirroring ``get_recent_conversation_decisions``. Shaped for the agent wire
    contract (frozen): each dict is {"marketplace", "title_stem",
    "outcome_sales", "outcome_revenue", "recorded_at"}, bounded by ``limit``
    and capped at 20 rows. Read-only.

    Declared boundary: outcomes are conversation-scoped and only delivered on
    continuation dispatches; cross-conversation/cross-run matching is out of
    scope.

    Validates conversation_id before any SQL runs (T5/S4, repository convention:
    fail-closed ValueError on invalid input). UUID instances and parseable UUID
    strings are accepted; both normalize to a UUID for the query parameter.

    Args:
        pool: Database connection pool
        conversation_id: Conversation whose jobs' outcomes are listed
        limit: Maximum rows to return (clamped to 1..20)

    Returns:
        List of dicts with the frozen wire shape, newest first; empty list when
        no outcomes exist yet.

    Raises:
        ValueError: If conversation_id is None, an empty/whitespace-only
        string, a type that is neither str nor UUID, or a string that fails
        UUID parsing.
    """
    if conversation_id is None:
        raise ValueError("conversation_id must be a UUID or a non-empty UUID string")
    if isinstance(conversation_id, UUID):
        validated_conversation_id = conversation_id
    elif isinstance(conversation_id, str):
        if not conversation_id.strip():
            raise ValueError("conversation_id must be a UUID or a non-empty UUID string")
        try:
            validated_conversation_id = UUID(conversation_id)
        except ValueError:
            raise ValueError("conversation_id must be a valid UUID string") from None
    else:
        raise ValueError("conversation_id must be a UUID or a non-empty UUID string")

    bounded_limit = max(1, min(int(limit), _RECENT_VALIDATION_LIMIT_MAX))
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT vo.marketplace, vo.title_stem, vo.outcome_sales,
                   vo.outcome_revenue, vo.recorded_at
            FROM research_validation_outcomes vo
            JOIN research_jobs j ON j.id = vo.job_id
            WHERE j.conversation_id = %s
            ORDER BY vo.recorded_at DESC
            LIMIT %s
            """,
            (validated_conversation_id, bounded_limit),
        )
        rows = cursor.fetchall()

    outcomes = []
    for row in rows:
        if isinstance(row, dict):
            outcomes.append({
                "marketplace": row["marketplace"],
                "title_stem": row["title_stem"],
                "outcome_sales": row["outcome_sales"],
                "outcome_revenue": row["outcome_revenue"],
                "recorded_at": row["recorded_at"],
            })
        else:
            outcomes.append({
                "marketplace": row[0],
                "title_stem": row[1],
                "outcome_sales": row[2],
                "outcome_revenue": row[3],
                "recorded_at": row[4],
            })
    return outcomes


