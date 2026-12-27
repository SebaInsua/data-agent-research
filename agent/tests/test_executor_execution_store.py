"""Regression tests for the REAL ExecutorExecutionStore against the test database.

Bug class (odd/tasks/executor-agent.md T5): ExecutorExecutionStore methods
(`check_idempotency_key_exists`, `check_execution_id_exists`,
`check_job_attempt_collision`, `get_execution`) call
`conn.cursor(row_factory=dict_row)` directly in this module. Before the fix,
`dict_row` was not imported in `agent/app/services/executor_execution_store.py`,
so every such call raised `NameError: name 'dict_row' is not defined` at
runtime. The route tests (`agent/tests/test_executor_routes.py`) use an
in-memory FakeExecutorStore, so the real store code path was never exercised
by the suite; these tests close that gap.

Note: `create_execution` and the lease operations route through
`transaction_context` (imported from research_execution_store), whose
`dict_row` resolves in that module's own namespace; the methods that reference
the executor module's `dict_row` global directly are the ones listed above.

Environment: requires APP_ENV=testing and DATA_AGENT_TEST_DATABASE_URL
(host 127.0.0.1, port 5433, dbname test_research) per
`validate_test_environment()`. Migration 005 is applied idempotently by the
fixture. All row writes happen inside an uncommitted transaction that is
rolled back on teardown, so no persistent state is left behind.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

import psycopg
import pytest

from app.services.executor_execution_store import ExecutorExecutionStore
from app.services.research_execution_store import (
    ConnectionAdapter,
    compute_idempotency_key_digest,
    sha256_hex,
)

MIGRATION_005 = (
    Path(__file__).resolve().parent.parent / "migrations" / "005_create_executor_executions_table.sql"
)
MIGRATION_007 = (
    Path(__file__).resolve().parent.parent / "migrations" / "007_add_executor_progress_columns.sql"
)


def _migration_statements() -> list[str]:
    """Return migration 005 DDL statements with comment lines stripped."""
    text = MIGRATION_005.read_text(encoding="utf-8")
    # Strip comments (the migration has no string literals containing '--'),
    # including inline trailing comments that themselves contain ';'.
    lines = [re.sub(r"--.*$", "", ln) for ln in text.splitlines()]
    return [stmt.strip() for stmt in "\n".join(lines).split(";") if stmt.strip()]


def _apply_migration_005(conn) -> None:
    """Apply migration 005 idempotently (CREATE ... IF NOT EXISTS throughout)."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'data_agent'")
        deploy_role_exists = cur.fetchone() is not None
        for stmt in _migration_statements():
            if stmt.upper().startswith("GRANT") and not deploy_role_exists:
                # The deployment role `data_agent` is not present in the
                # disposable test database; grants do not affect test
                # correctness. The migration file itself is left untouched.
                continue
            cur.execute(stmt)


def _apply_migration_007(conn) -> None:
    """Apply migration 007 idempotently (ADD COLUMN IF NOT EXISTS throughout)."""
    text = MIGRATION_007.read_text(encoding="utf-8")
    lines = [re.sub(r"--.*$", "", ln) for ln in text.splitlines()]
    with conn.cursor() as cur:
        for stmt in [s.strip() for s in "\n".join(lines).split(";") if s.strip()]:
            cur.execute(stmt)


@pytest.fixture
def store(monkeypatch):
    """ExecutorExecutionStore over a real test-database connection (rollback-safe)."""
    monkeypatch.setenv("APP_ENV", "testing")

    from app.services.database_service import get_validated_test_dsn

    dsn = get_validated_test_dsn()

    try:
        conn = psycopg.connect(dsn, connect_timeout=5)
    except psycopg.OperationalError:
        pytest.skip("test database unavailable (127.0.0.1:5433/test_research)")

    try:
        _apply_migration_005(conn)
        _apply_migration_007(conn)
        conn.commit()
        yield ExecutorExecutionStore(ConnectionAdapter(conn))
    finally:
        conn.rollback()
        conn.close()


def _create_sample_execution(store: ExecutorExecutionStore) -> dict[str, str]:
    """Create one execution row and return its identity fields."""
    execution_id = str(uuid4())
    job_id = str(uuid4())
    attempt_id = str(uuid4())
    deadline_at = datetime.now(timezone.utc) + timedelta(minutes=10)

    row = store.create_execution(
        execution_id=execution_id,
        job_id=job_id,
        attempt_id=attempt_id,
        idempotency_key=f"executor-key-{execution_id}",
        request_body={"brief": f"regression-{execution_id}"},
        deadline_at=deadline_at,
    )
    assert row["state"] == "queued"  # executor contract initial state
    return {"execution_id": execution_id, "job_id": job_id, "attempt_id": attempt_id}


@pytest.mark.integration
def test_create_execution_persists_queued_row_and_get_execution_reads_it(store):
    """create_execution inserts state='queued'; get_execution (dict_row path) reads it back."""
    ids = _create_sample_execution(store)

    fetched = store.get_execution(ids["execution_id"])
    assert fetched is not None
    assert fetched["execution_id"] == ids["execution_id"]
    assert fetched["job_id"] == ids["job_id"]
    assert fetched["attempt_id"] == ids["attempt_id"]
    assert fetched["state"] == "queued"


@pytest.mark.integration
def test_check_idempotency_key_exists_finds_created_execution(store):
    """check_idempotency_key_exists (dict_row path) finds the created row; misses return None."""
    ids = _create_sample_execution(store)

    digest = compute_idempotency_key_digest(f"executor-key-{ids['execution_id']}")
    row = store.check_idempotency_key_exists(digest)
    assert row is not None
    assert row["execution_id"] == ids["execution_id"]

    assert store.check_idempotency_key_exists(sha256_hex("no-such-key")) is None


@pytest.mark.integration
def test_request_cancellation_marks_row_and_claim_returns_it_for_finalization(store):
    """S2 (odd/tasks/executor-high-impact.md): request_cancellation moves a queued row to
    'cancellation_requested'; claim_work must still return it (unclaimed) so the worker
    can finalize it as cancelled instead of orphaning it, and claim reports the
    cancellation as prior_state. Terminal rows are not cancellable."""
    ids = _create_sample_execution(store)

    success, row = store.request_cancellation(ids["execution_id"])
    assert success is True
    assert row["state"] == "cancellation_requested"
    assert row.get("cancellation_requested_at")

    claimed = store.claim_work(datetime.now(timezone.utc))
    assert claimed is not None
    execution_id, fencing_token, prior_state = claimed
    assert execution_id == ids["execution_id"]
    assert prior_state == "cancellation_requested"

    finalized = store.finalize_execution(execution_id, "cancelled", fencing_token=fencing_token)
    assert finalized is not None
    assert finalized["state"] == "cancelled"


@pytest.mark.integration
def test_request_cancellation_on_terminal_state_returns_false_unchanged(store):
    """S2: a terminal execution cannot be cancelled; the store reports (False, existing)"""
    ids = _create_sample_execution(store)
    store.finalize_execution(ids["execution_id"], "succeeded", result_body={"ok": True})

    success, row = store.request_cancellation(ids["execution_id"])
    assert success is False
    assert row["state"] == "succeeded"
    assert not row.get("cancellation_requested_at")


class TestUpdateProgress:
    """S3 (odd/tasks/executor-high-impact.md): ExecutorExecutionStore.update_progress
    persists the active graph node with fencing, mirroring research_execution_store."""

    def _run_update(self, rowcount):
        return self._run_update_with_ids(str(uuid4()), str(uuid4()), rowcount)

    def _run_update_with_ids(self, execution_id, fencing_token, rowcount):
        class FakeCursor:
            def __init__(self):
                self.rowcount = rowcount
                self.sql = None
                self.params = None

            def execute(self, sql, params):
                self.sql = sql
                self.params = params

        fake_cursor = FakeCursor()
        mock_txn = MagicMock()
        mock_txn.__enter__ = lambda s: fake_cursor
        mock_txn.__exit__ = lambda s, *a: None

        unit_store = ExecutorExecutionStore(MagicMock())
        with patch(
            "app.services.executor_execution_store.transaction_context",
            return_value=mock_txn,
        ):
            result = unit_store.update_progress(execution_id, fencing_token, "content_generator")
        return result, fake_cursor

    def test_update_progress_sets_current_node_with_fencing(self):
        """Fencing match (rowcount > 0) -> True; the UPDATE sets both progress columns
        and fences on lease_token."""
        result, cursor = self._run_update(rowcount=1)

        assert result is True, "update_progress should report a row updated"
        assert cursor.sql is not None, "update_progress must execute an UPDATE"
        assert "current_node" in cursor.sql, "must set current_node"
        assert "node_updated_at" in cursor.sql, "must set node_updated_at"
        assert "lease_token" in cursor.sql, "must fence on lease_token"

    def test_update_progress_returns_false_on_fencing_mismatch(self):
        """Fencing mismatch (rowcount == 0) -> False; callers treat it as non-fatal."""
        result, _cursor = self._run_update(rowcount=0)
        assert result is False

    def test_update_progress_raises_on_malformed_fencing_token(self):
        """S3 boundary: a malformed UUID raises (never silently succeeds);
        report_node_progress's swallow-all is what keeps the graph safe."""
        with pytest.raises(ValueError):
            self._run_update_with_ids("not-a-uuid", "also-bad", rowcount=1)


@pytest.mark.integration
def test_update_progress_fences_on_lease_token_and_get_execution_reads_it(store):
    """S3: against the real test DB, update_progress writes current_node/node_updated_at
    only when the fencing token matches; get_execution reads them back."""
    ids = _create_sample_execution(store)
    claimed = store.claim_work(datetime.now(timezone.utc))
    assert claimed is not None
    execution_id, fencing_token, prior_state = claimed
    assert execution_id == ids["execution_id"]

    # Fencing mismatch: another worker's token must not write.
    assert store.update_progress(execution_id, str(uuid4()), "content_generator") is False
    row = store.get_execution(execution_id)
    assert row.get("current_node") is None
    assert row.get("node_updated_at") is None

    # Matching token: progress is written and readable through get_execution.
    assert store.update_progress(execution_id, fencing_token, "content_generator") is True
    row = store.get_execution(execution_id)
    assert row["current_node"] == "content_generator"
    assert row.get("node_updated_at") is not None


class TestFinalizeErrorBody:
    """S10 (odd/tasks/executor-quality-wave-2.md): a failed finalize persists the
    error detail (code + message, canonical JSON) in error_body; success and
    detail-less failures keep error_body NULL (previous behavior preserved)."""

    def _run_finalize(self, **kwargs):
        class FakeCursor:
            def __init__(self):
                self.rowcount = 1
                self.sql = None
                self.params = None

            def execute(self, sql, params):
                self.sql = sql
                self.params = params

        fake_cursor = FakeCursor()
        mock_txn = MagicMock()
        mock_txn.__enter__ = lambda s: fake_cursor
        mock_txn.__exit__ = lambda s, *a: None

        # get_execution runs first inside finalize: feed it a real row through the
        # mock cursor chain (an empty dict would be falsy -> not-found RuntimeError).
        source = MagicMock()
        source.connection.return_value.__enter__.return_value \
            .cursor.return_value.fetchone.return_value = {"execution_id": str(uuid4()), "state": "running"}
        unit_store = ExecutorExecutionStore(source)
        with patch(
            "app.services.executor_execution_store.transaction_context",
            return_value=mock_txn,
        ):
            result = unit_store.finalize_execution(str(uuid4()), **kwargs)
        return result, fake_cursor

    def test_failed_finalize_persists_error_body_code_and_message(self):
        """Failed finalize with error_detail writes canonical JSON {code, message}."""
        result, cursor = self._run_finalize(
            state="failed",
            error_code="EXECUTION_FAILED",
            error_detail="sección 2: timeout del LLM",
            fencing_token=str(uuid4()),
        )
        assert "error_body=%s" in cursor.sql, "finalize must write error_body, not NULL"
        # Param order: state, ended_at, expiry_at, result_body, error_code,
        # error_body, then the WHERE-clause params (execution_id, fencing).
        expected = '{"code":"EXECUTION_FAILED","message":"sección 2: timeout del LLM"}'
        assert cursor.params[5] == expected
        assert result is not None

    def test_success_finalize_keeps_error_body_null(self):
        """Success finalization never writes error_body (preserved behavior)."""
        _result, cursor = self._run_finalize(
            state="succeeded",
            result_body={"ok": True},
            fencing_token=str(uuid4()),
        )
        assert cursor.params[5] is None

    def test_failed_without_detail_keeps_error_body_null(self):
        """A failed finalize without error_detail keeps the previous NULL shape."""
        _result, cursor = self._run_finalize(
            state="failed",
            error_code="EXECUTION_FAILED",
            fencing_token=str(uuid4()),
        )
        assert cursor.params[5] is None


class TestMarkStarted:
    """S11 (odd/tasks/executor-quality-wave-2.md): mark_started stamps started_at
    fenced on the lease token, mirroring heartbeat/update_progress."""

    def _run_mark_started(self, rowcount):
        class FakeCursor:
            def __init__(self):
                self.rowcount = rowcount
                self.sql = None
                self.params = None

            def execute(self, sql, params):
                self.sql = sql
                self.params = params

        fake_cursor = FakeCursor()
        mock_txn = MagicMock()
        mock_txn.__enter__ = lambda s: fake_cursor
        mock_txn.__exit__ = lambda s, *a: None

        unit_store = ExecutorExecutionStore(MagicMock())
        with patch(
            "app.services.executor_execution_store.transaction_context",
            return_value=mock_txn,
        ):
            result = unit_store.mark_started(str(uuid4()), str(uuid4()))
        return result, fake_cursor

    def test_mark_started_sets_started_at_with_fencing(self):
        result, cursor = self._run_mark_started(rowcount=1)
        assert result is True
        assert "started_at" in cursor.sql
        assert "lease_token" in cursor.sql

    def test_mark_started_returns_false_on_fencing_mismatch(self):
        result, _cursor = self._run_mark_started(rowcount=0)
        assert result is False


@pytest.mark.integration
def test_check_execution_id_and_job_attempt_collision_use_dict_row(store):
    """check_execution_id_exists and check_job_attempt_collision (dict_row paths) work."""
    ids = _create_sample_execution(store)

    assert store.check_execution_id_exists(ids["execution_id"]) is True
    assert store.check_execution_id_exists(str(uuid4())) is False

    collision = store.check_job_attempt_collision(ids["job_id"], ids["attempt_id"])
    assert collision is not None
    assert collision["execution_id"] == ids["execution_id"]

    assert store.check_job_attempt_collision(str(uuid4()), str(uuid4())) is None