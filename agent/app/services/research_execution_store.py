"""Research execution store with explicit transaction boundaries.

This module provides a persistence/store API for the `research_executions` registry table
with coherent APIs, explicit transaction boundaries, and safe parameterized SQL queries.

Design principles:
- Explicit transactions despite autocommit pool configuration (Section 11 of design)
- Safe parameterized SQL to prevent injection
- Coherent transaction boundaries per contract v1.0 requirements
- Fencing tokens for lease operations (lease claim pattern with SKIP LOCKED)
- Idempotency-key digest semantics

Transaction invariants:
- All multi-statement operations wrap in BEGIN/COMMIT
- Lease claim uses SKIP LOCKED for contention-safe scanning
- Expiry enforcement sets tombstone fields and nullifies sensitive bodies post-7d retention
"""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Generator, Optional

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from typing import Union

# Type alias for store initialization - accepts either ConnectionPool (production) or Connection (test isolation)
StoreDataSource = Union[ConnectionPool, Any]  # Any = psycopg.Connection type


# Constants per contract v1.0 design S3
LEASE_DURATION_SECONDS: int = 60
HEARTBEAT_INTERVAL_SECONDS: int = 15
MAX_REQUEST_SIZE_KIB: int = 64
MAX_RESULT_SIZE_MIB: int = 2
RETENTION_DAYS: int = 7

# Error codes per contract v1.0 spec
ERROR_CODES = {
    "INVALID_REQUEST": "INVALID_REQUEST",
    "UNAUTHORIZED": "UNAUTHORIZED",
    "PAYLOAD_TOO_LARGE": "PAYLOAD_TOO_LARGE",
    "IDEMPOTENCY_CONFLICT": "IDEMPOTENCY_CONFLICT",
    "NOT_FOUND": "NOT_FOUND",
    "CAPACITY_UNAVAILABLE": "CAPACITY_UNAVAILABLE",
    "RESULT_TOO_LARGE": "RESULT_TOO_LARGE",
    "DEADLINE_EXCEEDED": "DEADLINE_EXCEEDED",
    "EXECUTION_RESULT_EXPIRED": "EXECUTION_RESULT_EXPIRED",
}


def sha256_hex(data: str) -> str:
    """Compute SHA-256 hex digest of UTF-8 encoded string."""
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


class ConnectionAdapter:
    """Adapter that wraps psycopg.Connection for test isolation scenarios.
    
    Used when store needs to operate on a pre-opened, externally-managed connection
    (e.g., isolated test fixture with outer transaction already started). Provides
    same interface as pool.connection() but yields the SAME connection instead of
    acquiring from pool.
    
    **Test Isolation Pattern**:
    - Outer transaction started BY TEST FIXTURE before store is created
    - Adapter.yield_connection() provides access to that connection
    - Store's transaction_context uses adapter to avoid creating new connections
    - All operations happen in outer transaction managed by test fixture
    - Rollback handled by fixture, not store
    """
    
    def __init__(self, conn: Any):  # psycopg.Connection type
        """
        Args:
            conn: Pre-opened psycopg.Connection with autocommit=False.
                  Outer transaction should be started externally before yielding this adapter.
        """
        self._conn = conn
    
    def connection(self):
        """Yield the same pre-opened connection (no pooling).
        
        Returns:
            Context manager that yields self._conn without opening/closing it.
            Caller is responsible for transaction management on this connection.
        """
        @contextmanager
        def inner():
            yield self._conn
        return inner()
    
    @property
    def closed(self) -> bool:
        """Delegated to wrapped connection."""
        return getattr(self._conn, 'closed', True)

    @property
    def is_open(self) -> bool:
        """Return truthy value (always open for test scenarios)."""
        return True

@contextmanager
def transaction_context(pool: StoreDataSource) -> Generator[Any, None, None]:
    """Context manager for explicit transaction.
    
    Given autocommit=True on the pool, every registry operation requires
    explicit BEGIN/COMMIT for correctness (Section 11 of design).
    
    **Adaptable to test isolation**:
    - Production: `pool` is ConnectionPool, opens new connections per call
    - Test: `pool` is ConnectionAdapter wrapping pre-opened Connection,
            yields SAME connection without creating new ones

    Args:
        pool: Either ConnectionPool (production) or ConnectionAdapter (test isolation)

    Yields:
        A cursor within an explicit transaction context
    """
    # Detect if we're using ConnectionAdapter for test isolation
    if isinstance(pool, ConnectionAdapter):
        # Test isolation mode: use pre-opened connection's transaction context
        with pool.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            try:
                yield cursor
            finally:
                if not cursor.closed:
                    cursor.close()
    else:
        # Production mode: use pool to acquire connections
        with pool.connection() as conn:
            with conn.transaction():
                cursor = conn.cursor(row_factory=dict_row)
                try:
                    yield cursor
                    cursor.close()
                except Exception:
                    if not cursor.closed:
                        cursor.close()
                    raise


def compute_idempotency_key_digest(idempotency_key: str) -> str:
    """Compute digest of Idempotency-Key header for lookup."""
    return sha256_hex(idempotency_key)


class ResearchExecutionStore:
    """Store API for research execution registry with explicit transactions.

    This store provides coherent APIs for POST/GET/DELETE operations,
    idempotency-key semantics, lease claim pattern, and expiry enforcement.
    
    **Initialization**:
    - Production: accepts ConnectionPool (creates new connections per operation)
    - Test isolation: accepts ConnectionAdapter wrapping pre-opened Connection
                    (uses same connection for all operations within outer transaction)
    """

    def __init__(self, source: StoreDataSource):
        """Initialize store with data source.

        Args:
            source: Either psycopg.ConnectionPool (production) or ConnectionAdapter 
                   (test isolation with pre-opened connection). For pure unit tests,
            a MagicMock is also accepted for methods that don't require DB access.
                    
                   For test isolation, pass:
                       adapter = ConnectionAdapter(pre_opened_connection)
                       store = ResearchExecutionStore(adapter)
        """
        from unittest.mock import MagicMock
        if isinstance(source, ConnectionAdapter):
            self._adapter = source
            self._pool: ConnectionPool | None = None
        elif isinstance(source, ConnectionPool):
            self._pool = source
            self._adapter = None
            if source.closed:
                raise RuntimeError("Pool must be open for research execution store")
        elif isinstance(source, MagicMock):
            # Accept MagicMock for pure unit tests that don't require DB
            self._pool = source
            self._adapter = None
        else:
            raise TypeError(
                f"Expected ConnectionPool or ConnectionAdapter, got {type(source).__name__}"
            )

    @property
    def _source(self) -> StoreDataSource:
        """Return source for transaction_context - adapter takes precedence."""
        return self._adapter if self._adapter is not None else self._pool

    # ==========================================================================
    # POST /v1/research-executions: Creation and Idempotency
    # ==========================================================================

    def create_execution(
        self,
        execution_id: str,
        job_id: str,
        attempt_id: str,
        idempotency_key: str,
        request_body: dict[str, Any],
        deadline_at: datetime,
    ) -> dict[str, Any]:
        """Create new execution record with explicit transaction.

        This is the POST endpoint implementation body: inserts execution row
        with state='accepted', persists request body and digests.

        Args:
            execution_id: Public correlation identity (UUID string)
            job_id: Backend ResearchJob ID (UUID string)
            attempt_id: Backend ResearchJobAttempt ID (UUID string)
            idempotency_key: HTTP header value for deduplication
            request_body: Canonical request payload dict (JSONB-compatible)
            deadline_at: Absolute deadline (datetime with timezone)

        Returns:
            Execution record dict with all fields post-insert

        Raises:
            RuntimeError: On database error or precondition failure
            ValueError: If idempotency conflict detected (should be checked before call)
        """
        execution_uuid = self._uuid_str_to_bytes(execution_id)
        job_uuid = self._uuid_str_to_bytes(job_id)
        attempt_uuid = self._uuid_str_to_bytes(attempt_id)
        key_digest = compute_idempotency_key_digest(idempotency_key)
        request_json = self._serialize_json(request_body)

        with transaction_context(self._source) as cursor:
            insert_sql = """
                INSERT INTO agent.research_executions (
                    execution_id, job_id, attempt_id, idempotency_key_digest,
                    request_body, request_digest, state, deadline_at
                ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, 'accepted', %s)
                RETURNING *;
            """

            cursor.execute(insert_sql, (
                execution_uuid, job_uuid, attempt_uuid, key_digest,
                request_json, sha256_hex(request_json), deadline_at
            ))

            row = cursor.fetchone()
            if not row:
                raise RuntimeError("Failed to create execution: no row returned")

            return self._row_to_dict(row)

    def check_idempotency_key_exists(
        self, idempotency_key_digest: str
    ) -> Optional[dict[str, Any]]:
        """Check if idempotency key already exists (for POST replay detection).

        Args:
            idempotency_key_digest: SHA-256 hex of Idempotency-Key header

        Returns:
            Row dict if exists, None otherwise
        """
        with self._source.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            try:
                cursor.execute(
                    "SELECT * FROM agent.research_executions WHERE idempotency_key_digest = %s LIMIT 1;",
                    (idempotency_key_digest,)
                )
                row = cursor.fetchone()
                return self._row_to_dict(row) if row else None
            finally:
                cursor.close()

    def check_execution_id_exists(self, execution_id: str) -> bool:
        """Check if execution_id already exists (collision detection).

        Args:
            execution_id: UUID string to check

        Returns:
            True if exists, False otherwise
        """
        with self._source.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            try:
                cursor.execute(
                    "SELECT 1 FROM agent.research_executions WHERE execution_id = %s::uuid LIMIT 1;",
                    (self._uuid_str_to_bytes(execution_id),)
                )
                return cursor.fetchone() is not None
            finally:
                cursor.close()

    def check_job_attempt_collision(
        self, job_id: str, attempt_id: str
    ) -> Optional[dict[str, Any]]:
        """Check for (job_id, attempt_id) collision with different identity.

        Args:
            job_id: Backend ResearchJob ID
            attempt_id: Backend ResearchJobAttempt ID

        Returns:
            Existing row dict if collision found, None otherwise
        """
        with self._source.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            try:
                cursor.execute(
                    "SELECT * FROM agent.research_executions WHERE job_id = %s::uuid AND attempt_id = %s::uuid LIMIT 1;",
                    (self._uuid_str_to_bytes(job_id), self._uuid_str_to_bytes(attempt_id))
                )
                row = cursor.fetchone()
                return self._row_to_dict(row) if row else None
            finally:
                cursor.close()

    # ==========================================================================
    # GET /v1/research-executions/{execution_id}: Polling and Expiry Enforcement
    # ==========================================================================

    def get_execution(self, execution_id: str) -> Optional[dict[str, Any]]:
        """Fetch execution by public ID.

        Args:
            execution_id: Public correlation identity

        Returns:
            Execution row dict if found, None otherwise
        """
        with self._source.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            try:
                cursor.execute(
                    "SELECT * FROM agent.research_executions WHERE execution_id = %s::uuid LIMIT 1;",
                    (self._uuid_str_to_bytes(execution_id),)
                )
                row = cursor.fetchone()
                return self._row_to_dict(row) if row else None
            finally:
                cursor.close()

    def enforce_expiry_and_create_tombstone(
        self, execution_id: str, current_time: datetime
    ) -> tuple[dict[str, Any], bool]:
        """Check expiry at GET time and create tombstone if past retention horizon.

        If execution is terminal (succeeded/failed/cancelled) and current_time > expiry_at:
        - Nullify request_body, result_body, error_body
        - Set is_tombstone=true
        - Return 410 response indicator with tombstone status

        Args:
            execution_id: Execution ID to check
            current_time: Current timestamp for comparison

        Returns:
            Tuple of (execution row dict, expiry_flag):
                - expiry_flag=True if past retention horizon and purged
                - expiry_flag=False if still within retention period or not terminal
        """
        existing = self.get_execution(execution_id)
        if not existing:
            raise RuntimeError(f"Execution not found: {execution_id}")

        is_terminal = existing.get("state") in ("succeeded", "failed", "cancelled")
        expiry_at_raw = existing.get("expiry_at")
        
        # Parse ISO string to datetime if needed (_row_to_dict converts datetime to ISO string)
        from datetime import datetime as dt
        if isinstance(expiry_at_raw, str):
            try:
                expiry_at = dt.fromisoformat(expiry_at_raw)
            except (ValueError, TypeError):
                expiry_at = None
        else:
            expiry_at = expiry_at_raw

        if is_terminal and expiry_at and current_time > expiry_at:
            # Purge sensitive bodies and set tombstone flag
            with transaction_context(self._source) as cursor:
                purge_sql = """
                    UPDATE agent.research_executions
                    SET request_body=NULL, result_body=NULL, error_body=NULL,
                        is_tombstone=TRUE
                    WHERE execution_id = %s;
                """
                cursor.execute(purge_sql, (self._uuid_str_to_bytes(execution_id),))

            # Refresh row after purge
            refreshed = self.get_execution(execution_id)
            return refreshed, True

        return existing, False

    # ==========================================================================
    # DELETE /v1/research-executions/{execution_id}: Cooperative Cancellation
    # ==========================================================================

    def request_cancellation(
        self, execution_id: str
    ) -> tuple[bool, dict[str, Any]]:
        """Request cooperative cancellation of non-terminal execution.

        If state is terminal (succeeded/failed/cancelled): return (False, unchanged row)
        If state is non-terminal: update to cancellation_requested with timestamp

        Args:
            execution_id: Execution ID to cancel

        Returns:
            Tuple of (cancellation_success_flag, execution_row_dict):
                - cancellation_success=False if already terminal (unchanged)
                - cancellation_success=True if successfully marked as requested
        """
        existing = self.get_execution(execution_id)
        if not existing:
            raise RuntimeError(f"Execution not found: {execution_id}")

        is_terminal = existing.get("state") in ("succeeded", "failed", "cancelled")
        if is_terminal:
            return False, existing

        # Non-terminal: mark cancellation_requested
        now = datetime.now(timezone.utc)
        with transaction_context(self._source) as cursor:
            update_sql = """
                UPDATE agent.research_executions
                SET state='cancellation_requested', cancellation_requested_at=%s
                WHERE execution_id = %s AND state != 'cancelled';
            """
            cursor.execute(update_sql, (now, self._uuid_str_to_bytes(execution_id)))

        refreshed = self.get_execution(execution_id)
        return True, refreshed

    # ==========================================================================
    # Worker Lease Operations: Claim, Heartbeat, Finalize
    # ==========================================================================

    def claim_work(
        self, current_time: datetime, lease_duration_seconds: int = LEASE_DURATION_SECONDS
    ) -> Optional[tuple[str, str, str]]:
        """Atomic claim of accepted/unclaimed OR expired-lease running work.

        Uses SKIP LOCKED for contention-safe scanning per contract v1.0 design S7.
        Assigns fresh fencing token (lease_token) and new lease expiry.

        Args:
            current_time: Current timestamp for query
            lease_duration_seconds: Lease duration in seconds (default 60s per design)

        Returns:
            Tuple of (execution_id, claim_fencing_token, prior_state):
                - prior_state='accepted' for first-claim on accepted row
                - prior_state='running' for reclaimed expired-running row
                - None if no work available
        """
        lease_expires_at = current_time + timedelta(seconds=lease_duration_seconds)
        fencing_token = self._generate_uuid()

        with transaction_context(self._source) as cursor:
            # Claim accepted unclaimed OR running with expired lease using SKIP LOCKED
            claim_sql = """
                UPDATE agent.research_executions e
                SET lease_token=%s, lease_expires_at=%s, state=CASE WHEN state='accepted' THEN 'running' ELSE state END
                FROM (
                    SELECT execution_id, state as prior_state
                    FROM agent.research_executions
                    WHERE state='accepted' AND lease_token IS NULL
                       OR (state='running' AND lease_expires_at <= %s)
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
            prior_state = row.get("prior_state", "running")  # Default to 'running' for expired reclaim
            return execution_id, fencing_token, prior_state

    def heartbeat(
        self,
        execution_id: str,
        lease_fencing_token: str,
        heartbeat_interval_seconds: int = HEARTBEAT_INTERVAL_SECONDS,
    ) -> bool:
        """Update heartbeat_at and lease_expires_at with fencing token check.

        Heartbeat must verify current fencing token matches before updating.
        This ensures a worker cannot heartbeat on behalf of another worker who
        obtained a new lease (fencing prevents split-brain).

        Args:
            execution_id: Execution ID to heartbeat
            lease_fencing_token: Current worker's lease token (must match row)
            heartbeat_interval_seconds: Interval for expiration extension (default 15s per design)

        Returns:
            True if heartbeat successful, False if fencing token mismatch or not found
        """
        now = datetime.now(timezone.utc)
        new_expires_at = now + timedelta(seconds=heartbeat_interval_seconds)

        updated = False
        with transaction_context(self._source) as cursor:
            update_sql = """
                UPDATE agent.research_executions
                SET heartbeat_at=%s, lease_expires_at=%s
                WHERE execution_id = %s::uuid AND lease_token = %s::uuid;
            """
            cursor.execute(update_sql, (
                now, new_expires_at,
                self._uuid_str_to_bytes(execution_id),
                self._uuid_str_to_bytes(lease_fencing_token)
            ))
            # Capture rowcount before transaction_context closes the cursor;
            # psycopg may report -1 after close, which is truthy but not a claim.
            updated = cursor.rowcount > 0

        return updated

    def update_progress(self, execution_id: str, lease_fencing_token: str, current_node: str) -> bool:
        """Persist the active research graph node for real-time progress (F6).

        Best-effort progress bookkeeping: updates current_node and
        node_updated_at only when the fencing token matches (the lease that
        currently owns the execution). Returns True when a row was updated,
        False on fencing mismatch or missing row. Callers must treat a False
        result as non-fatal and never let it interrupt the research run.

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
            update_sql = """
                UPDATE agent.research_executions
                SET current_node=%s, node_updated_at=%s
                WHERE execution_id = %s::uuid AND lease_token = %s::uuid;
            """
            cursor.execute(update_sql, (
                current_node, now,
                self._uuid_str_to_bytes(execution_id),
                self._uuid_str_to_bytes(lease_fencing_token)
            ))
            # Capture rowcount before transaction_context closes the cursor;
            # psycopg may report -1 after close, which is truthy but not a claim.
            updated = cursor.rowcount > 0

        return updated

    def finalize_execution(
        self,
        execution_id: str,
        state: str,
        result_body: Optional[dict[str, Any]] = None,
        error_code: Optional[str] = None,
        deadline_exceeded: bool = False,
        fencing_token: Optional[str] = None,
    ) -> dict[str, Any]:
        """Finalize execution with terminal state and result/error.

        Sets ended_at, computed expiry_at (7 days post-terminal), and writes
        result_body or error_body per contract v1.0 design S6.
        
        With fencing_token: only updates if current lease_token matches, preventing
        stale updates from workers who obtained a new lease.

        Args:
            execution_id: Execution ID to finalize
            state: Terminal state ('succeeded' or 'failed')
            result_body: Result payload dict for succeeded state, None for failed
            error_code: Error code string for failed state (e.g., "RESULT_TOO_LARGE")
            deadline_exceeded: If True, use DEADLINE_EXCEEDED error automatically
            fencing_token: Optional lease token to verify before update (design Section 7)

        Returns:
            Finalized execution row dict if finalized, None if fencing check failed or not found

        Raises:
            RuntimeError: On database error or precondition failure (e.g., execution not found)
        """
        existing = self.get_execution(execution_id)
        if not existing:
            raise RuntimeError(f"Execution not found: {execution_id}")

        if deadline_exceeded:
            error_code = "DEADLINE_EXCEEDED"
            result_body = None

        now = datetime.now(timezone.utc)
        expiry_at = now + timedelta(days=RETENTION_DAYS)

        with transaction_context(self._source) as cursor:
            # Build WHERE clause - include fencing check if token provided (Section 7)
            where_clauses = ["execution_id = %s"]
            params = [self._uuid_str_to_bytes(execution_id)]
            
            if fencing_token:
                where_clauses.append("lease_token = %s::uuid")
                params.append(self._uuid_str_to_bytes(fencing_token))
            
            finalize_sql = f"""
                UPDATE agent.research_executions
                SET state=%s, ended_at=%s, expiry_at=%s,
                    result_body=%s, error_code=%s, error_body=NULL
                WHERE {' AND '.join(where_clauses)};
            """

            final_params = (
                state, now, expiry_at,
                self._serialize_json(result_body) if result_body else None,
                error_code,  # Store literal error_code directly; CHAR(32) enforces length at DB
            ) + tuple(params)

            cursor.execute(finalize_sql, final_params)
            
            # Return None if fencing check failed (rowcount=0 due to token mismatch)
            # or execution not found (should be caught above but defensive check).
            if cursor.rowcount == 0:
                return None

        # Read only after the update transaction commits. Reading via a separate
        # pooled connection inside the transaction would return the old state.
        return self.get_execution(execution_id)

    # ==========================================================================
    # Cleanup Sweep: Periodic Expiry Enforcement (not lazy-GET-only purge)
    # ==========================================================================

    def run_cleanup_sweep(self, current_time: datetime) -> int:
        """Periodic cleanup sweep for expired terminal executions.

        This is NOT lazy-GET-only purge; ensures enforcement even for unpolled resources.
        Creates tombstones (nullifies bodies, sets is_tombstone=true) for all expired
        terminal rows per contract v1.0 design S6.

        Args:
            current_time: Current timestamp for comparison

        Returns:
            Number of rows affected (tombstoned), always non-negative integer
        """
        with transaction_context(self._source) as cursor:
            purge_sql = """
                UPDATE agent.research_executions
                SET request_body=NULL, result_body=NULL, error_body=NULL, is_tombstone=TRUE
                WHERE state IN ('succeeded', 'failed', 'cancelled')
                  AND expiry_at < %s;
            """

            cursor.execute(purge_sql, (current_time,))
        
        # Always return non-negative rowcount - psycopg returns -1 on some errors,
        # so we normalize to 0 in that case
        actual_rowcount = cursor.rowcount if 'cursor' in locals() else 0
        return max(0, actual_rowcount) if isinstance(actual_rowcount, int) else 0

    # ==========================================================================
    # Validation Helpers: Size Limits and Deadline Checks
    # ==========================================================================

    def validate_request_size(self, request_body: dict[str, Any]) -> tuple[bool, str]:
        """Validate request size against MAX_REQUEST_SIZE_KIB limit.

        Args:
            request_body: Request payload to size-check

        Returns:
            Tuple of (is_valid, error_message):
                - is_valid=True if within limit
                - is_valid=False and error_message explains rejection
        """
        size_bytes = len(self._serialize_json(request_body).encode("utf-8"))
        max_bytes = MAX_REQUEST_SIZE_KIB * 1024

        if size_bytes > max_bytes:
            return False, f"Request exceeds {MAX_REQUEST_SIZE_KIB} KiB limit ({size_bytes} bytes)"
        return True, ""

    def validate_result_size(self, result_body: dict[str, Any]) -> tuple[bool, str]:
        """Validate result size against MAX_RESULT_SIZE_MIB limit.

        Args:
            result_body: Result payload to size-check

        Returns:
            Tuple of (is_valid, error_message):
                - is_valid=True if within limit
                - is_valid=False and error_message explains rejection
        """
        size_bytes = len(self._serialize_json(result_body).encode("utf-8"))
        max_bytes = MAX_RESULT_SIZE_MIB * 1024 * 1024

        if size_bytes > max_bytes:
            return False, f"Result exceeds {MAX_RESULT_SIZE_MIB} MiB limit ({size_bytes} bytes)"
        return True, ""

    def validate_deadline(
        self, deadline_at: datetime, default_minutes: int = 15, max_minutes: int = 30
    ) -> tuple[bool, str]:
        """Validate deadline is in the future and within max bound.

        Args:
            deadline_at: Proposed deadline timestamp
            default_minutes: Default deadline minutes (default 15 per design)
            max_minutes: Maximum allowed deadline minutes (default 30 per design)

        Returns:
            Tuple of (is_valid, error_message):
                - is_valid=True if deadline acceptable
                - is_valid=False with explanation of rejection
        """
        now = datetime.now(timezone.utc)
        time_diff = deadline_at - now

        if time_diff.total_seconds() <= 0:
            return False, "Deadline must be in the future"

        deadline_minutes = time_diff.total_seconds() / 60

        if deadline_minutes > max_minutes:
            return False, f"Deadline exceeds maximum of {max_minutes} minutes (requested {deadline_minutes:.0f})"

        return True, ""

    # ==========================================================================
    # Private Helpers
    # ==========================================================================

    @staticmethod
    def _uuid_str_to_bytes(uuid_str) -> str:
        """Convert UUID value to 32-char hex string for SQL parameters.
        
        Handles both string input (validates and returns hex) and
        UUID object input from database rows (converts to hex).
        """
        from uuid import UUID
        # If already a UUID object, convert to hex
        if isinstance(uuid_str, UUID):
            return uuid_str.hex
        # If string, validate it's a proper UUID and return hex representation
        if isinstance(uuid_str, str):
            try:
                uuid_obj = UUID(hex=uuid_str)
                return uuid_obj.hex  # Return clean 32-char hex string
            except ValueError:
                raise ValueError(f"Invalid UUID string: {uuid_str}")
        # Fallback for unexpected types
        if uuid_str is None:
            return None
        raise TypeError(f"Cannot convert {type(uuid_str)} to UUID")

    @staticmethod
    def _generate_uuid() -> str:
        """Generate random UUID string for fencing tokens."""
        from uuid import uuid4
        return str(uuid4())

    @staticmethod
    def _serialize_json(data: Any) -> str:
        """Serialize dict to JSON string for JSONB storage."""
        import json
        return json.dumps(data, sort_keys=True, separators=(",", ":"))

    @staticmethod
    def _row_to_dict(row: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
        """Convert database row dict with UUID bytes/UUIDs/datetime to string representation."""
        from uuid import UUID as UUID_Type
        from datetime import datetime as dt_type
        if not row:
            return None

        result = {}
        for key, value in row.items():
            # Convert UUID objects to hex strings (psycopg returns UUID objects when ::uuid cast is used)
            if isinstance(value, UUID_Type):
                result[key] = str(value)  # Returns UUID with dashes like 'xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx'
                continue
            # Convert datetime to ISO format string for JSON serialization
            if isinstance(value, dt_type):
                result[key] = value.isoformat()
                continue
            # Convert UUID bytes back to hex strings (legacy case with binary uuid data)
            if isinstance(value, bytes) and key.endswith("_id"):
                try:
                    value = str(UUID_Type(bytes=value))
                except (ValueError, TypeError):
                    value = None
            elif isinstance(value, bytes):
                # Handle binary data that's not UUID
                try:
                    value = value.decode("utf-8") if key in ("error_code", "idempotency_key_digest") else str(value)
                except UnicodeDecodeError:
                    value = None

            result[key] = value

        return result


class ResearchExecutionStoreError(RuntimeError):
    """Base exception for research execution store errors."""
    pass


class IdempotencyConflictError(ResearchExecutionStoreError):
    """Raised on idempotency conflict detection (same key, different payload)."""
    def __init__(self, existing_execution_id: str, existing_state: str, message: str = "Idempotency conflict"):
        super().__init__(message)
        self.existing_execution_id = existing_execution_id
        self.existing_state = existing_state

class DeadlineExceededError(ResearchExecutionStoreError):
    """Raised when deadline is exceeded."""
    pass
