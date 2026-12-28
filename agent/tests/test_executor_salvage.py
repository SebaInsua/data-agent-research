"""Salvage contract tests for the deadline latch (S3).

Covers odd/tasks/executor-quality-stabilization.md S3 in
``_bounded_executor_worker_task`` (agent/app/main.py):

- latch with partial sections: when the deadline latch fired at a section
  boundary and sections were already generated, the worker ASSEMBLES the partial
  product (reusing assemble_product) instead of discarding it, finalizes the job
  as succeeded with ``metadata["salvaged"] = True`` and one warning per outline
  section without generated content (run 14 lost everything at 42.5 min with 10
  sections ready).
- latch without sections: nothing to salvage -> the current behavior is intact
  (failed via the store's deadline_exceeded mechanism, DEADLINE_EXCEEDED).

The fake store and fixtures mirror tests/test_executor_worker.py (same in-memory
store surface, same structured/plain fake LLM wiring).
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app.graph.executor.graph import build_executor_graph

from tests.test_executor_worker import (
    WORKER_CONTENT_BODY,
    FakeWorkerStore,
    _row,
    _run_worker,
)


class SalvageFakeStore(FakeWorkerStore):
    """FakeWorkerStore that also records the raw result_body of each finalize."""

    def __init__(self, row):
        super().__init__(row)
        self.result_bodies = []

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
        self.result_bodies.append(result_body)
        return super().finalize_execution(
            execution_id,
            state,
            result_body=result_body,
            error_code=error_code,
            error_detail=error_detail,
            deadline_exceeded=deadline_exceeded,
            fencing_token=fencing_token,
        )


def _plain_settings():
    """content_generator settings stand-in mirroring the lifecycle tests in
    tests/test_executor_worker.py (plain-text draft path; the intent is the
    deadline latch, not the output format). Imported by test_probe_wave1_verifier.py,
    so its probes inherit the same pins.

    S6 (odd/tasks/executor-quality-stabilization.md, T6) fields: the per-type density
    minimums pinned to 0 — the intent of these tests (and of the probes that import
    this settings) is salvage/gating, not density; the fake bodies here are short,
    so a 200 floor would inflate the call counts. The S6 density tests live in
    tests/test_executor_section_density.py with honest thresholds.
    """
    return SimpleNamespace(
        EXECUTOR_CONTENT_CONCURRENCY=2,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=False,
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=0,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=0,
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
    )


def _store_with_deadline_passing(pass_after_read):
    """Fake store whose row's deadline_at flips to the past once the lifecycle
    probe has read at least ``pass_after_read`` times.

    reads: 1 = worker startup (deadline ahead), 2 = first section boundary
    (proceeds when pass_after_read >= 3), 3+ = boundaries after the deadline
    passes.
    """
    store = SalvageFakeStore(_row())
    original_get = store.get_execution

    def get_with_deadline_passing(execution_id):
        row = original_get(execution_id)
        if store.reads >= pass_after_read:
            store.row["deadline_at"] = (
                datetime.now(timezone.utc) - timedelta(minutes=1)
            ).isoformat()
        return row

    store.get_execution = get_with_deadline_passing
    return store


@patch("app.nodes.executor.content_generator.call_executor_model", return_value=WORKER_CONTENT_BODY)
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_deadline_latch_with_partial_sections_salvages_product(_planner, _generator, monkeypatch):
    """S3: the deadline latch fired at a section boundary with one section already
    generated -> the partial product is assembled and the job finalizes succeeded
    (not DEADLINE_EXCEEDED a secas), carrying metadata["salvaged"] and a warning
    per outline section without generated content."""
    from app.nodes.executor import content_generator as cg

    monkeypatch.setattr(cg, "get_settings", _plain_settings)

    # reads >= 3: the first section boundary proceeds, the later ones stop.
    store = _store_with_deadline_passing(pass_after_read=3)
    graph = build_executor_graph()

    ok, state, result = _run_worker(store, graph)

    assert ok is True
    assert state == "succeeded"
    assert store.row["state"] == "succeeded"
    assert len(store.finalize_calls) == 1
    call = store.finalize_calls[0]
    assert call["state"] == "succeeded"
    assert call["deadline_exceeded"] is False
    assert call["error_code"] is None

    product = store.result_bodies[0]
    assert isinstance(product, dict)
    assert product["metadata"]["salvaged"] is True
    # Only the in-flight section completed; the later sections were never started.
    assert len(product["content"]) == 1
    assert _generator.call_count == 1
    # One warning per outline section without generated content (the assembler's
    # honest outline-completeness validation, reused as-is).
    assert any("Recetas" in w and "no tiene contenido generado" in w for w in product["warnings"])
    assert any("Lanzamiento" in w and "no tiene contenido generado" in w for w in product["warnings"])
    assert not any("Introduccion" in w and "no tiene contenido generado" in w for w in product["warnings"])


@patch("app.nodes.executor.content_generator.call_executor_model", return_value=WORKER_CONTENT_BODY)
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_deadline_latch_without_sections_keeps_current_route(_planner, _generator, monkeypatch):
    """S3: the latch fired before any section started -> nothing to salvage, the
    current behavior is intact (failed via the store's deadline_exceeded
    mechanism, DEADLINE_EXCEEDED, no result body)."""
    from app.nodes.executor import content_generator as cg

    monkeypatch.setattr(cg, "get_settings", _plain_settings)

    # reads >= 2: even the first section boundary stops the loop.
    store = _store_with_deadline_passing(pass_after_read=2)
    graph = build_executor_graph()

    ok, state, result = _run_worker(store, graph)

    assert ok is False
    assert state == "failed"
    assert _generator.call_count == 0
    assert len(store.finalize_calls) == 1
    call = store.finalize_calls[0]
    assert call["state"] == "failed"
    assert call["deadline_exceeded"] is True
    assert call["error_code"] == "DEADLINE_EXCEEDED"
    assert store.result_bodies == [None]