"""T9 PostgreSQL contract tests for the canonical ResearchExecutionStore.

These tests are opt-in and refuse to connect until the exact, disposable Docker
container and loopback port are verified. They never use the legacy 5432/5433
ports or the shared persistence.database_url() fixture.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.services.research_execution_store import ResearchExecutionStore


def _inspect_container(container_id: str) -> dict:
    result = subprocess.run(
        ["docker", "inspect", container_id],
        check=True,
        capture_output=True,
        text=True,
    )
    inspected = json.loads(result.stdout)
    if len(inspected) != 1:
        raise RuntimeError("T9 PostgreSQL container identity is ambiguous")
    return inspected[0]


@pytest.fixture(scope="module")
def t9_pool():
    """Verify the new container before the first database connection."""
    required = (
        "T9_PG_CONTAINER_ID",
        "T9_PG_IMAGE_ID",
        "T9_PG_PORT",
        "T9_PG_DATABASE",
    )
    values = {name: os.environ.get(name) for name in required}
    if not any(values.values()):
        pytest.skip("T9 isolated PostgreSQL target was not explicitly provisioned")
    if any(not value for value in values.values()):
        pytest.fail("T9 isolated PostgreSQL identity settings are incomplete")

    container_id = values["T9_PG_CONTAINER_ID"]
    image_id = values["T9_PG_IMAGE_ID"]
    port = int(values["T9_PG_PORT"])
    database = values["T9_PG_DATABASE"]
    if port in (5432, 5433) or not (1024 < port < 65536):
        pytest.fail("T9 PostgreSQL port is not the verified isolated high port")
    if not re.fullmatch(r"t9_isolated_[0-9a-f]{8}", database):
        pytest.fail("T9 PostgreSQL database name is not the run-specific test database")

    # Docker metadata is checked before psycopg opens any connection.
    container = _inspect_container(container_id)
    config_env = dict(
        item.split("=", 1) for item in container["Config"]["Env"] if "=" in item
    )
    bindings = container["HostConfig"]["PortBindings"]
    host_bindings = bindings.get("5432/tcp", [])
    published_bindings = container["NetworkSettings"]["Ports"].get("5432/tcp", [])
    mounts = container["Mounts"]
    if not (
        container["Id"] == container_id
        and container["Name"].startswith("/data-agent-t9-pg-")
        and container["Image"] == image_id
        and container["State"]["Status"] == "running"
        and container["State"].get("Health", {}).get("Status") == "healthy"
        and config_env.get("POSTGRES_DB") == database
        and config_env.get("POSTGRES_HOST_AUTH_METHOD") == "trust"
        and container["HostConfig"]["NetworkMode"] == "bridge"
        and not container["HostConfig"].get("Binds")
        and set(bindings) == {"5432/tcp"}
        and len(host_bindings) == 1
        and host_bindings[0]["HostIp"] == "127.0.0.1"
        and host_bindings[0]["HostPort"] in ("", str(port))
        and len(published_bindings) == 1
        and published_bindings[0]["HostIp"] == "127.0.0.1"
        and int(published_bindings[0]["HostPort"]) == port
        and len(mounts) == 1
        and mounts[0]["Type"] == "volume"
        and mounts[0]["Destination"] == "/var/lib/postgresql/data"
    ):
        pytest.fail("T9 PostgreSQL container no longer matches its isolated identity")

    volume_name = mounts[0]["Name"]
    volume = json.loads(
        subprocess.check_output(["docker", "volume", "inspect", volume_name], text=True)
    )[0]
    volume_users = subprocess.check_output(
        ["docker", "ps", "-aq", "--filter", f"volume={volume_name}"], text=True
    ).split()
    if volume["Driver"] != "local" or len(volume_users) != 1 or not volume_users[0].startswith(container_id[:12]):
        pytest.fail("T9 PostgreSQL data volume is not exclusive to the isolated container")

    dsn = f"postgresql://postgres@127.0.0.1:{port}/{database}"
    with psycopg.connect(
        dsn,
        connect_timeout=5,
        options="-c default_transaction_read_only=on",
    ) as identity_connection:
        if (
            identity_connection.info.host != "127.0.0.1"
            or str(identity_connection.info.port) != str(port)
            or identity_connection.info.dbname != database
        ):
            pytest.fail("T9 PostgreSQL driver connection identity mismatch")
        row = identity_connection.execute(
            "SELECT current_database(), inet_server_port()"
        ).fetchone()
        if row != (database, 5432):
            pytest.fail("T9 PostgreSQL server identity mismatch")

    pool = ConnectionPool(
        conninfo=dsn,
        min_size=1,
        max_size=8,
        kwargs={"row_factory": dict_row},
        open=True,
    )
    try:
        pool.wait(timeout=10)
        yield pool
    finally:
        pool.close()


@pytest.fixture(scope="module")
def t9_store(t9_pool):
    return ResearchExecutionStore(t9_pool)


@pytest.fixture(autouse=True)
def empty_only_our_disposable_database(t9_pool):
    """Isolate cases by clearing rows only in the verified new T9 database."""
    with t9_pool.connection() as connection:
        connection.execute("TRUNCATE TABLE agent.research_executions")


def _create_execution(store: ResearchExecutionStore, **overrides) -> dict:
    now = datetime.now(timezone.utc)
    execution_id = str(uuid4())
    values = {
        "execution_id": execution_id,
        "job_id": str(uuid4()),
        "attempt_id": str(uuid4()),
        "idempotency_key": f"t9-{uuid4()}",
        "request_body": {"purpose": "t9-postgres-validation"},
        "deadline_at": now + timedelta(hours=1),
    }
    values.update(overrides)
    return store.create_execution(**values)


def test_migration_created_contract_columns_and_indexes(t9_pool):
    with t9_pool.connection() as connection:
        columns = connection.execute(
            """
            SELECT column_name, data_type, character_maximum_length
            FROM information_schema.columns
            WHERE table_schema='agent' AND table_name='research_executions'
            """
        ).fetchall()
        column_map = {row["column_name"]: row for row in columns}
        expected_columns = {
            "execution_id", "job_id", "attempt_id", "idempotency_key_digest",
            "request_body", "request_digest", "state", "result_body", "error_code",
            "error_body", "created_at", "started_at", "ended_at", "deadline_at",
            "cancellation_requested_at", "cancelled_at", "expiry_at", "lease_token",
            "lease_expires_at", "heartbeat_at", "is_tombstone",
        }
        assert set(column_map) == expected_columns
        assert column_map["execution_id"]["data_type"] == "uuid"
        assert column_map["request_body"]["data_type"] == "jsonb"
        assert column_map["result_body"]["data_type"] == "jsonb"
        assert column_map["error_code"]["data_type"] == "character"
        assert column_map["error_code"]["character_maximum_length"] == 32
        assert column_map["lease_token"]["data_type"] == "uuid"
        assert column_map["lease_expires_at"]["data_type"] == "timestamp with time zone"

        indexes = connection.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname='agent' AND tablename='research_executions'"
        ).fetchall()
        check_constraints = connection.execute(
            """
            SELECT pg_get_constraintdef(oid) AS definition
            FROM pg_constraint
            WHERE conrelid='agent.research_executions'::regclass AND contype='c'
            """
        ).fetchall()
    assert {row["indexname"] for row in indexes} == {
        "research_executions_pkey",
        "idx_research_executions_job_attempt",
        "idx_research_executions_idempotency_key_digest",
        "idx_research_executions_request_digest",
        "idx_research_executions_state",
        "idx_research_executions_error_code",
        "idx_research_executions_expiry_at",
    }
    assert len(check_constraints) == 1
    state_constraint = check_constraints[0]["definition"]
    assert all(
        f"'{state}'" in state_constraint
        for state in ("accepted", "running", "cancellation_requested", "succeeded", "failed", "cancelled")
    )


def test_execution_persists_and_finalizes_without_cross_execution_leakage(t9_store):
    first = _create_execution(t9_store)
    second = _create_execution(t9_store)
    assert t9_store.get_execution(first["execution_id"])["state"] == "accepted"
    assert t9_store.get_execution(second["execution_id"])["state"] == "accepted"

    finalized = t9_store.finalize_execution(
        first["execution_id"],
        state="failed",
        error_code="RESULT_TOO_LARGE",
    )
    assert finalized["state"] == "failed"
    assert finalized["error_code"].strip() == "RESULT_TOO_LARGE"
    assert finalized["request_body"] == {"purpose": "t9-postgres-validation"}

    untouched = t9_store.get_execution(second["execution_id"])
    assert untouched["state"] == "accepted"
    assert untouched["error_code"] is None


def test_skip_locked_skips_a_row_locked_by_another_connection(t9_pool, t9_store):
    row = _create_execution(t9_store)
    locked_id = row["execution_id"]
    locker = t9_pool.getconn()
    locker.autocommit = True
    locker.execute("BEGIN")
    locker.execute(
        "SELECT execution_id FROM agent.research_executions WHERE execution_id=%s::uuid FOR UPDATE",
        (locked_id,),
    ).fetchone()
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(t9_store.claim_work, datetime.now(timezone.utc))
    timed_out = False
    result = None
    try:
        try:
            result = future.result(timeout=2)
        except TimeoutError:
            timed_out = True
    finally:
        locker.execute("ROLLBACK")
        t9_pool.putconn(locker)
    if timed_out:
        # Release the row lock before waiting, so a broken non-SKIP-LOCKED query
        # cannot hang the suite; its returned claim is isolated to this test row.
        future.result(timeout=5)
    executor.shutdown(wait=True, cancel_futures=True)
    assert not timed_out, "claim_work blocked instead of skipping the locked row"
    assert result is None


def test_concurrent_claims_assign_distinct_executions(t9_store):
    rows = [_create_execution(t9_store) for _ in range(2)]
    start = Barrier(2)

    def claim():
        start.wait(timeout=5)
        return t9_store.claim_work(datetime.now(timezone.utc))

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: claim(), range(2)))
    execution_ids = [result[0] for result in results if result is not None]
    assert len(execution_ids) == 2
    assert set(execution_ids) == {row["execution_id"] for row in rows}
    assert results[0][1] != results[1][1]


def test_lease_expiry_reclaim_heartbeat_and_fencing(t9_store):
    row = _create_execution(t9_store)
    now = datetime.now(timezone.utc)
    first_claim = t9_store.claim_work(now, lease_duration_seconds=5)
    assert first_claim is not None
    execution_id, first_token, prior_state = first_claim
    assert execution_id == row["execution_id"]
    assert prior_state == "accepted"

    assert t9_store.claim_work(now + timedelta(seconds=4), lease_duration_seconds=5) is None
    second_claim = t9_store.claim_work(now + timedelta(seconds=6), lease_duration_seconds=5)
    assert second_claim is not None
    assert second_claim[0] == execution_id
    assert second_claim[1] != first_token
    assert second_claim[2] == "running"
    stored_claim = t9_store.get_execution(execution_id)
    assert str(stored_claim["lease_token"]) == second_claim[1]
    assert str(stored_claim["lease_token"]) != first_token

    assert t9_store.heartbeat(execution_id, first_token) is False
    after_stale_heartbeat = t9_store.get_execution(execution_id)
    assert after_stale_heartbeat["heartbeat_at"] is None
    before_heartbeat = after_stale_heartbeat
    assert t9_store.heartbeat(execution_id, second_claim[1]) is True
    after_heartbeat = t9_store.get_execution(execution_id)
    assert after_heartbeat["heartbeat_at"] is not None
    assert datetime.fromisoformat(after_heartbeat["lease_expires_at"]) > datetime.fromisoformat(
        before_heartbeat["lease_expires_at"]
    )
    stale = t9_store.finalize_execution(
        execution_id, state="succeeded", result_body={"stale": True}, fencing_token=first_token
    )
    assert stale is None
    assert t9_store.get_execution(execution_id)["state"] == "running"

    finalized = t9_store.finalize_execution(
        execution_id,
        state="succeeded",
        result_body={"fresh": True},
        fencing_token=second_claim[1],
    )
    assert finalized["state"] == "succeeded"
    assert finalized["result_body"] == {"fresh": True}


def test_constraint_failure_rolls_back_and_connection_remains_usable(t9_store):
    row = _create_execution(t9_store)
    with pytest.raises(psycopg.errors.CheckViolation):
        t9_store.finalize_execution(row["execution_id"], state="not-a-terminal-state")

    after_rollback = t9_store.get_execution(row["execution_id"])
    assert after_rollback["state"] == "accepted"
    assert after_rollback["ended_at"] is None
    assert after_rollback["expiry_at"] is None

    finalized = t9_store.finalize_execution(
        row["execution_id"], state="failed", error_code="RECOVERY_FAILED"
    )
    assert finalized["state"] == "failed"
    assert finalized["error_code"].strip() == "RECOVERY_FAILED"
