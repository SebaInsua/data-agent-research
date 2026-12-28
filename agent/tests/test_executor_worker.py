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

import json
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

# Wave-3 (odd/tasks/executor-quality-wave-3.md, S3): the real Settings enable structured
# drafts ({"body": ...} via response_format json_object), so the content_generator fake
# must return a JSON payload for draft prompts; the proofread pass stays plain text.
# Discriminating by prompt prefix keeps every assertion's intent intact (progress order,
# lifecycle stop counts, finalize states).
#
# S6 (odd/tasks/executor-quality-stabilization.md, T6): the body is paddpearo'd to the
# spec's support-section minimum (1500, active by default under the REAL Settings — same
# precedent as wave-2 paddpearo'd to >= 200): the per-type density check must not fire
# here (no retries/backoff, exact lifecycle call counts). Imported by
# test_executor_salvage.py, so the pad covers both files. No R-NN tokens, no recipe
# headers, sanitize-identity (single spaces, no adjacent duplicate words).
WORKER_CONTENT_BODY = (
    "La base se prepara cociendo la cebolla con aceite a fuego medio hasta que "
    "transparente, agregando el ajo picado y cocinando un minuto mas. Se incorpora "
    "el tomate rallado y se cocina hasta que espese, salpimentando al gusto. "
    "Finalmente se mezcla con los demas ingredientes y se reserva hasta el armado "
    "final del plato, revisando la consistencia y ajustando la sal si es necesario "
    "antes de servir. El plato se completa con una guarnicion de vegetales asados "
    "que se preparan mientras reposa la base: se cortan en cubos parejos, se "
    "condimentan con aceite de oliva y sal, y se hornean a fuego alto hasta que "
    "quedan dorados por fuera y tiernos por dentro. Se sirve caliente, con la "
    "base reservada y la guarnicion distribuida de forma pareja entre los platos, "
    "acompanada con una ensalada fresca de hojas verdes y un hilo de aceite crudo "
    "que aporta frescor y contraste de texturas al conjunto. Para el registro "
    "del comprador, cada paso incluye tiempos de coccion y temperaturas de horno "
    "verificadas, de modo que el resultado sea reproducible en cualquier cocina "
    "casera. Las cantidades porcion son para cuatro personas y pueden ajustarse "
    "con la escala indicada en las notas de la seccion, sin alterar los tiempos "
    "de coccion ni la metodologia de trabajo. Las evidencias de esta etapa se "
    "documentan con fotos de cada paso clave y un cronograma sugerido de compra "
    "y organizacion para que el comprador avance con calma sin perder el hilo de "
    "la preparacion. El resultado final se degusta caliente y se conserva en la "
    "nevera hasta dos dias en un recipiente cerrado."
)
assert len(WORKER_CONTENT_BODY) >= 1500  # pin S6: fake body over the support minimum


def _structured_aware_fake(body):
    def fake(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return json.dumps({"body": body})
        return body
    return fake


class FakeWorkerStore:
    """In-memory stand-in covering the worker's store surface."""

    def __init__(self, row):
        self.row = dict(row)
        self.finalize_calls = []
        self.progress_calls = []
        self.started_calls = []
        self.call_log = []
        self.reads = 0

    def get_execution(self, execution_id):
        self.reads += 1
        return self.row

    def heartbeat(self, execution_id, lease_fencing_token, heartbeat_interval_seconds=None):
        return True

    def mark_started(self, execution_id, lease_fencing_token):
        """Mirror of ExecutorExecutionStore.mark_started's observable effects (S11)."""
        self.started_calls.append({"execution_id": execution_id, "fencing_token": lease_fencing_token})
        self.call_log.append("mark_started")
        self.row["started_at"] = datetime.now(timezone.utc).isoformat()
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
        error_detail=None,
        deadline_exceeded=False,
        fencing_token=None,
    ):
        # Mirror ExecutorExecutionStore.finalize_execution's deadline mapping.
        if deadline_exceeded:
            error_code = "DEADLINE_EXCEEDED"
            result_body = None
        self.finalize_calls.append(
            {
                "state": state,
                "error_code": error_code,
                "error_detail": error_detail,
                "deadline_exceeded": deadline_exceeded,
            }
        )
        self.row["state"] = state
        self.row["ended_at"] = datetime.now(timezone.utc).isoformat()
        return self.row


class SpyGraph:
    """Graph stand-in that records whether the worker actually ran it."""

    def __init__(self, call_log=None, status="succeeded"):
        self.invoked = False
        self.call_log = call_log
        self.status = status

    async def ainvoke(self, graph_input, config=None):
        self.invoked = True
        if self.call_log is not None:
            self.call_log.append("graph_invoke")
        if self.status == "failed":
            return {"status": "failed", "errors": ["sección 2: timeout del LLM"]}
        return {"status": "succeeded", "product": {"ok": True}}


class ExplodingGraph:
    """Graph stand-in whose execution raises mid-run."""

    async def ainvoke(self, graph_input, config=None):
        raise RuntimeError("graph exploded")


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


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(WORKER_CONTENT_BODY))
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


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(WORKER_CONTENT_BODY))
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


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(WORKER_CONTENT_BODY))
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
            # Wave-3 S3: the fake returns a plain string, so this lifecycle test pins
            # the plain-text draft path (intent is the lifecycle stop, not the output
            # format).
            EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
            # S6 (odd/tasks/executor-quality-stabilization.md, T6): per-type density
            # minimums pinned to 0 — the intent is the lifecycle stop, not density;
            # without the pin the JSON-wrapped body pays density retries (call_count
            # would inflate past the assertion's 1).
            EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=0,
            EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=0,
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


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(WORKER_CONTENT_BODY))
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_worker_salvages_partial_product_when_deadline_passed_mid_loop(_planner, _generator, monkeypatch):
    """S2(c) + S3 (odd/tasks/executor-quality-stabilization.md): deadline_at passed
    observed at a section boundary stops NEW sections; when at least one section
    exists the partial product is salvaged and the execution finalizes succeeded
    with metadata["salvaged"] = True. (Pre-S3 this test pinned failed/
    DEADLINE_EXCEEDED with the sections discarded; agent/tests/
    test_executor_salvage.py pins the no-sections path.)"""
    from app.nodes.executor import content_generator as cg

    monkeypatch.setattr(
        cg, "get_settings",
        lambda: SimpleNamespace(
            EXECUTOR_CONTENT_CONCURRENCY=2,
            EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
            EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
            EXECUTOR_PROOFREAD_ENABLED=False,
            # Wave-3 S3: the fake returns a plain string, so this lifecycle test pins
            # the plain-text draft path (intent is the lifecycle stop, not the output
            # format).
            EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
            # S6 (odd/tasks/executor-quality-stabilization.md, T6): per-type density
            # minimums pinned to 0 — the intent is the deadline salvage, not density;
            # without the pin the JSON-wrapped body pays density retries (call_count
            # would inflate past the assertion's 1).
            EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=0,
            EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=0,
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

    assert ok is True
    assert state == "succeeded"
    assert _generator.call_count == 1
    assert len(store.finalize_calls) == 1
    assert store.finalize_calls[0]["state"] == "succeeded"
    salvaged = result
    assert salvaged["metadata"]["salvaged"] is True
    assert len(salvaged["content"]) == 1


def _run_worker(store, graph):
    """Run the bounded worker task for one claimed execution id."""
    import asyncio

    return asyncio.run(
        _bounded_executor_worker_task(store, graph, store.row["execution_id"], "fence-token")
    )


# ---------------------------------------------------------------------------
# S11 (odd/tasks/executor-quality-wave-2.md): started_at is set when the worker
# actually starts executing; the claim-time no-run paths do not stamp it.
# ---------------------------------------------------------------------------


def test_worker_marks_started_when_execution_actually_runs():
    """S11: the worker stamps started_at (fenced) before the graph runs."""
    store = FakeWorkerStore(_row())
    graph = SpyGraph(call_log=store.call_log)

    ok, state, result = _run_worker(store, graph)

    assert ok is True
    assert len(store.started_calls) == 1
    assert store.started_calls[0]["fencing_token"] == "fence-token"
    assert store.call_log.index("mark_started") < store.call_log.index("graph_invoke")


def test_worker_does_not_mark_started_when_finalized_without_running():
    """S11 honest placement: rows finalized at dispatch time (cancelled /
    deadline exceeded before start) never begin execution, so they are not
    stamped as started."""
    cancelled_store = FakeWorkerStore(_row(state="cancellation_requested"))
    _run_worker(cancelled_store, SpyGraph(call_log=cancelled_store.call_log))
    assert cancelled_store.started_calls == []

    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    deadline_store = FakeWorkerStore(_row(deadline_at=past))
    _run_worker(deadline_store, SpyGraph(call_log=deadline_store.call_log))
    assert deadline_store.started_calls == []


def test_worker_marks_started_failure_does_not_break_execution():
    """S11 best-effort contract: a failing started_at write never breaks the run."""
    store = FakeWorkerStore(_row())

    def broken_mark_started(execution_id, lease_fencing_token):
        raise RuntimeError("started_at store down")

    store.mark_started = broken_mark_started

    ok, state, result = _run_worker(store, SpyGraph())

    assert ok is True
    assert state == "succeeded"


# ---------------------------------------------------------------------------
# S10 (odd/tasks/executor-quality-wave-2.md): failed finalizations persist the
# error detail (code + message) instead of losing the root cause.
# ---------------------------------------------------------------------------


def test_worker_persists_error_detail_when_graph_fails():
    """S10: a graph that ends non-succeeded finalizes failed with an honest
    error_detail carrying the graph's own error text."""
    store = FakeWorkerStore(_row())

    ok, state, result = _run_worker(store, SpyGraph(status="failed"))

    assert ok is False
    assert state == "failed"
    call = store.finalize_calls[0]
    assert call["error_code"] == "EXECUTION_FAILED"
    assert call["error_detail"] and "timeout del LLM" in call["error_detail"]


def test_worker_persists_error_detail_when_graph_raises():
    """S10: an exception during execution finalizes failed with the exception
    text as the persisted detail (truncated, no secrets)."""
    store = FakeWorkerStore(_row())

    ok, state, result = _run_worker(store, ExplodingGraph())

    assert ok is False
    assert state == "failed"
    call = store.finalize_calls[0]
    assert call["error_code"] == "EXECUTION_FAILED"
    assert call["error_detail"] and "graph exploded" in call["error_detail"]


def test_worker_persists_error_detail_for_invalid_brief():
    """S10: the pre-dispatch invalid-brief failure also carries its detail."""
    store = FakeWorkerStore(_row(request_body={}))

    ok, state, result = _run_worker(store, SpyGraph())

    assert ok is False
    assert state == "failed"
    call = store.finalize_calls[0]
    assert call["error_code"] == "INVALID_REQUEST_BODY"
    assert call["error_detail"] and "brief" in call["error_detail"]