"""Repository operations for ExecutorFlow persistence (F2 T3).

Mirrors the ResearchFlow repository pattern but adapted to the executor domain:

- Tables: ``executor_jobs``, ``executor_job_attempts``, ``executor_artifact_versions``,
  ``executor_decisions`` (created by ``backend/migrations/006_create_executor_jobs.sql``).
- Attempt column is ``agent_execution_id`` (not ``agent_research_id``).
- Artifact content column is ``product_jsonb`` (not ``report_jsonb``).
- Job statuses use ``executing`` (not ``researching``) and have no
  ``needs_clarification`` (the executor does not converse).
- ``report_status`` only allows ``completed`` / ``completed_with_warnings``.

Consistency guarantee (fixes the research drift): this module does NOT redefine the
status enums or the transition map. It imports ``EXECUTOR_JOB_STATUSES``,
``EXECUTOR_JOB_ATTEMPT_STATUSES``, ``EXECUTOR_ARTIFACT_REPORT_STATUSES``,
``EXECUTOR_DECISION_TYPES``, ``EXECUTOR_VALID_TRANSITIONS`` and
``_validate_valid_transition`` from ``app.schemas.executor_job`` (T2), so the schema
and the repository can never disagree about a legal transition.

IMPORTANT: This repository has NO table-creation DDL methods and NO artifact
UPDATE method (artifacts are immutable). Table creation is the responsibility of
the migration; all SQL is parameterized.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.schemas.executor_job import (
    EXECUTOR_JOB_STATUSES,
    EXECUTOR_JOB_ATTEMPT_STATUSES,
    EXECUTOR_ARTIFACT_REPORT_STATUSES,
    EXECUTOR_DECISION_TYPES,
    EXECUTOR_VALID_TRANSITIONS,
    _validate_valid_transition,
)


# Rollback sentinel - raised after partial writes to trigger transaction rollback.
# Never swallowed; the caller must decide how to interpret the post-rollback failure.
class PartialWriteRollbackRequired(Exception):
    """Raised when a write has occurred but a subsequent step fails.

    Used to force exception-based rollback in the psycopg context manager.
    Must propagate out of ``with pool.connection()`` to trigger a full rollback.
    """


def _row_value(row, index: int, name: str):
    """Read a column from a fetched row, supporting both row shapes.

    The application pool uses row_factory=dict_row (rows are dicts), while some
    unit-test fakes return positional tuples. Named access first, index fallback.
    """
    if isinstance(row, dict):
        return row[name]
    return row[index]


# ---------------------------------------------------------------------------
# ExecutorJob
# ---------------------------------------------------------------------------


def get_executor_job_by_id(pool: ConnectionPool, job_id: UUID) -> dict | None:
    """Get an ExecutorJob by its ID. Returns a dict or None."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, conversation_id, request_json, status, current_version,
                   created_at, updated_at
            FROM executor_jobs
            WHERE id = %s
            """,
            (job_id,),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def get_executor_jobs_by_conversation_id(
    pool: ConnectionPool,
    conversation_id: UUID,
) -> list[dict]:
    """Get all ExecutorJobs for a conversation, newest first."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, conversation_id, request_json, status, current_version,
                   created_at, updated_at
            FROM executor_jobs
            WHERE conversation_id = %s
            ORDER BY created_at DESC
            """,
            (conversation_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


def create_executor_job(
    pool: ConnectionPool,
    job_id: UUID,
    conversation_id: UUID,
    request_json: dict[str, Any],
    current_version: int | None = None,
) -> dict:
    """Create a new ExecutorJob record.

    Uses the psycopg Jsonb wrapper for the dict JSONB value (no ``::jsonb`` cast),
    forces the initial status to ``submitted`` in SQL, and leaves
    ``current_version`` NULL until the first artifact is finalized.

    Raises:
        ValueError: If request_json is not a valid non-empty dict.
    """
    if not isinstance(request_json, dict):
        raise ValueError("request_json must be a valid dict")
    if not request_json:
        raise ValueError("request_json cannot be empty")

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO executor_jobs
                (id, conversation_id, request_json, status, current_version)
            VALUES (%s, %s, %s, 'submitted', %s)
            RETURNING id, conversation_id, request_json, status, current_version,
                      created_at, updated_at
            """,
            (job_id, conversation_id, Jsonb(request_json), current_version),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def update_executor_job_status(
    pool: ConnectionPool,
    job_id: UUID,
    status: str,
    current_status: str | None = None,
) -> bool:
    """Update an ExecutorJob's status with CAS + transition validation.

    Requires an explicit ``current_status`` (no COALESCE bypass) and validates the
    transition against the shared ``EXECUTOR_VALID_TRANSITIONS`` map.

    Raises:
        ValueError: If current_status is missing or the transition is not allowed.
    """
    if current_status is None:
        raise ValueError("current_status is required for status transitions")

    _validate_valid_transition(current_status, status, "job")

    if status not in EXECUTOR_JOB_STATUSES:
        raise ValueError(
            f"Invalid executor job status: {status}. Must be one of: {EXECUTOR_JOB_STATUSES}"
        )

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE executor_jobs
            SET status = %s, updated_at = NOW()
            WHERE id = %s AND status = %s
            """,
            (status, job_id, current_status),
        )
        return cursor.rowcount > 0


def update_executor_job_current_version(
    pool: ConnectionPool,
    job_id: UUID,
    new_version: int,
) -> bool:
    """Advance an ExecutorJob's current_version only if the artifact exists.

    Uses an EXISTS guard against ``executor_artifact_versions`` so the pointer can
    never reference a missing artifact, and only advances from NULL or a lower value.
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE executor_jobs
            SET current_version = %s, updated_at = NOW()
            WHERE id = %s
              AND (current_version IS NULL OR current_version < %s)
              AND EXISTS (
                SELECT 1 FROM executor_artifact_versions
                WHERE job_id = %s AND version = %s
              )
            """,
            (new_version, job_id, new_version, job_id, new_version),
        )
        return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# ExecutorJobAttempt
# ---------------------------------------------------------------------------


def get_executor_job_attempts_for_job(pool: ConnectionPool, job_id: UUID) -> list[dict]:
    """Get all ExecutorJobAttempts for a job, ordered by attempt_no ASC."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_no, agent_execution_id, request_digest,
                   status, created_at, updated_at, started_at, ended_at, error_message
            FROM executor_job_attempts
            WHERE job_id = %s
            ORDER BY attempt_no ASC
            """,
            (job_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


def create_executor_job_attempt(
    pool: ConnectionPool,
    attempt_id: UUID,
    job_id: UUID,
    attempt_no: int,
    agent_execution_id: str,
    request_digest: str,
) -> dict:
    """Create a new ExecutorJobAttempt record (initial status ``prepared``).

    ``agent_execution_id`` is the Agent-side executor execution UUID (unique).
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO executor_job_attempts
                (id, job_id, attempt_no, agent_execution_id, request_digest, status)
            VALUES (%s, %s, %s, %s, %s, 'prepared')
            RETURNING id, job_id, attempt_no, agent_execution_id, request_digest,
                      status, created_at, updated_at
            """,
            (attempt_id, job_id, attempt_no, agent_execution_id, request_digest),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def get_attempt_by_agent_execution_id(
    pool: ConnectionPool,
    agent_execution_id: str,
) -> dict | None:
    """Get an ExecutorJobAttempt by its unique agent_execution_id."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_no, agent_execution_id, request_digest,
                   status, created_at, updated_at, started_at, ended_at, error_message
            FROM executor_job_attempts
            WHERE agent_execution_id = %s
            """,
            (agent_execution_id,),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def update_executor_job_attempt_status(
    pool: ConnectionPool,
    attempt_id: UUID,
    status: str,
    current_status: str | None = None,
    started_at: datetime | None = None,
    ended_at: datetime | None = None,
    error_message: str | None = None,
) -> bool:
    """Update an ExecutorJobAttempt's status with CAS + transition validation.

    Raises:
        ValueError: If current_status is missing or the transition is not allowed.
    """
    if current_status is None:
        raise ValueError("current_status is required for status transitions")

    _validate_valid_transition(current_status, status, "attempt")

    if status not in EXECUTOR_JOB_ATTEMPT_STATUSES:
        raise ValueError(
            f"Invalid executor job attempt status: {status}. "
            f"Must be one of: {EXECUTOR_JOB_ATTEMPT_STATUSES}"
        )

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE executor_job_attempts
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
    """Atomically map the initial Agent POST outcome to attempt and job states.

    Executor outcome mapping (differs from research only in the job target state):
    - accepted  -> attempt ``running``,  job ``executing``
    - rejected  -> attempt ``failed``,   job ``failed``
    - unknown   -> attempt ``outcome_unknown``, job ``reconciliation_required``

    The attempt CAS requires ``status = 'prepared'`` and the job CAS requires
    ``status = 'submitted'``; either miss raises ValueError (caller rolls back).
    """
    states = {
        "accepted": ("running", "executing"),
        "rejected": ("failed", "failed"),
        "unknown": ("outcome_unknown", "reconciliation_required"),
    }
    if outcome not in states:
        raise ValueError(f"Unsupported Agent dispatch outcome: {outcome}")

    attempt_status, job_status = states[outcome]
    with pool.connection() as connection:
        attempt_cursor = connection.execute(
            """
            UPDATE executor_job_attempts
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
            UPDATE executor_jobs
            SET status = %s, updated_at = NOW()
            WHERE id = %s AND status = 'submitted'
            """,
            (job_status, job_id),
        )
        if job_cursor.rowcount != 1:
            raise ValueError("Initial Agent dispatch requires a submitted executor job")

    return {"attempt_status": attempt_status, "job_status": job_status}


def get_latest_executor_job_attempt(pool: ConnectionPool, job_id: UUID) -> dict | None:
    """Get the most recent ExecutorJobAttempt for a job."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_no, agent_execution_id, request_digest,
                   status, created_at, updated_at, started_at, ended_at, error_message
            FROM executor_job_attempts
            WHERE job_id = %s
            ORDER BY attempt_no DESC
            LIMIT 1
            """,
            (job_id,),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


# ---------------------------------------------------------------------------
# ExecutorArtifactVersion (immutable)
# ---------------------------------------------------------------------------


def get_executor_artifact_version(
    pool: ConnectionPool,
    job_id: UUID,
    version: int,
) -> dict | None:
    """Get an ExecutorArtifactVersion by job_id and version."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_id, version, schema_version, report_status,
                   product_jsonb, content_digest, created_at
            FROM executor_artifact_versions
            WHERE job_id = %s AND version = %s
            """,
            (job_id, version),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def get_latest_executor_artifact_version(
    pool: ConnectionPool, job_id: UUID
) -> dict | None:
    """Get the newest ExecutorArtifactVersion for a job (highest version).

    Used by read paths that must always render the freshest artifact (product PDF,
    product chat context) even when ``executor_jobs.current_version`` lags behind
    (e.g. a pointer update failed after the artifact row was inserted).
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_id, version, schema_version, report_status,
                   product_jsonb, content_digest, created_at
            FROM executor_artifact_versions
            WHERE job_id = %s
            ORDER BY version DESC
            LIMIT 1
            """,
            (job_id,),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def get_executor_artifact_version_for_attempt(
    pool: ConnectionPool,
    attempt_id: UUID,
) -> list[dict]:
    """Get all ExecutorArtifactVersions for an attempt, ordered by version ASC."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, attempt_id, version, schema_version, report_status,
                   product_jsonb, content_digest, created_at
            FROM executor_artifact_versions
            WHERE attempt_id = %s
            ORDER BY version ASC
            """,
            (attempt_id,),
        )
        return [dict(row) for row in cursor.fetchall()]


def create_executor_artifact_version(
    pool: ConnectionPool,
    artifact_id: UUID,
    job_id: UUID,
    attempt_id: UUID,
    version: int,
    schema_version: str,
    report_status: str,
    product_jsonb: dict[str, Any],
    content_digest: str,
) -> dict:
    """Create a new ExecutorArtifactVersion record with a relational guard.

    Validates before insert: version > 0, nonempty schema_version, valid
    report_status (completed/completed_with_warnings only), and a 64-hex
    content_digest. Uses INSERT ... SELECT joined on ``executor_job_attempts`` so
    the attempt must belong to the supplied job (same-job guard). Uses the psycopg
    Jsonb wrapper for ``product_jsonb`` (no ``::jsonb`` cast).

    Raises:
        ValueError: If any validation fails.
    """
    if not isinstance(product_jsonb, dict):
        raise ValueError("product_jsonb must be a valid dict")
    if not product_jsonb:
        raise ValueError("product_jsonb cannot be empty")
    if version <= 0:
        raise ValueError("version must be greater than 0")
    if not schema_version or not schema_version.strip():
        raise ValueError("schema_version must be nonempty")
    if report_status not in EXECUTOR_ARTIFACT_REPORT_STATUSES:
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
            INSERT INTO executor_artifact_versions
                (id, job_id, attempt_id, version, schema_version, report_status,
                 product_jsonb, content_digest)
            SELECT %s, %s, %s, %s, %s, %s, %s, %s
            FROM executor_job_attempts
            WHERE id = %s AND job_id = %s
            RETURNING id, job_id, attempt_id, version, schema_version, report_status,
                      product_jsonb, content_digest, created_at
            """,
            (
                artifact_id, job_id, attempt_id, version, schema_version,
                report_status, Jsonb(product_jsonb), content_digest, attempt_id, job_id,
            ),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


# NOTE: No artifact UPDATE method exists - ExecutorArtifactVersion rows are immutable
# (enforced by the migration 006 triggers). This mirrors the research defect fix.


def transition_attempt_to_reconciliation(
    pool: ConnectionPool,
    attempt_id: UUID,
    error_message: str | None = None,
) -> bool:
    """Mark a running/outcome_unknown attempt for reconciliation.

    Atomic transaction updating BOTH records with strict rollback on failure:
    1. attempt -> ``outcome_unknown`` (recoverable, not terminal)
    2. job -> ``reconciliation_required`` (only from ``executing`` or
       ``reconciliation_required``; ``review_required`` is NOT an allowed source).

    Returns False only when no attempt matched (no changes). Raises
    PartialWriteRollbackRequired when the attempt write succeeded but the job
    write missed, to force a full rollback.
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE executor_job_attempts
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

        cursor = connection.execute(
            """
            UPDATE executor_jobs
            SET status = 'reconciliation_required',
                updated_at = NOW()
            WHERE id = (
                SELECT job_id FROM executor_job_attempts WHERE id = %s
            )
              AND status IN ('executing', 'reconciliation_required')
            """,
            (attempt_id,),
        )
        if cursor.rowcount == 0:
            raise PartialWriteRollbackRequired(
                f"Attempt updated but job update failed (CAS mismatch or status invalid). "
                f"Partial write detected: attempt_id={attempt_id} marked as outcome_unknown "
                f"but job not transitioned."
            )

        return True


def get_unresolved_attempts(pool: ConnectionPool) -> list[dict]:
    """Get all ExecutorJobAttempts needing recovery or reconciliation.

    Returns attempts in ``running`` (possibly hung) or ``outcome_unknown``
    (interrupted, status unclear) - the recoverable interrupted states.
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id as attempt_id, job_id, attempt_no, status
            FROM executor_job_attempts
            WHERE status IN ('running', 'outcome_unknown')
            ORDER BY created_at ASC
            """,
            (),
        )
        return [dict(row) for row in cursor.fetchall()]


def atomic_finalize_attempt_result(
    pool: ConnectionPool,
    attempt_id: UUID,
    artifact_id: UUID,
    job_id: UUID,
    product_jsonb: dict[str, Any],
    content_digest: str,
    new_version: int,
    schema_version: str,
    report_status: str,
) -> dict | None:
    """Atomically finalize an ExecutorJobAttempt with its persisted product.

    Single transaction with strict CAS checks and same-job validation:
    1. Lock the attempt (must be ``running``/``outcome_unknown``).
    2. Lock the job (must be ``executing``/``reconciliation_required``), capturing
       status and current_version for the final CAS.
    3. Update the attempt to ``succeeded``.
    4. Insert the artifact version with a same-job JOIN guard and uniqueness guard.
    5. Advance the job's current_version and transition to ``review_required`` using
       the captured values for an exact CAS (including the NULL case).

    All-or-nothing: any failure inside the transaction triggers full rollback.
    Raises PartialWriteRollbackRequired when a write occurred but a later step fails.
    """
    if not isinstance(product_jsonb, dict):
        raise ValueError("product_jsonb must be a valid dict")
    if not product_jsonb:
        raise ValueError("product_jsonb cannot be empty")
    if new_version <= 0:
        raise ValueError("new_version must be greater than 0")
    if len(content_digest) != 64:
        raise ValueError("content_digest must be exactly 64 characters")
    try:
        int(content_digest.strip(), 16)
    except ValueError:
        raise ValueError("content_digest must contain only hex chars")
    if not schema_version or not schema_version.strip():
        raise ValueError("schema_version must be a nonempty string")
    if report_status not in EXECUTOR_ARTIFACT_REPORT_STATUSES:
        raise ValueError(
            f"Invalid report_status: {report_status}. Must be one of: {EXECUTOR_ARTIFACT_REPORT_STATUSES}"
        )

    try:
        with pool.connection() as connection:
            # Step 1: lock attempt (valid finalization states only)
            cursor = connection.execute(
                """
                SELECT id, job_id, status
                FROM executor_job_attempts
                WHERE id = %s AND status IN ('running', 'outcome_unknown')
                FOR UPDATE
                """,
                (attempt_id,),
            )
            attempt_result = cursor.fetchone()
            if not attempt_result:
                return None
            attempt_job_id = _row_value(attempt_result, 1, "job_id")

            # Step 2: lock job, capture status + current_version for the final CAS
            cursor = connection.execute(
                """
                SELECT id, status, current_version
                FROM executor_jobs
                WHERE id = %s AND status IN ('executing', 'reconciliation_required')
                FOR UPDATE
                """,
                (job_id,),
            )
            job_result = cursor.fetchone()
            if not job_result:
                return None

            job_id_from_db = _row_value(job_result, 0, "id")
            captured_job_status = _row_value(job_result, 1, "status")
            expected_current_version = _row_value(job_result, 2, "current_version")

            if str(attempt_job_id) != str(job_id) or str(job_id_from_db) != str(job_id):
                raise ValueError(
                    f"Same-job validation failed: attempt.job={attempt_job_id}, "
                    f"DB.job={job_id_from_db}, supplied={job_id}"
                )

            # Step 3: attempt -> succeeded (CAS against running/outcome_unknown)
            cursor = connection.execute(
                """
                UPDATE executor_job_attempts
                SET status = 'succeeded',
                    ended_at = NOW()
                WHERE id = %s AND status IN ('running', 'outcome_unknown')
                """,
                (attempt_id,),
            )
            if cursor.rowcount == 0:
                return None

            # Step 4: insert artifact with same-job JOIN guard + version uniqueness
            cursor = connection.execute(
                """
                INSERT INTO executor_artifact_versions
                    (id, job_id, attempt_id, version, schema_version, report_status,
                     product_jsonb, content_digest)
                SELECT %s, %s, %s, %s, %s, %s, %s, %s
                FROM executor_job_attempts aj
                WHERE aj.id = %s AND aj.job_id = %s
                  AND NOT EXISTS (
                    SELECT 1 FROM executor_artifact_versions ar
                    WHERE ar.job_id = %s AND ar.version = %s
                  )
                RETURNING id, job_id, attempt_id, version, schema_version, report_status,
                          product_jsonb, content_digest, created_at
                """,
                (
                    artifact_id, job_id, attempt_id, new_version,
                    schema_version, report_status, Jsonb(product_jsonb), content_digest,
                    attempt_id, job_id,
                    job_id, new_version,
                ),
            )
            artifact_row = cursor.fetchone()
            if not artifact_row:
                raise PartialWriteRollbackRequired(
                    "Artifact insert failed after partial write - rollback required"
                )

            # Step 5: advance current_version + transition to review_required (exact CAS)
            cursor = connection.execute(
                """
                UPDATE executor_jobs
                SET current_version = %s,
                    status = 'review_required',
                    updated_at = NOW()
                WHERE id = %s
                  AND status = %s
                  AND current_version IS NOT DISTINCT FROM %s
                  AND (current_version IS NULL OR current_version < %s)
                """,
                (new_version, job_id, captured_job_status, expected_current_version, new_version),
            )
            if cursor.rowcount == 0:
                raise PartialWriteRollbackRequired(
                    f"Final job update failed after partial write (attempt+succeeded+artifact "
                    f"inserted). CAS check failed: captured id={job_id_from_db}, "
                    f"captured status={captured_job_status}, captured current_version="
                    f"{expected_current_version}. Full rollback required."
                )

            fields = [
                "id", "job_id", "attempt_id", "version", "schema_version",
                "report_status", "product_jsonb", "content_digest", "created_at",
            ]
            return {field: _row_value(artifact_row, i, field) for i, field in enumerate(fields)}
    except PartialWriteRollbackRequired:
        raise
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# ExecutorDecision (human gate 2: approve / reject an artifact version)
# ---------------------------------------------------------------------------


def get_executor_decisions_for_job(pool: ConnectionPool, job_id: UUID) -> list[dict]:
    """Get all ExecutorDecisions for a job, newest first."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, artifact_version_id, decision, actor_user_id,
                   content_digest, idempotency_key, comment, created_at
            FROM executor_decisions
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
    """Get the ExecutorDecision for a specific artifact version (one per version)."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, job_id, artifact_version_id, decision, actor_user_id,
                   content_digest, idempotency_key, comment, created_at
            FROM executor_decisions
            WHERE job_id = %s AND artifact_version_id = %s
            """,
            (job_id, artifact_version_id),
        )
        result = cursor.fetchone()
        return dict(result) if result else None


def create_executor_decision(
    pool: ConnectionPool,
    decision_id: UUID,
    job_id: UUID,
    artifact_version_id: UUID,
    decision: str,
    actor_user_id: UUID,
    content_digest: str,
    idempotency_key: UUID,
    comment: str | None = None,
) -> dict:
    """Create an ExecutorDecision with transactional locking pre-checks.

    Locks the job row FOR UPDATE and requires, before INSERT:
    - the artifact exists AND belongs to this job (JOIN guard),
    - job.status is ``review_required`` (or already the decision state),
    - artifact.version == job.current_version (exact match),
    - conversation.user_id == actor_user_id (actor owns the job),
    - artifact.content_digest == supplied content_digest,
    - decision in (approved, rejected),
    - a unique UUID idempotency_key.

    Raises:
        ValueError: If the decision type is invalid or any pre-check fails.
    """
    if decision not in EXECUTOR_DECISION_TYPES:
        raise ValueError(f"Invalid executor decision: {decision}. Must be approved/rejected")

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT a.id, a.version, j.status, j.current_version, c.user_id, a.content_digest
            FROM executor_artifact_versions a
            JOIN executor_jobs j ON j.id = a.job_id AND j.id = %s
            JOIN conversations c ON c.id = j.conversation_id
            WHERE a.id = %s AND a.job_id = %s
            FOR UPDATE OF j
            """,
            (job_id, artifact_version_id, job_id),
        )
        result = cursor.fetchone()
        if not result:
            raise ValueError("Artifact not found or does not belong to this job")

        artifact_id = _row_value(result, 0, "id")
        artifact_version = _row_value(result, 1, "version")
        job_status = _row_value(result, 2, "status")
        job_current_version = _row_value(result, 3, "current_version")
        conversation_user_id = _row_value(result, 4, "user_id")
        stored_digest = _row_value(result, 5, "content_digest")

        if job_status not in ("review_required", decision):
            raise ValueError(f"Job must be review_required, got {job_status}")
        if artifact_version != job_current_version:
            raise ValueError(
                f"Artifact version mismatch: artifact version={artifact_version}, "
                f"job current_version={job_current_version}"
            )
        if str(conversation_user_id) != str(actor_user_id):
            raise ValueError("Actor does not own this job's conversation")
        if stored_digest != content_digest:
            raise ValueError(
                f"Digest mismatch: supplied={content_digest}, stored={stored_digest}"
            )

        cursor = connection.execute(
            """
            INSERT INTO executor_decisions
                (id, job_id, artifact_version_id, decision, actor_user_id,
                 content_digest, idempotency_key, comment)
            VALUES (%s, %s, %s, %s, %s, %s, %s::uuid, %s)
            RETURNING id, job_id, artifact_version_id, decision, actor_user_id,
                      content_digest, idempotency_key, comment, created_at
            """,
            (
                decision_id, job_id, artifact_version_id, decision,
                actor_user_id, content_digest, idempotency_key, comment,
            ),
        )
        ret = cursor.fetchone()
        if not ret:
            return None
        fields = [
            "id", "job_id", "artifact_version_id", "decision",
            "actor_user_id", "content_digest", "idempotency_key",
            "comment", "created_at",
        ]
        return {name: _row_value(ret, i, name) for i, name in enumerate(fields)}