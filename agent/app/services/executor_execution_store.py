"""Executor execution store with explicit transaction boundaries.

Mirror of ResearchExecutionStore adapted to the executor stage (`agent.executor_executions`).
Initial state is 'queued' (executor contract: queued -> running -> succeeded/failed).

Shared infrastructure (transaction_context, ConnectionAdapter, digests, constants) is
imported from research_execution_store to avoid duplicating it. See odd/tasks/executor-agent.md S4.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Generator, Optional
from unittest.mock import MagicMock

from psycopg.rows import dict_row

from app.services.research_execution_store import (
    ConnectionAdapter,
    StoreDataSource,
    transaction_context,
    sha256_hex,
    compute_idempotency_key_digest,
    LEASE_DURATION_SECONDS,
    HEARTBEAT_INTERVAL_SECONDS,
    MAX_REQUEST_SIZE_KIB,
    MAX_RESULT_SIZE_MIB,
    RETENTION_DAYS,
    ERROR_CODES,
)

TABLE = "agent.executor_executions"
INITIAL_STATE = "queued"
TERMINAL_STATES = ("succeeded", "failed", "cancelled")


class ExecutorExecutionStoreError(RuntimeError):
    """Base exception for executor execution store errors."""


class ExecutorIdempotencyConflictError(ExecutorExecutionStoreError):
    """Raised on idempotency conflict detection (same key, different payload)."""

    def __init__(self, existing_execution_id: str, existing_state: str, message: str = "Idempotency conflict"):
        super().__init__(message)
        self.existing_execution_id = existing_execution_id
        self.existing_state = existing_state


class ExecutorDeadlineExceededError(ExecutorExecutionStoreError):
    """Raised when deadline is exceeded."""


class ExecutorExecutionStore:
    """Store API for the executor execution registry with explicit transactions.

    Same contract shape as ResearchExecutionStore: idempotency-key semantics,
    lease claim with fencing tokens (SKIP LOCKED), heartbeat, finalize, and
    retention/tombstone enforcement. Table and initial state differ.
    """

    def __init__(self, source: StoreDataSource):
        if isinstance(source, ConnectionAdapter):
            self._adapter = source
            self._pool: Optional[Any] = None
        elif isinstance(source, MagicMock):
            self._pool = source
            self._adapter = None
        else:
            # Production ConnectionPool.
            self._pool = source
            self._adapter = None
            if getattr(source, "closed", False):
                raise RuntimeError("Pool must be open for executor execution store")

    @property
    def _source(self) -> StoreDataSource:
        return self._adapter if self._adapter is not None else self._pool

    # ------------------------------------------------------------------
    # POST /v1/executor-executions: creation and idempotency
    # ------------------------------------------------------------------

    def create_execution(
        self,
        execution_id: str,
        job_id: str,
        attempt_id: str,
        idempotency_key: str,
        request_body: dict[str, Any],
        deadline_at: datetime,
    ) -> dict[str, Any]:
        """Insert a new executor execution with state='queued'."""
        execution_uuid = self._uuid_str_to_bytes(execution_id)
        job_uuid = self._uuid_str_to_bytes(job_id)
        attempt_uuid = self._uuid_str_to_bytes(attempt_id)
        key_digest = compute_idempotency_key_digest(idempotency_key)
        request_json = self._serialize_json(request_body)

        with transaction_context(self._source) as cursor:
            insert_sql = f"""
                INSERT INTO {TABLE} (
                    execution_id, job_id, attempt_id, idempotency_key_digest,
                    request_body, request_digest, state, deadline_at
                ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s)
                RETURNING *;
            """
            cursor.execute(insert_sql, (
                execution_uuid, job_uuid, attempt_uuid, key_digest,
                request_json, sha256_hex(request_json), INITIAL_STATE, deadline_at,
            ))
            row = cursor.fetchone()
            if not row:
                raise RuntimeError("Failed to create executor execution: no row returned")
            return self._row_to_dict(row)

    def check_idempotency_key_exists(self, idempotency_key_digest: str) -> Optional[dict[str, Any]]:
        with self._source.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            try:
                cursor.execute(
                    f"SELECT * FROM {TABLE} WHERE idempotency_key_digest = %s LIMIT 1;",
                    (idempotency_key_digest,),
                )
                row = cursor.fetchone()
                return self._row_to_dict(row) if row else None
            finally:
                cursor.close()

    def check_execution_id_exists(self, execution_id: str) -> bool:
        with self._source.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            try:
                cursor.execute(
                    f"SELECT 1 FROM {TABLE} WHERE execution_id = %s::uuid LIMIT 1;",
                    (self._uuid_str_to_bytes(execution_id),),
                )
                return cursor.fetchone() is not None
            finally:
                cursor.close()

    def check_job_attempt_collision(self, job_id: str, attempt_id: str) -> Optional[dict[str, Any]]:
        with self._source.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            try:
                cursor.execute(
                    f"SELECT * FROM {TABLE} WHERE job_id = %s::uuid AND attempt_id = %s::uuid LIMIT 1;",
                    (self._uuid_str_to_bytes(job_id), self._uuid_str_to_bytes(attempt_id)),
                )
                row = cursor.fetchone()
                return self._row_to_dict(row) if row else None
            finally:
                cursor.close()

    # ------------------------------------------------------------------
    # GET /v1/executor-executions/{execution_id}: polling and expiry
    # ------------------------------------------------------------------

    def get_execution(self, execution_id: str) -> Optional[dict[str, Any]]:
        with self._source.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            try:
                cursor.execute(
                    f"SELECT * FROM {TABLE} WHERE execution_id = %s::uuid LIMIT 1;",
                    (self._uuid_str_to_bytes(execution_id),),
                )
                row = cursor.fetchone()
                return self._row_to_dict(row) if row else None
            finally:
                cursor.close()

    def enforce_expiry_and_create_tombstone(
        self, execution_id: str, current_time: datetime
    ) -> tuple[dict[str, Any], bool]:
        existing = self.get_execution(execution_id)
        if not existing:
            raise RuntimeError(f"Executor execution not found: {execution_id}")

        is_terminal = existing.get("state") in TERMINAL_STATES
        expiry_at_raw = existing.get("expiry_at")
        from datetime import datetime as dt
        if isinstance(expiry_at_raw, str):
            try:
                expiry_at = dt.fromisoformat(expiry_at_raw)
            except (ValueError, TypeError):
                expiry_at = None
        else:
            expiry_at = expiry_at_raw

        if is_terminal and expiry_at and current_time > expiry_at:
            with transaction_context(self._source) as cursor:
                purge_sql = f"""
                    UPDATE {TABLE}
                    SET request_body=NULL, result_body=NULL, error_body=NULL,
                        is_tombstone=TRUE
                    WHERE execution_id = %s;
                """
                cursor.execute(purge_sql, (self._uuid_str_to_bytes(execution_id),))
            refreshed = self.get_execution(execution_id)
            return refreshed, True

        return existing, False

    # ------------------------------------------------------------------
    # Cooperative cancellation
    # ------------------------------------------------------------------

    def request_cancellation(self, execution_id: str) -> tuple[bool, dict[str, Any]]:
        existing = self.get_execution(execution_id)
        if not existing:
            raise RuntimeError(f"Executor execution not found: {execution_id}")

        if existing.get("state") in TERMINAL_STATES:
            return False, existing

        now = datetime.now(timezone.utc)
        with transaction_context(self._source) as cursor:
            update_sql = f"""
                UPDATE {TABLE}
                SET state='cancellation_requested', cancellation_requested_at=%s
                WHERE execution_id = %s AND state != 'cancelled';
            """
            cursor.execute(update_sql, (now, self._uuid_str_to_bytes(execution_id)))

        refreshed = self.get_execution(execution_id)
        return True, refreshed

    # ------------------------------------------------------------------
    # Worker lease operations: claim, heartbeat, finalize
    # ------------------------------------------------------------------

    def claim_work(
        self, current_time: datetime, lease_duration_seconds: int = LEASE_DURATION_SECONDS
    ) -> Optional[tuple[str, str, str]]:
        """Atomically claim queued (unclaimed) or expired-lease running work.

        Returns (execution_id, fencing_token, prior_state) or None when no work.
        prior_state='queued' for a fresh claim, 'running' for an expired reclaim.

        S2 (odd/tasks/executor-high-impact.md): 'cancellation_requested' rows are also
        claimable (unclaimed, or lease-expired), so a cancellation request recorded
        before dispatch is picked up and finalized as cancelled instead of being
        orphaned. The row keeps its 'cancellation_requested' state on claim; the worker
        sees prior_state='cancellation_requested' and finalizes without running the graph.
        """
        lease_expires_at = current_time + timedelta(seconds=lease_duration_seconds)
        fencing_token = self._generate_uuid()

        with transaction_context(self._source) as cursor:
            claim_sql = f"""
                UPDATE {TABLE} e
                SET lease_token=%s, lease_expires_at=%s, state=CASE WHEN state='{INITIAL_STATE}' THEN 'running' ELSE state END
                FROM (
                    SELECT execution_id, state as prior_state
                    FROM {TABLE}
                    WHERE (state='{INITIAL_STATE}' AND lease_token IS NULL)
                       OR (state='cancellation_requested' AND lease_token IS NULL)
                       OR (state IN ('running', 'cancellation_requested') AND lease_expires_at <= %s)
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                ) t
                WHERE e.execution_id = t.execution_id
                RETURNING e.execution_id, e.lease_token, t.prior_state;
            """
            cursor.execute(claim_sql, (fencing_token, lease_expires_at, current_time))
            row = cursor.fetchone()
            if not row:
                return None
            execution_id = str(row["execution_id"])
            prior_state = row.get("prior_state", "running")
            return execution_id, fencing_token, prior_state

    def heartbeat(
        self,
        execution_id: str,
        lease_fencing_token: str,
        heartbeat_interval_seconds: int = HEARTBEAT_INTERVAL_SECONDS,
    ) -> bool:
        now = datetime.now(timezone.utc)
        new_expires_at = now + timedelta(seconds=heartbeat_interval_seconds)

        updated = False
        with transaction_context(self._source) as cursor:
            update_sql = f"""
                UPDATE {TABLE}
                SET heartbeat_at=%s, lease_expires_at=%s
                WHERE execution_id = %s::uuid AND lease_token = %s::uuid;
            """
            cursor.execute(update_sql, (
                now, new_expires_at,
                self._uuid_str_to_bytes(execution_id),
                self._uuid_str_to_bytes(lease_fencing_token),
            ))
            updated = cursor.rowcount > 0
        return updated

    def update_progress(self, execution_id: str, lease_fencing_token: str, current_node: str) -> bool:
        """Persist the active executor graph node for real-time progress (S3/T3).

        Mirror of ResearchExecutionStore.update_progress (research_execution_store.py):
        best-effort progress bookkeeping — updates current_node and node_updated_at
        only when the fencing token matches (the lease that currently owns the
        execution). Returns True when a row was updated, False on fencing mismatch
        or missing row. Callers must treat a False result as non-fatal and never
        let it interrupt the executor run.

        Args:
            execution_id: Execution ID whose progress is updated
            lease_fencing_token: Current worker's lease token (must match row)
            current_node: Name of the graph node currently executing

        Returns:
            True if the progress row was updated, False otherwise
        """
        now = datetime.now(timezone.utc)

        updated = False
        with transaction_context(self._source) as cursor:
            update_sql = f"""
                UPDATE {TABLE}
                SET current_node=%s, node_updated_at=%s
                WHERE execution_id = %s::uuid AND lease_token = %s::uuid;
            """
            cursor.execute(update_sql, (
                current_node, now,
                self._uuid_str_to_bytes(execution_id),
                self._uuid_str_to_bytes(lease_fencing_token),
            ))
            # Capture rowcount before transaction_context closes the cursor;
            # psycopg may report -1 after close, which is truthy but not a claim.
            updated = cursor.rowcount > 0

        return updated

    def mark_started(self, execution_id: str, lease_fencing_token: str) -> bool:
        """Stamp ``started_at`` for the execution the worker is about to run (S11).

        Odd/tasks/executor-quality-wave-2.md S11: nobody set ``started_at`` although
        the GET exposes it. This is fenced on the lease token like heartbeat /
        update_progress — only the worker that currently owns the lease can stamp it.
        Best-effort observability: callers treat False or a raise as non-fatal.
        """
        now = datetime.now(timezone.utc)

        updated = False
        with transaction_context(self._source) as cursor:
            update_sql = f"""
                UPDATE {TABLE}
                SET started_at=%s
                WHERE execution_id = %s::uuid AND lease_token = %s::uuid;
            """
            cursor.execute(update_sql, (
                now,
                self._uuid_str_to_bytes(execution_id),
                self._uuid_str_to_bytes(lease_fencing_token),
            ))
            updated = cursor.rowcount > 0
        return updated

    def finalize_execution(
        self,
        execution_id: str,
        state: str,
        result_body: Optional[dict[str, Any]] = None,
        error_code: Optional[str] = None,
        error_detail: Optional[str] = None,
        deadline_exceeded: bool = False,
        fencing_token: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Finalize an execution into a terminal state.

        S10 (odd/tasks/executor-quality-wave-2.md): a failed finalization with an
        ``error_detail`` persists the error detail as canonical JSON
        ``{"code": ..., "message": ...}`` in ``error_body`` (TEXT column) so root
        causes survive post-mortem; the detail carries no secrets or credentials.
        Success and detail-less failures keep ``error_body`` NULL (previous shape).
        """
        existing = self.get_execution(execution_id)
        if not existing:
            raise RuntimeError(f"Executor execution not found: {execution_id}")

        if deadline_exceeded:
            error_code = "DEADLINE_EXCEEDED"
            result_body = None

        error_body = None
        if state == "failed" and error_detail is not None:
            import json
            # ensure_ascii=False keeps the message human-readable UTF-8 in the TEXT
            # column; both forms parse identically with json.loads.
            error_body = json.dumps(
                {"code": error_code or "EXECUTION_FAILED", "message": error_detail},
                sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            )

        now = datetime.now(timezone.utc)
        expiry_at = now + timedelta(days=RETENTION_DAYS)

        with transaction_context(self._source) as cursor:
            where_clauses = ["execution_id = %s"]
            params = [self._uuid_str_to_bytes(execution_id)]
            if fencing_token:
                where_clauses.append("lease_token = %s::uuid")
                params.append(self._uuid_str_to_bytes(fencing_token))

            finalize_sql = f"""
                UPDATE {TABLE}
                SET state=%s, ended_at=%s, expiry_at=%s,
                    result_body=%s, error_code=%s, error_body=%s
                WHERE {' AND '.join(where_clauses)};
            """
            final_params = (
                state, now, expiry_at,
                self._serialize_json(result_body) if result_body else None,
                error_code,
                error_body,
            ) + tuple(params)
            cursor.execute(finalize_sql, final_params)
            if cursor.rowcount == 0:
                return None

        return self.get_execution(execution_id)

    # ------------------------------------------------------------------
    # Cleanup sweep
    # ------------------------------------------------------------------

    def run_cleanup_sweep(self, current_time: datetime) -> int:
        with transaction_context(self._source) as cursor:
            purge_sql = f"""
                UPDATE {TABLE}
                SET request_body=NULL, result_body=NULL, error_body=NULL, is_tombstone=TRUE
                WHERE state IN ('succeeded', 'failed', 'cancelled')
                  AND expiry_at < %s;
            """
            cursor.execute(purge_sql, (current_time,))
            actual_rowcount = cursor.rowcount
        return max(0, actual_rowcount) if isinstance(actual_rowcount, int) else 0

    # ------------------------------------------------------------------
    # Validation helpers
    # ------------------------------------------------------------------

    def validate_request_size(self, request_body: dict[str, Any]) -> tuple[bool, str]:
        size_bytes = len(self._serialize_json(request_body).encode("utf-8"))
        max_bytes = MAX_REQUEST_SIZE_KIB * 1024
        if size_bytes > max_bytes:
            return False, f"Request exceeds {MAX_REQUEST_SIZE_KIB} KiB limit ({size_bytes} bytes)"
        return True, ""

    def validate_result_size(self, result_body: dict[str, Any]) -> tuple[bool, str]:
        size_bytes = len(self._serialize_json(result_body).encode("utf-8"))
        max_bytes = MAX_RESULT_SIZE_MIB * 1024 * 1024
        if size_bytes > max_bytes:
            return False, f"Result exceeds {MAX_RESULT_SIZE_MIB} MiB limit ({size_bytes} bytes)"
        return True, ""

    def validate_deadline(
        self, deadline_at: datetime, default_minutes: int = 15, max_minutes: int = 30
    ) -> tuple[bool, str]:
        now = datetime.now(timezone.utc)
        time_diff = deadline_at - now
        if time_diff.total_seconds() <= 0:
            return False, "Deadline must be in the future"
        deadline_minutes = time_diff.total_seconds() / 60
        if deadline_minutes > max_minutes:
            return False, f"Deadline exceeds maximum of {max_minutes} minutes (requested {deadline_minutes:.0f})"
        return True, ""

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _uuid_str_to_bytes(uuid_str) -> Optional[str]:
        from uuid import UUID
        if isinstance(uuid_str, UUID):
            return uuid_str.hex
        if isinstance(uuid_str, str):
            try:
                return UUID(hex=uuid_str).hex
            except ValueError:
                raise ValueError(f"Invalid UUID string: {uuid_str}")
        if uuid_str is None:
            return None
        raise TypeError(f"Cannot convert {type(uuid_str)} to UUID")

    @staticmethod
    def _generate_uuid() -> str:
        from uuid import uuid4
        return str(uuid4())

    @staticmethod
    def _serialize_json(data: Any) -> str:
        import json
        return json.dumps(data, sort_keys=True, separators=(",", ":"))

    @staticmethod
    def _row_to_dict(row: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
        from uuid import UUID as UUID_Type
        from datetime import datetime as dt_type
        if not row:
            return None

        result = {}
        for key, value in row.items():
            if isinstance(value, UUID_Type):
                result[key] = str(value)
                continue
            if isinstance(value, dt_type):
                result[key] = value.isoformat()
                continue
            if isinstance(value, bytes) and key.endswith("_id"):
                try:
                    value = str(UUID_Type(bytes=value))
                except (ValueError, TypeError):
                    value = None
            elif isinstance(value, bytes):
                try:
                    value = value.decode("utf-8") if key in ("error_code", "idempotency_key_digest") else str(value)
                except UnicodeDecodeError:
                    value = None
            result[key] = value
        return result