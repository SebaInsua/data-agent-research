"""S8 (odd/tasks/executor-quality-wave-2.md): product provenance.

Provenance used to be a static string map with no model, timestamp or outcome
data. The assembled artifact must carry the LLM model (from config), a
generation timestamp and honest section counters (ok/failed) — without
inventing token counts the client does not expose.
"""

from datetime import datetime
from types import SimpleNamespace

from app.nodes.executor import assemble_product as ap

# Model name the config stub reports for the provenance assertion.
TEST_MODEL = "modelo-ejecutor-test"


def _state(**overrides):
    base = {
        "spec": {"title": "Guia", "outline": ["A", "B"], "first_version": None},
        "sections": [{"title": "A", "body": "texto de la seccion A"}],
        "errors": ["no se pudo redactar la seccion 'B': ServiceUnavailableError: down"],
        "warnings": [],
        "executor_id": "ex-prov",
    }
    base.update(overrides)
    return base


def _stub_model(monkeypatch):
    monkeypatch.setattr(
        ap,
        "get_settings",
        lambda: SimpleNamespace(EXECUTOR_LLM_MODEL=TEST_MODEL),
        raising=False,
    )


def test_provenance_carries_the_llm_model_from_config(monkeypatch):
    _stub_model(monkeypatch)
    result = ap.assemble_product(_state())

    assert result["product"]["provenance"]["llm_model"] == TEST_MODEL


def test_provenance_carries_a_generation_timestamp():
    result = ap.assemble_product(_state())

    generated_at = result["product"]["provenance"].get("generated_at")
    assert isinstance(generated_at, str) and generated_at
    # Valid ISO-8601 timestamp, timezone-aware.
    parsed = datetime.fromisoformat(generated_at)
    assert parsed.tzinfo is not None


def test_provenance_counts_sections_honestly():
    result = ap.assemble_product(_state())

    prov = result["product"]["provenance"]
    assert prov["sections_ok"] == 1
    assert prov["sections_failed"] == 1


def test_provenance_counts_zero_failures_when_no_errors():
    result = ap.assemble_product(_state(errors=[]))

    prov = result["product"]["provenance"]
    assert prov["sections_ok"] == 1
    assert prov["sections_failed"] == 0


def test_provenance_does_not_invent_token_counts(monkeypatch):
    """Honesty bound: call_executor_model returns only the content string and
    exposes no usage, so provenance must not mention tokens at all."""
    _stub_model(monkeypatch)
    result = ap.assemble_product(_state())

    keys = " ".join(result["product"]["provenance"]).lower()
    assert "token" not in keys


def test_provenance_preserves_the_previous_fields():
    """PRESERVE: the static provenance fields keep their shape and values."""
    result = ap.assemble_product(_state())

    prov = result["product"]["provenance"]
    assert prov["spec"] == "derived"
    assert prov["outline"] is None
    assert prov["content"] == "generated"
    assert prov["brief_provenance"] is None