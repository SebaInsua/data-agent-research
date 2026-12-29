"""S1 (odd/tasks/executor-section-retry.md, T1): the second pass for sections lost
to transient service errors (run 17: 2 sections dropped by ServiceUnavailableError).

Fake LLM-call layer only (no network), mirroring the fixtures/helpers of
tests/test_executor_content_generator.py: get_settings is monkeypatched to a
SimpleNamespace, call_executor_model is a deterministic fake, time.sleep is
captured so the cooldown is observed without waiting.

Settings notes (same precedent as _resilience_settings in the existing suite):
- EXECUTOR_CONTENT_MAX_ATTEMPTS=1 so a transient failure ends a pass immediately
  with NO backoff sleep — the captured sleeps then contain ONLY the cooldown.
- Proofread pinned OFF and density minimums pinned to 1: the intent of these tests
  is the retry pass, not the proofread/density layers.
- The two retry fields are pinned explicitly (the production defaults live in
  config.py: enabled=True, cooldown=60.0).
"""
from types import SimpleNamespace

from app.core.exceptions import ServiceUnavailableError
from app.nodes.executor import content_generator as cg


def _retry_settings(**overrides):
    base = dict(
        EXECUTOR_CONTENT_CONCURRENCY=2,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=1,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=False,
        EXECUTOR_CONTENT_MIN_SECTION_CHARS=1,
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=1,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=1,
        EXECUTOR_GLOSSARY_WAVE_SIZE=4,
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
        EXECUTOR_SECTION_RETRY_ENABLED=True,
        EXECUTOR_SECTION_RETRY_COOLDOWN_SECONDS=42.0,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_transient_failure_then_retry_success_recovers_section(monkeypatch):
    """S1: a section lost to a transient error is re-run ONCE after the cooldown and
    recovers: the section enters the output normally, its error disappears, and the
    cooldown was slept exactly once."""
    monkeypatch.setattr(cg, "get_settings", lambda: _retry_settings())
    sleeps = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    attempts = {"Semana 2": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta la seccion 'Semana 2'"):
            attempts["Semana 2"] += 1
            if attempts["Semana 2"] == 1:
                raise ServiceUnavailableError("El servicio de IA respondio con un error")
            return "seccion recuperada"
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1", "Semana 2"], "title": "t", "audience": "a"}}
    )

    assert [s["title"] for s in result["sections"]] == ["Semana 1", "Semana 2"]
    assert result["sections"][1]["body"] == "seccion recuperada"
    assert result["errors"] == []
    assert attempts["Semana 2"] == 2  # first pass + exactly one retry
    assert sleeps == [42.0]  # the cooldown, slept exactly once


def test_failure_on_both_passes_keeps_original_error_and_two_attempts(monkeypatch):
    """S1: a second failure is final — the ORIGINAL error survives unchanged and the
    job ran exactly two attempts (one per pass), never a loop."""
    monkeypatch.setattr(cg, "get_settings", lambda: _retry_settings())
    sleeps = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    attempts = {"count": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta la seccion 'Semana 2'"):
            attempts["count"] += 1
            raise ServiceUnavailableError("El servicio de IA respondio con un error")
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1", "Semana 2"], "title": "t", "audience": "a"}}
    )

    assert [s["title"] for s in result["sections"]] == ["Semana 1"]
    assert len(result["errors"]) == 1
    assert "Semana 2" in result["errors"][0]
    # The original error is unchanged: same transient detail, no extra text.
    assert "El servicio de IA respondio con un error" in result["errors"][0]
    assert attempts["count"] == 2  # exactly two attempts: first pass + one retry
    assert sleeps == [42.0]


def test_lifecycle_stop_before_retry_pass_suppresses_retry(monkeypatch):
    """S1: when the lifecycle is already stopped before the retry pass, there is NO
    retry call and NO cooldown sleep; the failed job keeps its original error."""
    monkeypatch.setattr(
        cg, "get_settings", lambda: _retry_settings(EXECUTOR_CONTENT_CONCURRENCY=1)
    )
    sleeps = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    checks = {"count": 0}
    attempts = {"count": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta la seccion 'Semana 2'"):
            attempts["count"] += 1
            raise ValueError("respuesta ilegible del modelo")
        return "texto de la seccion"

    def lifecycle_check():
        checks["count"] += 1
        # Two job boundaries (sequential, one section each) proceed; every later
        # consult sees the stop — including the retry-pass gate.
        return "cancelled" if checks["count"] > 2 else None

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1", "Semana 2"], "title": "t", "audience": "a"}},
        config={"configurable": {"lifecycle_check": lifecycle_check}},
    )

    assert [s["title"] for s in result["sections"]] == ["Semana 1"]
    assert len(result["errors"]) == 1
    assert "Semana 2" in result["errors"][0]
    assert attempts["count"] == 1  # no retry call
    assert sleeps == []  # no cooldown sleep


def test_retry_disabled_flag_skips_the_retry_pass(monkeypatch):
    """S1: with EXECUTOR_SECTION_RETRY_ENABLED=false the failed job is NOT re-run:
    one attempt only, no cooldown sleep, the error is kept."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _retry_settings(EXECUTOR_SECTION_RETRY_ENABLED=False),
    )
    sleeps = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    attempts = {"count": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta la seccion 'Semana 2'"):
            attempts["count"] += 1
            raise ServiceUnavailableError("El servicio de IA respondio con un error")
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1", "Semana 2"], "title": "t", "audience": "a"}}
    )

    assert [s["title"] for s in result["sections"]] == ["Semana 1"]
    assert len(result["errors"]) == 1
    assert attempts["count"] == 1  # no retry
    assert sleeps == []


def test_retry_pass_does_not_rerun_already_ok_sections(monkeypatch):
    """S1: the retry pass re-runs ONLY the failed jobs (call counts): the ok sections
    are drafted exactly once each, in outline order the failed one is retried once."""
    monkeypatch.setattr(cg, "get_settings", lambda: _retry_settings())
    sleeps = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    calls = {}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta la seccion 'Semana 2'"):
            calls["Semana 2"] = calls.get("Semana 2", 0) + 1
            if calls["Semana 2"] == 1:
                raise ServiceUnavailableError("El servicio de IA respondio con un error")
            return "seccion recuperada"
        title = prompt.split("'")[1]
        calls[title] = calls.get(title, 0) + 1
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {
            "spec": {
                "outline": ["Semana 1", "Semana 2", "Semana 3"],
                "title": "t",
                "audience": "a",
            }
        }
    )

    assert [s["title"] for s in result["sections"]] == [
        "Semana 1", "Semana 2", "Semana 3",
    ]
    assert result["errors"] == []
    assert calls["Semana 2"] == 2  # the failed job: first pass + one retry
    assert calls["Semana 1"] == 1  # ok sections are never re-run
    assert calls["Semana 3"] == 1
    assert sleeps == [42.0]  # one cooldown for the whole pass, not per job


def test_lifecycle_stop_during_retry_race_keeps_original_error(monkeypatch):
    """S1 advisory P2b (independent verifier, 2026-12-28): when the lifecycle stop
    fires BETWEEN the retry pass's per-job pre-check and _run_job's own boundary
    check, _run_job returns _SKIPPED — the retry pass must NOT let that replace the
    failed result: the job keeps its original error (a lifecycle skip is not a
    section failure, and a silent loss is worse than a kept error)."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _retry_settings(EXECUTOR_CONTENT_CONCURRENCY=1),
    )
    sleeps = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    checks = {"count": 0}
    attempts = {"count": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta la seccion 'Semana 2'"):
            attempts["count"] += 1
            raise ServiceUnavailableError("El servicio de IA respondio con un error")
        return "texto de la seccion"

    def lifecycle_check():
        checks["count"] += 1
        # Consults 1-2: job boundaries of the waves (proceed). Consult 3: the
        # retry-pass gate (proceed). Consult 4: the per-retry pre-check (proceed).
        # Consult 5: _run_job's internal boundary check — the race window (stop).
        return "cancelled" if checks["count"] > 4 else None

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1", "Semana 2"], "title": "t", "audience": "a"}},
        config={"configurable": {"lifecycle_check": lifecycle_check}},
    )

    assert [s["title"] for s in result["sections"]] == ["Semana 1"]
    # The original error survives the _SKIPPED race instead of vanishing.
    assert len(result["errors"]) == 1
    assert "Semana 2" in result["errors"][0]
    assert "El servicio de IA respondio con un error" in result["errors"][0]
    assert attempts["count"] == 1  # _run_job stopped at its boundary: no LLM call
    assert sleeps == [42.0]  # the cooldown was slept once, before the pass


def test_inert_path_without_failures_never_sleeps_or_calls_extra(monkeypatch):
    """S1 inert path (rule 3): with no failed job the behavior is byte-identical to
    before — no cooldown sleep, no extra LLM calls (one draft per section)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _retry_settings())
    sleeps = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    calls = {"count": 0}

    def call(messages, response_format=None):
        calls["count"] += 1
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {
            "spec": {
                "outline": ["Semana 1", "Semana 2", "Semana 3"],
                "title": "t",
                "audience": "a",
            }
        }
    )

    assert [s["title"] for s in result["sections"]] == [
        "Semana 1", "Semana 2", "Semana 3",
    ]
    assert result["errors"] == []
    assert sleeps == []
    assert calls["count"] == 3