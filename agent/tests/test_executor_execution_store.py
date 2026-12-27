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