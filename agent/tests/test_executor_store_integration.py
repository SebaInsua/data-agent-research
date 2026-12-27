"""Real-DB integration tests for the executor store lease lifecycle (S13).

Covers odd/tasks/executor-quality-wave-2.md S13: the real-DB coverage gaps for
`claim_work` (fresh claim, expired-lease re-claim, cancellation_requested claim),
`heartbeat`, and `finalize_execution` (success + failure with the error_body
persisted by S10). The four read paths are covered by
`test_executor_execution_store.py`; this file closes the lease-operations gap.

Follows the existing integration-marked pattern (same fixture shape and skip
behavior): requires APP_ENV=testing and DATA_AGENT_TEST_DATABASE_URL at
127.0.0.1:5433/test_research; migrations 005/007 are applied idempotently by the
fixture; every test runs inside an uncommitted transaction rolled back on
teardown, so no persistent state is left behind. When the test database is
unreachable every test skips cleanly.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest

from app.services.executor_execution_store import ExecutorExecutionStore
from app.services.research_execution_store import ConnectionAdapter

MIGRATION_005 = (
    Path(__file__).resolve().parent.parent / "migrations" / "005_create_executor_executions_table.sql"
)
MIGRATION_007 = (
    Path(__file__).resolve().parent.parent / "migrations" / "007_add_executor_progress_columns.sql"
)


def _strip_comments(text: str) -> list[str]:
    lines = [re.sub(r"--.*$", "", ln) for ln in text.splitlines()]
    return [stmt.strip() for stmt in "\n".join(lines).split(";") if stmt.strip()]


def _apply_migration_005(conn) -> None:
    """Apply migration 005 idempotently (CREATE ... IF NOT EXISTS throughout)."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'data_agent'")
        deploy_role_exists = cur.fetchone() is not None
        for stmt in _strip_comments(MIGRATION_005.read_text(encoding="utf-8")):
            if stmt.upper().startswith("GRANT") and not deploy_role_exists:
                # The deployment role is absent in the disposable test DB; grants
                # do not affect test correctness.
                continue
            cur.execute(stmt)


def _apply_migration_007(conn) -> None:
    """Apply migration 007 idempotently (ADD COLUMN IF NOT EXISTS throughout)."""
    with conn.cursor() as cur:
        for stmt in _strip_comments(MIGRATION_007.read_text(encoding="utf-8")):
            cur.execute(stmt)


@pytest.fixture
def env(monkeypatch):
    """ExecutorExecutionStore + raw connection over the real test DB (rollback-safe).

    The raw connection is exposed so tests can force lease expiry directly; all
    store operations and raw writes share the fixture's uncommitted transaction.
    """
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
        yield SimpleNamespace(store=ExecutorExecutionStore(ConnectionAdapter(conn)), conn=conn)
    finally:
        conn.rollback()
        conn.close()


def _create(env) -> dict[str, str]:
    """Create one execution row and return its identity fields."""
    execution_id = str(uuid4())
    job_id = str(uuid4())
    attempt_id = str(uuid4())
    deadline_at = datetime.now(timezone.utc) + timedelta(minutes=10)

    env.store.create_execution(
        execution_id=execution_id,
        job_id=job_id,
        attempt_id=attempt_id,
        idempotency_key=f"integration-key-{execution_id}",
        request_body={"brief": {"concept": {"title_stem": "integration"}}},
        deadline_at=deadline_at,
    )
    return {"execution_id": execution_id, "job_id": job_id, "attempt_id": attempt_id}


@pytest.mark.integration
def test_claim_work_claims_queued_row_and_reports_prior_state(env):
    """A queued unclaimed row is claimed with prior_state='queued'; the row moves
    to 'running' with a lease, and no further work remains."""
    ids = _create(env)

    claimed = env.store.claim_work(datetime.now(timezone.utc))
    assert claimed is not None
    execution_id, fencing_token, prior_state = claimed
    assert execution_id == ids["execution_id"]
    assert prior_state == "queued"

    row = env.store.get_execution(execution_id)
    assert row["state"] == "running"
    assert row["lease_token"] == fencing_token
    assert row["lease_expires_at"] is not None

    # The only row now holds a live lease: nothing left to claim.
    assert env.store.claim_work(datetime.now(timezone.utc)) is None


@pytest.mark.integration
def test_claim_work_reclaims_expired_lease(env):
    """A running row whose lease expired is re-claimable with prior_state='running'
    and a fresh fencing token (the old worker is fenced out)."""
    ids = _create(env)

    execution_id, first_token, prior_state = env.store.claim_work(datetime.now(timezone.utc))
    assert execution_id == ids["execution_id"]
    assert prior_state == "queued"

    # Force the lease into the past on the shared connection.
    env.conn.execute(
        "UPDATE agent.executor_executions SET lease_expires_at = NOW() - INTERVAL '1 hour' "
        "WHERE execution_id = %s::uuid",
        (execution_id,),
    )

    reclaimed = env.store.claim_work(datetime.now(timezone.utc))
    assert reclaimed is not None
    reclaimed_id, second_token, reclaimed_prior = reclaimed
    assert reclaimed_id == execution_id
    assert reclaimed_prior == "running"
    assert second_token != first_token

    row = env.store.get_execution(execution_id)
    assert row["lease_token"] == second_token


@pytest.mark.integration
def test_claim_work_claims_cancellation_requested_row(env):
    """A 'cancellation_requested' row is claimable so the worker can finalize it
    as cancelled instead of orphaning it; the row keeps its state on claim."""
    ids = _create(env)

    success, row = env.store.request_cancellation(ids["execution_id"])
    assert success is True

    claimed = env.store.claim_work(datetime.now(timezone.utc))
    assert claimed is not None
    execution_id, fencing_token, prior_state = claimed
    assert execution_id == ids["execution_id"]
    assert prior_state == "cancellation_requested"
    assert env.store.get_execution(execution_id)["state"] == "cancellation_requested"

    finalized = env.store.finalize_execution(execution_id, "cancelled", fencing_token=fencing_token)
    assert finalized["state"] == "cancelled"


@pytest.mark.integration
def test_heartbeat_extends_lease_only_with_matching_token(env):
    """Heartbeat with the current fencing token stamps heartbeat_at and extends
    the lease; a mismatched token changes nothing."""
    ids = _create(env)
    execution_id, fencing_token, _ = env.store.claim_work(datetime.now(timezone.utc))

    before = env.store.get_execution(execution_id)["lease_expires_at"]

    # Fencing mismatch: no write at all.
    assert env.store.heartbeat(execution_id, str(uuid4()), heartbeat_interval_seconds=3600) is False
    row = env.store.get_execution(execution_id)
    assert row["heartbeat_at"] is None
    assert row["lease_expires_at"] == before

    # Matching token: lease extended well past the original horizon.
    assert env.store.heartbeat(execution_id, fencing_token, heartbeat_interval_seconds=3600) is True
    row = env.store.get_execution(execution_id)
    assert row["heartbeat_at"] is not None
    assert row["lease_expires_at"] > before


@pytest.mark.integration
def test_finalize_success_persists_result_and_expiry(env):
    """Successful finalize sets the terminal state, result body, ended_at and
    expiry_at; error fields stay NULL."""
    ids = _create(env)
    execution_id, fencing_token, _ = env.store.claim_work(datetime.now(timezone.utc))

    result = {"ok": True, "warnings": []}
    finalized = env.store.finalize_execution(
        execution_id, "succeeded", result_body=result, fencing_token=fencing_token
    )

    assert finalized["state"] == "succeeded"
    assert finalized["result_body"] == result
    assert finalized["ended_at"] is not None
    assert finalized["expiry_at"] is not None
    assert finalized["error_code"] is None
    assert finalized["error_body"] is None


@pytest.mark.integration
def test_finalize_failure_persists_error_body_with_code_and_message(env):
    """S10: a failed finalize persists code + message as canonical JSON in
    error_body (TEXT column); result_body stays NULL."""
    ids = _create(env)
    execution_id, fencing_token, _ = env.store.claim_work(datetime.now(timezone.utc))

    finalized = env.store.finalize_execution(
        execution_id,
        "failed",
        error_code="EXECUTION_FAILED",
        error_detail="sección 2: timeout del LLM",
        fencing_token=fencing_token,
    )

    assert finalized["state"] == "failed"
    assert finalized["error_code"] == "EXECUTION_FAILED"
    assert finalized["result_body"] is None
    assert isinstance(finalized["error_body"], str)
    assert json.loads(finalized["error_body"]) == {
        "code": "EXECUTION_FAILED",
        "message": "sección 2: timeout del LLM",
    }