"""T9 durable recovery across an actual child-process interruption.

Opt-in only. The fixture proves the dedicated Docker target's identity before
opening PostgreSQL. Each worker child uses the canonical Data Agent bounded
worker with a real PostgresSaver and a deterministic LangGraph graph; no external
research providers or existing service processes are involved.
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import TypedDict
from uuid import uuid4

import psycopg
import pytest
from fastapi import FastAPI

from app.services.database_service import (
    create_async_research_resources,
    create_database_resources,
)
from app.services.research_execution_store import (
    HEARTBEAT_INTERVAL_SECONDS,
    LEASE_DURATION_SECONDS,
    ResearchExecutionStore,
)

EXPECTED_IMAGE_ID = "sha256:a0aa83bb6b608d6d3471e79745b6be0fd25f09d1ae6a2ad87bb4b0074816ffbf"
PREVIOUS_T9_PORT = 44811
AGENT_ROOT = Path(__file__).resolve().parents[3]


def _inspect_container(container_id: str) -> dict:
    result = subprocess.run(
        ["docker", "inspect", container_id],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    inspected = json.loads(result.stdout)
    if len(inspected) != 1:
        raise RuntimeError("T9 recovery PostgreSQL container identity is ambiguous")
    return inspected[0]


@pytest.fixture
def recovery_database(monkeypatch):
    """Verify Docker and server identity before any writable DB operation."""
    required = (
        "T9_RECOVERY_PG_CONTAINER_ID",
        "T9_RECOVERY_PG_IMAGE_ID",
        "T9_RECOVERY_PG_PORT",
        "T9_RECOVERY_PG_DATABASE",
    )
    values = {name: os.environ.get(name) for name in required}
    if not any(values.values()):
        pytest.skip("T9 recovery PostgreSQL target was not explicitly provisioned")
    if any(not value for value in values.values()):
        pytest.fail("T9 recovery PostgreSQL identity settings are incomplete")

    container_id = values["T9_RECOVERY_PG_CONTAINER_ID"]
    image_id = values["T9_RECOVERY_PG_IMAGE_ID"]
    port = int(values["T9_RECOVERY_PG_PORT"])
    database = values["T9_RECOVERY_PG_DATABASE"]
    if image_id != EXPECTED_IMAGE_ID:
        pytest.fail("T9 recovery PostgreSQL image is not the pinned local image")
    if port in (5432, 5433, PREVIOUS_T9_PORT) or not (1024 < port < 65536):
        pytest.fail("T9 recovery PostgreSQL port is not a distinct isolated high port")
    if not re.fullmatch(r"t9_recovery_[0-9a-f]{8}", database):
        pytest.fail("T9 recovery database name is not run-specific")

    container = _inspect_container(container_id)
    config_env = dict(
        item.split("=", 1) for item in container["Config"]["Env"] if "=" in item
    )
    bindings = container["HostConfig"]["PortBindings"]
    host_bindings = bindings.get("5432/tcp", [])
    published = container["NetworkSettings"]["Ports"].get("5432/tcp", [])
    mounts = container["Mounts"]
    if not (
        container["Id"] == container_id
        and container["Name"].startswith("/data-agent-t9-recovery-pg-")
        and container["Image"] == image_id
        and container["State"]["Status"] == "running"
        and container["State"].get("Health", {}).get("Status") == "healthy"
        and container["Config"].get("Labels", {}).get("t9.recovery.test") == "true"
        and config_env.get("POSTGRES_DB") == database
        and config_env.get("POSTGRES_HOST_AUTH_METHOD") == "trust"
        and container["HostConfig"]["NetworkMode"] == "bridge"
        and not container["HostConfig"].get("Binds")
        and set(bindings) == {"5432/tcp"}
        and len(host_bindings) == 1
        and host_bindings[0]["HostIp"] == "127.0.0.1"
        and host_bindings[0]["HostPort"] in ("", str(port))
        and len(published) == 1
        and published[0]["HostIp"] == "127.0.0.1"
        and int(published[0]["HostPort"]) == port
        and len(mounts) == 1
        and mounts[0]["Type"] == "volume"
        and mounts[0]["Destination"] == "/var/lib/postgresql/data"
    ):
        pytest.fail("T9 recovery PostgreSQL container no longer matches its isolated identity")

    volume_name = mounts[0]["Name"]
    volume = json.loads(
        subprocess.check_output(["docker", "volume", "inspect", volume_name], text=True, timeout=10)
    )[0]
    volume_users = subprocess.check_output(
        ["docker", "ps", "-aq", "--filter", f"volume={volume_name}"],
        text=True,
        timeout=10,
    ).split()
    if (
        volume["Driver"] != "local"
        or len(volume_users) != 1
        or not volume_users[0].startswith(container_id[:12])
    ):
        pytest.fail("T9 recovery PostgreSQL volume is not exclusive to this container")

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
            pytest.fail("T9 recovery PostgreSQL driver connection identity mismatch")
        server = identity_connection.execute(
            "SELECT current_database(), inet_server_port(), to_regclass('agent.research_executions')"
        ).fetchone()
        if server != (database, 5432, "agent.research_executions"):
            pytest.fail("T9 recovery server identity or one-time migration check failed")

    # The strict APP_ENV=testing path intentionally targets only its separate
    # legacy test DB. This opt-in harness passes the already-verified disposable
    # DSN directly; it does not modify or bypass that guard.
    monkeypatch.setenv("APP_ENV", "t9-recovery")
    pool, checkpointer = create_database_resources(dsn)
    store = ResearchExecutionStore(pool)
    try:
        pool.wait(timeout=10)
        # This DB and every execution row in it are owned by this opt-in test.
        # Clear only its execution rows so a failed prior run cannot be reclaimed.
        with pool.connection() as connection:
            connection.execute("TRUNCATE TABLE agent.research_executions")
        yield {
            "dsn": dsn,
            "pool": pool,
            "checkpointer": checkpointer,
            "store": store,
            "container_id": container_id,
            "port": port,
            "database": database,
            "volume": volume_name,
        }
    finally:
        pool.close()


class _RecoveryState(TypedDict, total=False):
    market: str
    target_segment: str
    objective: str
    recovery_count: int
    checkpoint_barrier: bool
    report: dict


def _build_recovery_graph(checkpointer, mode: str, marker_path: Path, ready_path: Path):
    from langgraph.graph import END, START, StateGraph

    def persist_progress(state: _RecoveryState) -> dict:
        with marker_path.open("a", encoding="utf-8") as marker:
            marker.write(f"persist_progress pid={os.getpid()}\n")
        return {"recovery_count": state.get("recovery_count", 0) + 1}

    def checkpoint_barrier(_state: _RecoveryState) -> dict:
        return {"checkpoint_barrier": True}

    async def report(state: _RecoveryState) -> dict:
        if mode == "interrupt":
            ready_path.write_text(
                json.dumps(
                    {
                        "pid": os.getpid(),
                        "recovery_count": state.get("recovery_count"),
                    }
                ),
                encoding="utf-8",
            )
            await asyncio.sleep(300)
        return {
            "report": {
                "recovery_count": state.get("recovery_count"),
                "resumed": mode == "resume",
            }
        }

    builder = StateGraph(_RecoveryState)
    builder.add_node("persist_progress", persist_progress)
    builder.add_node("checkpoint_barrier", checkpoint_barrier)
    builder.add_node("report", report)
    builder.add_edge(START, "persist_progress")
    builder.add_edge("persist_progress", "checkpoint_barrier")
    builder.add_edge("checkpoint_barrier", "report")
    builder.add_edge("report", END)
    return builder.compile(checkpointer=checkpointer)


def _worker_child_main(arguments: list[str]) -> int:
    mode, execution_id, fencing_token, prior_state, marker, ready, result_path = arguments
    if mode not in {"interrupt", "resume"}:
        raise ValueError("invalid recovery child mode")
    dsn = os.environ.get("T9_RECOVERY_DATABASE_URL")
    if not dsn or os.getenv("APP_ENV") != "t9-recovery-child":
        raise RuntimeError("recovery child environment is incomplete")

    from app.main import _bounded_worker_task

    async def run_worker() -> None:
        if sys.platform == "win32":
            assert isinstance(asyncio.get_running_loop(), asyncio.SelectorEventLoop)
        pool, _sync_checkpointer = create_database_resources(dsn)
        research_pool, checkpointer = await create_async_research_resources(dsn)
        store = ResearchExecutionStore(pool)
        graph = _build_recovery_graph(
            checkpointer,
            mode,
            Path(marker),
            Path(ready),
        )
        try:
            outcome = await _bounded_worker_task(
                store,
                checkpointer,
                graph,
                execution_id,
                fencing_token,
                prior_state,
            )
            Path(result_path).write_text(
                json.dumps(
                    {
                        "pid": os.getpid(),
                        "success": outcome[0],
                        "state": outcome[1],
                        "result": outcome[2],
                    }
                ),
                encoding="utf-8",
            )
        finally:
            await research_pool.close()
            pool.close()

    # Importing the real app module above configures the platform-compatible loop.
    asyncio.run(run_worker())
    return 0


def _child_environment(dsn: str) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(AGENT_ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
        "APP_ENV": "t9-recovery-child",
        "T9_RECOVERY_DATABASE_URL": dsn,
    }
    for name in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
        if os.environ.get(name):
            env[name] = os.environ[name]
    return env


def _start_worker_child(
    mode: str,
    execution_id: str,
    fencing_token: str,
    prior_state: str,
    marker_path: Path,
    ready_path: Path,
    result_path: Path,
    dsn: str,
):
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--recovery-worker",
        mode,
        execution_id,
        fencing_token,
        prior_state,
        str(marker_path),
        str(ready_path),
        str(result_path),
    ]
    process = subprocess.Popen(
        command,
        cwd=AGENT_ROOT,
        env=_child_environment(dsn),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    output: queue.Queue[str] = queue.Queue()

    def collect_output() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            output.put(line.rstrip())

    threading.Thread(target=collect_output, daemon=True).start()
    return process, output


def _read_logical_research_checkpoint(dsn: str, config: dict):
    async def read_checkpoint():
        pool, checkpointer = await create_async_research_resources(dsn)
        try:
            return await checkpointer.aget_tuple(config)
        finally:
            await pool.close()

    return asyncio.run(
        read_checkpoint(),
        loop_factory=asyncio.SelectorEventLoop,
    )


def _wait_for_durable_checkpoint(checkpointer, config: dict, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        checkpoint_tuple = checkpointer.get_tuple(config)
        if checkpoint_tuple is not None:
            channels = checkpoint_tuple.checkpoint.get("channel_values", {})
            if (
                channels.get("recovery_count") == 1
                and channels.get("checkpoint_barrier") is True
            ):
                return checkpoint_tuple
        time.sleep(0.05)
    pytest.fail("timed out waiting for the persisted barrier checkpoint")


def _output_tail(output: queue.Queue[str]) -> str:
    lines = []
    while True:
        try:
            lines.append(output.get_nowait())
        except queue.Empty:
            break
    return "\n".join(lines[-30:])


def _wait_for_file(process, path: Path, output: queue.Queue[str], timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        if process.poll() is not None:
            pytest.fail(f"recovery worker exited before {path.name}:\n{_output_tail(output)}")
        time.sleep(0.05)
    pytest.fail(f"timed out waiting for {path.name}:\n{_output_tail(output)}")


def _terminate_owned_child(process) -> None:
    """Interrupt only the exact Popen child created by this test."""
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def test_async_research_resources_keep_the_strict_testing_dsn_guard(monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.delenv("DATA_AGENT_TEST_DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError) as error:
        asyncio.run(
            create_async_research_resources("postgresql://untrusted-target"),
            loop_factory=asyncio.SelectorEventLoop,
        )
    assert str(error.value) == "invalid database configuration"


def test_lifespan_wires_async_research_saver_and_closes_both_pools(
    recovery_database, monkeypatch
):
    from app import main
    from langgraph.checkpoint.postgres import PostgresSaver
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    app = FastAPI()
    captured = {}
    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: SimpleNamespace(DATABASE_URL=recovery_database["dsn"]),
    )
    monkeypatch.setattr(main, "build_graph", lambda checkpointer: object())
    monkeypatch.setattr(
        main,
        "build_research_graph",
        lambda checkpointer: SimpleNamespace(checkpointer=checkpointer),
    )
    monkeypatch.setattr(main, "ResearchExecutionStore", lambda pool: object())

    async def wait_for_shutdown(_app):
        await asyncio.Event().wait()

    monkeypatch.setattr(main, "_supervisor_loop", wait_for_shutdown)

    async def run_lifespan():
        async with main.lifespan(app):
            assert isinstance(app.state.checkpointer, PostgresSaver)
            assert isinstance(app.state.research_checkpointer, AsyncPostgresSaver)
            assert app.state.research_graph.checkpointer is app.state.research_checkpointer
            captured["sync_pool"] = app.state.db_pool
            captured["async_pool"] = app.state.research_checkpoint_pool
        assert captured["sync_pool"].closed is True
        assert captured["async_pool"].closed is True

    asyncio.run(run_lifespan())


def test_worker_cancellation_stops_heartbeat_without_finalizing(monkeypatch):
    from app import main

    graph_started = asyncio.Event()
    heartbeat_seen = threading.Event()
    heartbeat_release = threading.Event()
    heartbeat_lock = threading.Lock()
    heartbeat_calls = 0
    finalized = []

    class Store:
        def get_execution(self, execution_id):
            return {
                "execution_id": execution_id,
                "request_body": {
                    "market": "market",
                    "target_segment": "segment",
                    "objective": "wait for cancellation",
                },
            }

        def heartbeat(self, execution_id, lease_fencing_token):
            nonlocal heartbeat_calls
            with heartbeat_lock:
                heartbeat_calls += 1
            heartbeat_seen.set()
            heartbeat_release.wait(timeout=2)
            return True

        def finalize_execution(self, **kwargs):
            finalized.append(kwargs)

    class BlockingGraph:
        async def astream(self, graph_input, config):
            graph_started.set()
            await asyncio.Event().wait()
            yield {}

    monkeypatch.setattr(main, "HEARTBEAT_INTERVAL_SECONDS", 0.01)

    async def exercise_cancellation():
        worker = asyncio.create_task(
            main._bounded_worker_task(
                Store(),
                checkpointer=None,
                research_graph=BlockingGraph(),
                execution_id="execution-cancel-test",
                fencing_token="fence-cancel-test",
                prior_state="accepted",
            )
        )
        await asyncio.wait_for(graph_started.wait(), timeout=1)
        assert await asyncio.wait_for(asyncio.to_thread(heartbeat_seen.wait), timeout=1)

        worker.cancel()
        await asyncio.sleep(0.02)
        shutdown_waited_for_heartbeat = not worker.done()
        heartbeat_release.set()
        with pytest.raises(asyncio.CancelledError):
            await worker
        assert shutdown_waited_for_heartbeat, "shutdown must drain an in-flight synchronous heartbeat"

        with heartbeat_lock:
            calls_at_shutdown = heartbeat_calls
        await asyncio.sleep(0.05)
        with heartbeat_lock:
            assert heartbeat_calls == calls_at_shutdown
        assert finalized == [], "shutdown cancellation must preserve the running execution"

    asyncio.run(exercise_cancellation())


def test_running_execution_resumes_from_postgres_checkpoint_after_process_restart(
    recovery_database, tmp_path
):
    db = recovery_database
    store = db["store"]
    checkpointer = db["checkpointer"]
    execution_id = str(uuid4())
    now = datetime.now(timezone.utc)
    created = store.create_execution(
        execution_id=execution_id,
        job_id=str(uuid4()),
        attempt_id=str(uuid4()),
        idempotency_key=f"t9-restart-{uuid4()}",
        request_body={
            "market": "recovery-test-market",
            "target_segment": "recovery-test-segment",
            "objective": "Verify durable worker restart state",
        },
        deadline_at=now + timedelta(hours=1),
    )
    first_claim = store.claim_work(now)
    assert first_claim is not None
    claimed_id, first_token, prior_state = first_claim
    assert claimed_id == created["execution_id"] == execution_id
    assert prior_state == "accepted"

    marker_path = tmp_path / "node-invocations.txt"
    ready_path = tmp_path / "first-process-ready.json"
    first_result_path = tmp_path / "first-process-result.json"
    first_process, first_output = _start_worker_child(
        "interrupt",
        execution_id,
        first_token,
        prior_state,
        marker_path,
        ready_path,
        first_result_path,
        db["dsn"],
    )

    config = {
        "configurable": {
            "thread_id": execution_id,
            "checkpoint_ns": "research",
        }
    }
    second_process = None
    try:
        _wait_for_file(first_process, ready_path, first_output, timeout=30)
        ready = json.loads(ready_path.read_text(encoding="utf-8"))
        first_pid = ready["pid"]
        assert ready["recovery_count"] == 1

        physical_config = {
            "configurable": {
                "thread_id": execution_id,
                "checkpoint_ns": "",
            }
        }
        checkpoint_before_restart = _wait_for_durable_checkpoint(checkpointer, physical_config)
        assert checkpoint_before_restart.config["configurable"]["thread_id"] == execution_id
        assert checkpoint_before_restart.config["configurable"]["checkpoint_ns"] == ""
        assert checkpoint_before_restart.checkpoint["channel_values"]["recovery_count"] == 1

        logical_checkpoint = _read_logical_research_checkpoint(db["dsn"], config)
        assert logical_checkpoint is not None
        assert logical_checkpoint.config["configurable"]["thread_id"] == execution_id
        assert logical_checkpoint.config["configurable"]["checkpoint_ns"] == "research"
        checkpoint_id_before = checkpoint_before_restart.checkpoint["id"]

        # Terminate only the subprocess this test created; no existing service is touched.
        _terminate_owned_child(first_process)
        assert first_process.returncode is not None
        assert not first_result_path.exists(), "interrupted worker unexpectedly finalized"
        interrupted_invocations = marker_path.read_text(encoding="utf-8").splitlines()
        assert len(interrupted_invocations) == 1
        assert interrupted_invocations[0].startswith("persist_progress pid=")

        row_after_interruption = store.get_execution(execution_id=execution_id)
        assert row_after_interruption["execution_id"] == execution_id
        assert row_after_interruption["state"] == "running"
        assert row_after_interruption["result_body"] is None

        # Advance only the claim clock for this test-owned row; avoid a real lease wait.
        reclaim_time = datetime.now(timezone.utc) + timedelta(
            seconds=LEASE_DURATION_SECONDS + HEARTBEAT_INTERVAL_SECONDS + 5
        )
        resumed_claim = store.claim_work(reclaim_time)
        assert resumed_claim is not None
        resumed_id, resumed_token, resumed_from = resumed_claim
        assert resumed_id == execution_id
        assert resumed_token != first_token
        assert resumed_from == "running"

        second_ready_path = tmp_path / "second-process-ready.json"
        second_result_path = tmp_path / "second-process-result.json"
        second_process, second_output = _start_worker_child(
            "resume",
            execution_id,
            resumed_token,
            resumed_from,
            marker_path,
            second_ready_path,
            second_result_path,
            db["dsn"],
        )
        try:
            second_process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            _terminate_owned_child(second_process)
            pytest.fail(f"resumed worker did not finish:\n{_output_tail(second_output)}")
        assert second_process.returncode == 0, _output_tail(second_output)
        assert second_result_path.exists(), _output_tail(second_output)
        child_result = json.loads(second_result_path.read_text(encoding="utf-8"))
        assert child_result["pid"] != first_pid
        assert child_result["success"] is True
        assert child_result["state"] == "succeeded"

        # The node preceding the durable checkpoint must not replay on resume.
        invocations = marker_path.read_text(encoding="utf-8").splitlines()
        assert len(invocations) == 1
        assert invocations[0].startswith("persist_progress pid=")

        final_row = store.get_execution(execution_id=execution_id)
        assert final_row["execution_id"] == execution_id
        assert final_row["state"] == "succeeded"
        assert final_row["result_body"]["report"]["report"] == {
            "recovery_count": 1,
            "resumed": True,
        }

        checkpoint_after_resume = checkpointer.get_tuple(physical_config)
        assert checkpoint_after_resume is not None
        assert checkpoint_after_resume.config["configurable"]["thread_id"] == execution_id
        assert checkpoint_after_resume.config["configurable"]["checkpoint_ns"] == ""
        assert checkpoint_after_resume.checkpoint["channel_values"]["recovery_count"] == 1
        assert checkpoint_after_resume.checkpoint["id"] != checkpoint_id_before

        logical_after_resume = _read_logical_research_checkpoint(db["dsn"], config)
        assert logical_after_resume is not None
        assert logical_after_resume.config["configurable"]["thread_id"] == execution_id
        assert logical_after_resume.config["configurable"]["checkpoint_ns"] == "research"
    finally:
        _terminate_owned_child(first_process)
        if second_process is not None:
            _terminate_owned_child(second_process)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--recovery-worker":
    raise SystemExit(_worker_child_main(sys.argv[2:]))
