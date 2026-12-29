"""Independent-verifier probes for S1 of odd/tasks/executor-section-retry.md.

Written from the verification report (task my7xcoat-t-6cjv, 2026-12-28): these
probes re-assert the retry-pass rules through the public node interface with a
deliberately different configuration than tests/test_executor_section_retry.py
(concurrency=1, MAX_ATTEMPTS=1, proofread off, cooldown 9.0, outline A-D), so
a regression in the retry pass fails here even if the writer's suite is edited.
Fake LLM-call layer only — no network.
"""
from types import SimpleNamespace

from app.core.exceptions import ServiceUnavailableError
from app.nodes.executor import content_generator as cg

_TRANSIENT = "El servicio de IA respondio con un error"


def _probe_settings(**overrides):
    base = dict(
        EXECUTOR_CONTENT_CONCURRENCY=1,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=1,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=False,
        EXECUTOR_CONTENT_MIN_SECTION_CHARS=1,
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=1,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=1,
        EXECUTOR_GLOSSARY_WAVE_SIZE=4,
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
        EXECUTOR_SECTION_RETRY_ENABLED=True,
        EXECUTOR_SECTION_RETRY_COOLDOWN_SECONDS=9.0,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _failing_once(monkeypatch, titles, sleeps, calls):
    """Fake call layer: sections in `titles` fail on their FIRST attempt only."""
    attempts = {title: 0 for title in titles}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        title = prompt.split("'")[1]
        calls.append(title)
        if title in attempts:
            attempts[title] += 1
            if attempts[title] == 1:
                raise ServiceUnavailableError(_TRANSIENT)
        return f"texto de {title}"

    monkeypatch.setattr(cg, "get_settings", _probe_settings)
    monkeypatch.setattr("time.sleep", sleeps.append)
    monkeypatch.setattr(cg, "call_executor_model", call)


def test_probe_p1_retry_recovers_both_failures_in_outline_order(monkeypatch):
    """P1: outline [A,B,C,D], B and D fail once -> calls A,B,C,D,B,D (one
    sequential retry each, outline order), the cooldown slept exactly once,
    all four sections present, no errors."""
    sleeps, calls = [], []
    _failing_once(monkeypatch, ["B", "D"], sleeps, calls)

    result = cg.content_generator(
        {"spec": {"outline": ["A", "B", "C", "D"], "title": "t", "audience": "a"}}
    )

    assert calls == ["A", "B", "C", "D", "B", "D"]
    assert sleeps == [9.0]
    assert [s["title"] for s in result["sections"]] == ["A", "B", "C", "D"]
    assert result["errors"] == []


def test_probe_p2_stop_at_per_retry_consult_keeps_byte_exact_error(monkeypatch):
    """P2: outline [A,B,C], B fails; the lifecycle stops exactly at consult 5 —
    the retry pass's per-job pre-check (the pass gate, consult 4, proceeds and
    sleeps). No retry call; B keeps its original error byte-exact."""
    sleeps, calls = [], []
    _failing_once(monkeypatch, ["B"], sleeps, calls)
    checks = {"count": 0}

    def lifecycle_check():
        checks["count"] += 1
        # 1-3: job boundaries of the single wave (A ok, B fails, C ok);
        # 4: retry-pass gate (proceed); 5: per-retry pre-check (STOP).
        return "cancelled" if checks["count"] > 4 else None

    # Re-install the fake call layer with the same attempt tracking.
    attempts = {"B": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        title = prompt.split("'")[1]
        calls.append(title)
        if title == "B":
            attempts["B"] += 1
            if attempts["B"] == 1:
                raise ServiceUnavailableError(_TRANSIENT)
        return f"texto de {title}"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["A", "B", "C"], "title": "t", "audience": "a"}},
        config={"configurable": {"lifecycle_check": lifecycle_check}},
    )

    assert calls == ["A", "B", "C"]
    assert sleeps == [9.0]
    assert [s["title"] for s in result["sections"]] == ["A", "C"]
    assert result["errors"] == [f"no se pudo redactar la seccion 'B': {_TRANSIENT}"]


def test_probe_p3_flag_off_means_no_retry_no_sleep(monkeypatch):
    """P3: EXECUTOR_SECTION_RETRY_ENABLED=false -> one attempt per section, no
    cooldown sleep, the error kept."""
    sleeps, calls = [], []
    _failing_once(monkeypatch, ["B"], sleeps, calls)
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _probe_settings(EXECUTOR_SECTION_RETRY_ENABLED=False),
    )

    result = cg.content_generator(
        {"spec": {"outline": ["A", "B"], "title": "t", "audience": "a"}}
    )

    assert calls == ["A", "B"]
    assert sleeps == []
    assert [s["title"] for s in result["sections"]] == ["A"]
    assert len(result["errors"]) == 1
    assert "B" in result["errors"][0]