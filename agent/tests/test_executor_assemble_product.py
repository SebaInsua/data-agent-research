"""S8 (odd/tasks/executor-quality-wave-2.md): product provenance.

Provenance used to be a static string map with no model, timestamp or outcome
data. The assembled artifact must carry the LLM model (from config), a
generation timestamp and honest section counters (ok/failed) — without
inventing token counts the client does not expose.
"""

from datetime import datetime
from types import SimpleNamespace

import pytest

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


# --- S2 (odd/tasks/executor-section-retry.md): honest recipe-count detection ---

# Run 17 wrote plain-text recipe headers in mixed styles and NONE matched the
# old regex, so declared_recipe_count came out null and the assembler silently
# delivered 17 of 25 promised recipes. Every documented header form — plain
# text (with optional RECETA prefix, any case) and the existing '##'/'###'
# and bold forms — must be detected with its own id.
_HEADER_EXAMPLES = [
    ("R-01 - Revuelto cremoso", 1),
    ("R-08: Crema de zapallo", 8),
    ("R-12 – Milanesa de pollo", 12),
    ("RECETA R-05: CREMOSO DE PALTA", 5),
    ("receta r-06: frittata", 6),
    ("## R-03. Guiso de la casa", 3),
    ("### R-09 · Sopa de lentejas", 9),
    ("**R-04. Tostada de revuelto**", 4),
]


@pytest.mark.parametrize("body, expected_id", _HEADER_EXAMPLES)
def test_recipe_header_examples_are_detected_with_the_right_id(body, expected_id):
    """S2: each MUST-match example is detected with its own id."""
    assert ap._recipe_header_ids(body) == [expected_id]


# S2 false positives: references, not headers — mid-sentence mentions, range
# references, bullet/list references, bare bold headers without a separator
# (base preparations) and ids without any separator. 'R-06 ... R-25' is an
# ellipsis range placeholder: the existing 'sections without recipe headers'
# fixtures rely on it NOT matching, so the dot separator must not accept '..'.
_NON_HEADER_BODIES = [
    "La R-03 es rápida de preparar",
    "R-15 a R-18: masas y hojaldre",
    "- R-01, R-02 y así sucesivamente",
    "**R-07 Puré de papa base**",
    "R-07 cremoso de acelga",
    "R-06 ... R-25",
]


@pytest.mark.parametrize("body", _NON_HEADER_BODIES)
def test_non_header_references_are_not_detected(body):
    """S2: each MUST-NOT example stays undetected."""
    assert ap._recipe_header_ids(body) == []


def test_run17_style_product_declares_its_headers_and_warns(monkeypatch):
    """S2 consequence: a run-17-style product (17 plain-text headers vs 25
    promised) declares 17 and carries the declared-vs-promised warning,
    instead of silent null delivery."""
    _stub_model(monkeypatch)
    styles = (" - ", ": ", " – ")
    headers = []
    for n in range(1, 18):
        if n == 5:
            headers.append(f"RECETA R-{n:02d}: Crema de zapallo")
        else:
            headers.append(f"R-{n:02d}{styles[n % 3]}Receta número {n}")
    state = _state(
        spec={
            "title": "Recetario",
            "outline": ["Desayunos", "Almuerzos"],
            "first_version": "25 recetas",
        },
        sections=[
            {"title": "Desayunos", "body": "\n".join(headers[:9])},
            {"title": "Almuerzos", "body": "\n".join(headers[9:])},
        ],
        errors=[],
    )
    result = ap.assemble_product(state)

    assert result["product"]["metadata"]["declared_recipe_count"] == 17
    warnings = result["product"]["warnings"]
    assert any("17" in w and "25" in w and "recetas numeradas" in w for w in warnings)


def test_mixed_header_styles_are_renumbered_consecutively(monkeypatch):
    """S2: '##', bold and plain-text headers renumber together in outline
    order; in-section references follow the mapping."""
    _stub_model(monkeypatch)
    state = _state(
        spec={
            "title": "Recetario",
            "outline": ["Desayunos", "Sopas", "Platos"],
            "first_version": "4 recetas",
        },
        sections=[
            {"title": "Desayunos", "body": "## R-04. Porras rápidas la masa (R-04)"},
            {"title": "Sopas", "body": "**R-02. Crema de zapallo** seguimos la base (R-02)"},
            {"title": "Platos", "body": "R-07 - Milanesa de pollo\nR-09 - Frittata (R-09)"},
        ],
        errors=[],
    )
    result = ap.assemble_product(state)
    bodies = {s["title"]: s["body"] for s in result["product"]["content"]}

    assert "## R-01. Porras" in bodies["Desayunos"]
    assert "(R-01)" in bodies["Desayunos"]
    assert "**R-02. Crema" in bodies["Sopas"]
    assert "R-03 - Milanesa" in bodies["Platos"]
    assert "R-04 - Frittata" in bodies["Platos"]
    assert "(R-04)" in bodies["Platos"]
    assert result["product"]["metadata"]["declared_recipe_count"] == 4