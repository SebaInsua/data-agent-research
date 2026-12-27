"""Worker contract tests for executor deadline/cancellation handling (S2).

Covers odd/tasks/executor-high-impact.md S2 behaviors (b) and (c) in
``_bounded_executor_worker_task`` (agent/app/main.py):

- post-claim deadline check: expired work is finalized failed/deadline_exceeded,
  never run (the supervisor fork resolved toward post-claim finalization, so a
  claimed row past its deadline reaches a terminal state honestly).
- pre-graph cancellation check: a row already in 'cancellation_requested' at claim
  time finalizes as cancelled without running the graph.
- section-boundary checks: cancellation_requested or a passed deadline_at stops NEW
  sections at the boundary inside the content generation loop; in-flight sections
  finish (jobs are pre-submitted to the ThreadPoolExecutor, so no mechanism can
  interrupt an in-flight LLM call — honest semantics).

Uses an in-memory fake store mirroring ExecutorExecutionStore's worker surface
(get_execution / heartbeat / finalize_execution, including the deadline_exceeded
-> DEADLINE_EXCEEDED mapping).
"""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app.graph.executor.graph import build_executor_graph
from app.main import _bounded_executor_worker_task

BRIEF = {
    "concept": {
        "title_stem": "Recetario food trucks",
        "marketplace": "gumroad",
        "niche": "gastronomia",
        "product_type": "guia_pdf",
    },
    "audience": "cocineros caseros / food trucks",
    "objective": "vender un producto digital rentable",
    "sellability": 5.0,
    "price_band": {
        "min": 5, "median": 9, "max": 15, "currency": "USD",
        "sample_count": 4, "provenance": "derived",
    },
    "competition": {
        "gumroad_products": 12, "saturation_level": "media",
        "candidate_count": 4, "provenance": "real",
    },
    "demand_signals": {"observed_count": 0, "provenance": "unavailable"},
    "audience_channel": {
        "channels": ["tiktok"], "total_mentions": 3,
        "top_channels": ["tiktok"], "advisory": True,
    },
    "differentiation": "recetas con costo y precio de venta sugerido",
    "mvp_scope": {"format": "pdf", "first_version": "25 recetas", "notes": "inicial"},
    "success_criteria": "publicable en Gumroad con descripcion y portada",
    "provenance": {
        "measured": {
            "price_band": "derived", "competition": "real",
            "demand_signals": "unavailable",
        },
        "advisory_note": "datos parciales",
    },
    "warnings": [],
}


class FakeWorkerStore:
    """In-memory stand-in covering the worker's store surface."""

    def __init__(self, row):
        self.row = dict(row)
        self.finalize_calls = []
        self.progress_calls = []
        self.reads = 0

    def get_execution(self, execution_id):
        self.reads += 1
        return self.row

    def heartbeat(self, execution_id, lease_fencing_token, heartbeat_interval_seconds=None):
        return True

    def update_progress(self, execution_id, lease_fencing_token, current_node):
        """Mirror of ExecutorExecutionStore.update_progress's observable effects."""
        self.progress_calls.append({"current_node": current_node, "fencing_token": lease_fencing_token})
        self.row["current_node"] = current_node
        return True

    def finalize_execution(
        self,
        execution_id,
        state,
        result_body=None,
        error_code=None,
        deadline_exceeded=False,
        fencing_token=None,
    ):
        # Mirror ExecutorExecutionStore.finalize_execution's deadline mapping.
        if deadline_exceeded:
            error_code = "DEADLINE_EXCEEDED"
            result_body = None
        self.finalize_calls.append(
            {"state": state, "error_code": error_code, "deadline_exceeded": deadline_exceeded}
        )
        self.row["state"] = state
        self.row["ended_at"] = datetime.now(timezone.utc).isoformat()
        return self.row


class SpyGraph:
    """Graph stand-in that records whether the worker actually ran it."""

    def __init__(self):
        self.invoked = False

    async def ainvoke(self, graph_input, config=None):
        self.invoked = True
        return {"status": "succeeded", "product": {"ok": True}}


def _row(**overrides):
    row = {
        "execution_id": str(uuid.uuid4()),
        "state": "running",
        "request_body": {"brief": BRIEF},
        "deadline_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
    }
    row.update(overrides)
    return row


def test_worker_finalizes_deadline_exceeded_when_deadline_passed_at_claim():
    """S2(c): work claimed past its deadline_at is finalized failed/deadline_exceeded
    without running the graph (post-claim finalization, no orphan queued rows)."""
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    store = FakeWorkerStore(_row(deadline_at=past))
    graph = SpyGraph()

    ok, state, result = _run_worker(store, graph)

    assert ok is False
    assert state == "failed"
    assert graph.invoked is False
    assert len(store.finalize_calls) == 1
    assert store.finalize_calls[0]["state"] == "failed"
    assert store.finalize_calls[0]["deadline_exceeded"] is True
    assert store.finalize_calls[0]["error_code"] == "DEADLINE_EXCEEDED"


def test_worker_finalizes_cancelled_without_running_when_cancelled_at_claim():
    """S2(b): a row already in 'cancellation_requested' at dispatch time finalizes as
    cancelled without running the graph. Research convention: state='cancelled' carries
    the reason; no error code (ERROR_CODES has no cancellation code)."""
    store = FakeWorkerStore(_row(state="cancellation_requested"))
    graph = SpyGraph()

    ok, state, result = _run_worker(store, graph)

    assert ok is True
    assert state == "cancelled"
    assert graph.invoked is False
    assert len(store.finalize_calls) == 1
    assert store.finalize_calls[0]["state"] == "cancelled"
    assert store.finalize_calls[0]["error_code"] is None


@patch("app.nodes.executor.content_generator.call_executor_model", return_value="contenido de la seccion")
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_worker_persists_progress_across_graph_nodes(_planner, _generator):
    """S3 (odd/tasks/executor-high-impact.md): the worker injects a progress_reporter
    bound to the execution's fencing token; each graph node records itself, so the row's
    current_node advances across the graph."""
    store = FakeWorkerStore(_row())
    graph = build_executor_graph()

    ok, state, result = _run_worker(store, graph)

    assert ok is True
    assert state == "succeeded"
    assert [call["current_node"] for call in store.progress_calls] == [
        "brief_loader", "product_planner", "content_generator", "assemble_product",
    ]
    assert all(call["fencing_token"] == "fence-token" for call in store.progress_calls)


@patch("app.nodes.executor.content_generator.call_executor_model", return_value="contenido de la seccion")
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_worker_progress_failure_does_not_break_execution(_planner, _generator):
    """S3 best-effort contract: a progress write that raises must never break the run."""
    store = FakeWorkerStore(_row())

    def broken_update_progress(execution_id, lease_fencing_token, current_node):
        raise RuntimeError("progress store down")

    store.update_progress = broken_update_progress
    graph = build_executor_graph()

    ok, state, result = _run_worker(store, graph)

    assert ok is True
    assert state == "succeeded"
    assert len(store.finalize_calls) == 1
    assert store.finalize_calls[0]["state"] == "succeeded"


@patch("app.nodes.executor.content_generator.call_executor_model", return_value="contenido de la seccion")
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_worker_finalizes_cancelled_when_cancellation_mid_loop(_planner, _generator, monkeypatch):
    """S2(b): cancellation_requested observed at a section boundary inside the content
    generation loop stops NEW sections; the execution finalizes as cancelled even though
    the graph itself may complete with partial content."""
    from app.nodes.executor import content_generator as cg

    monkeypatch.setattr(
        cg, "get_settings",
        lambda: SimpleNamespace(
            EXECUTOR_CONTENT_CONCURRENCY=2,
            EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
            EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
            EXECUTOR_PROOFREAD_ENABLED=False,
        ),
    )

    store = FakeWorkerStore(_row())
    original_get = store.get_execution

    def get_with_cancellation(execution_id):
        row = original_get(execution_id)
        # reads: 1 = worker startup, 2 = first section boundary (proceeds),
        # 3+ = boundaries after the cancellation request lands.
        if store.reads >= 3:
            store.row["state"] = "cancellation_requested"
        return row

    store.get_execution = get_with_cancellation
    graph = build_executor_graph()

    ok, state, result = _run_worker(store, graph)

    assert ok is True
    assert state == "cancelled"
    # The first section was in flight and completed; the two later boundaries were
    # stopped before starting their sections.
    assert _generator.call_count == 1
    assert len(store.finalize_calls) == 1
    assert store.finalize_calls[0]["state"] == "cancelled"
    assert store.row["state"] == "cancelled"


@patch("app.nodes.executor.content_generator.call_executor_model", return_value="contenido de la seccion")
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_worker_finalizes_deadline_exceeded_when_deadline_passed_mid_loop(_planner, _generator, monkeypatch):
    """S2(c): deadline_at passed observed at a section boundary stops NEW sections; the
    execution finalizes failed with the store's DEADLINE_EXCEEDED mechanism."""
    from app.nodes.executor import content_generator as cg

    monkeypatch.setattr(
        cg, "get_settings",
        lambda: SimpleNamespace(
            EXECUTOR_CONTENT_CONCURRENCY=2,
            EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
            EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
            EXECUTOR_PROOFREAD_ENABLED=False,
        ),
    )

    store = FakeWorkerStore(_row())
    original_get = store.get_execution

    def get_with_deadline_passing(execution_id):
        row = original_get(execution_id)
        # reads: 1 = worker startup (deadline ahead), 2 = first boundary (proceeds),
        # 3+ = boundaries after the deadline has passed.
        if store.reads >= 3:
            store.row["deadline_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        return row

    store.get_execution = get_with_deadline_passing
    graph = build_executor_graph()

    ok, state, result = _run_worker(store, graph)

    assert ok is False
    assert state == "failed"
    assert _generator.call_count == 1
    assert len(store.finalize_calls) == 1
    assert store.finalize_calls[0]["state"] == "failed"
    assert store.finalize_calls[0]["deadline_exceeded"] is True
    assert store.finalize_calls[0]["error_code"] == "DEADLINE_EXCEEDED"


def _run_worker(store, graph):
    """Run the bounded worker task for one claimed execution id."""
    import asyncio

    return asyncio.run(
        _bounded_executor_worker_task(store, graph, store.row["execution_id"], "fence-token")
    )