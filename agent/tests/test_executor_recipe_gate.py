"""S2 (odd/tasks/executor-quality-stabilization.md, T2): recipe-count completeness gate.

Evidence: run 16 delivered 23 of the 25 promised recipes and the 23 != 25 mismatch only
produced a warning (assemble_product._validate_content). With EXECUTOR_ENFORCE_RECIPE_COUNT
(default true), when the generated recipe sections declare fewer recipe headers than the
promised count, ONE targeted re-draft pass runs over them with a corrective hint demanding
the exact count; the headers are recounted once and any remaining shortfall degrades
honestly through the existing assembler warning — never a loop.

Fakes discriminate by prompt prefix (like the existing content-generator tests): the
corrective hint travels inside the drafting prompt and is matched by substring.
"""

from types import SimpleNamespace

from app.core.exceptions import ServiceUnavailableError
from app.nodes.executor import assemble_product as ap
from app.nodes.executor import content_generator as cg


def _gate_settings(**overrides):
    """Deterministic settings for gate tests. Proofread is pinned OFF by default so
    every LLM call is a draft (call counts are exact); individual tests opt in.

    EXECUTOR_ENFORCE_RECIPE_COUNT is deliberately NOT part of the base: getattr default
    True keeps these tests working while the field is absent (the sibling wave adds it to
    config.py); tests that pin the flag do so explicitly.

    S6 (odd/tasks/executor-quality-stabilization.md, T6) fields: the per-type density
    minimums pinned to 0 — the intent of this file is the count gate, not density; the
    support bodies here are 19-43 chars, so a 200 floor would inflate the call-count
    assertions (the gate re-drafts would pay density retries). The S6 density tests
    live in tests/test_executor_section_density.py with honest thresholds.
    """
    base = dict(
        EXECUTOR_CONTENT_CONCURRENCY=2,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=False,
        EXECUTOR_CONTENT_MIN_SECTION_CHARS=1,
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=0,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=0,
        EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS=600.0,
        EXECUTOR_GLOSSARY_WAVE_SIZE=4,
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _recipe_bodies(count):
    """A recipe-section body declaring `count` recipe headers ('## R-NN')."""
    lines = [f"## R-{i:02d} Receta numero {i}" for i in range(1, count + 1)]
    return "\n".join(lines) + "\n\nTexto de la receta con ingredientes y preparacion."


SPEC_25 = {
    "outline": ["Recetas"],
    "title": "Recetario",
    "audience": "cocineros",
    "first_version": "25 recetas",
}

HINT = "Hint correctivo de completitud"


def _stub_assembler_model(monkeypatch):
    """assemble_product reads EXECUTOR_LLM_MODEL for provenance; stub the config."""
    monkeypatch.setattr(
        ap, "get_settings",
        lambda: SimpleNamespace(EXECUTOR_LLM_MODEL="modelo-ejecutor-test"),
        raising=False,
    )


# --- (a) declared short of promised -> one targeted pass, hint present, recount ---

def test_declared_short_of_promised_runs_one_targeted_redraft_with_hint(monkeypatch):
    """S2: 23 declared headers vs 25 promised -> ONE targeted re-draft of the recipe
    section carrying the corrective hint (exact count demanded), the recount reaches 25,
    and no further pass runs (never a loop)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _gate_settings())
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if HINT in prompt:
            return _recipe_bodies(25)
        return _recipe_bodies(23)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": SPEC_25})

    assert result["errors"] == []
    assert len(result["sections"]) == 1
    body = result["sections"][0]["body"]
    # Recount: all 25 recipes declared after the targeted pass.
    for i in range(1, 26):
        assert f"## R-{i:02d}" in body
    hint_prompts = [p for p in prompts if HINT in p]
    assert len(hint_prompts) == 1
    hint = hint_prompts[0]
    assert "conteo exacto" in hint
    assert "menos headers de receta" in hint
    # Exactly one draft + one re-draft: one pass, punto.
    assert len(prompts) == 2


def test_gate_redrafts_every_recipe_section_when_the_total_is_short(monkeypatch):
    """S2: with two recipe chapters jointly declaring fewer headers than promised, the
    targeted pass re-drafts both recipe sections (they are the ones that should declare
    more); non-recipe sections are never re-drafted."""
    monkeypatch.setattr(cg, "get_settings", lambda: _gate_settings())
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if HINT in prompt:
            return _recipe_bodies(13)
        if "Redacta la seccion 'Recetas A'" in prompt:
            return _recipe_bodies(11)
        if "Redacta la seccion 'Recetas B'" in prompt:
            return _recipe_bodies(12)
        return "texto de la introduccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    spec = {
        "outline": ["Introduccion", "Recetas A", "Recetas B"],
        "title": "Recetario",
        "audience": "cocineros",
        "first_version": "25 recetas",
    }
    result = cg.content_generator({"spec": spec})

    # 11 + 12 = 23 < 25 -> both recipe sections re-drafted; the intro is untouched.
    hint_prompts = [p for p in prompts if HINT in p]
    assert len(hint_prompts) == 2
    assert any("Redacta la seccion 'Recetas A'" in p for p in hint_prompts)
    assert any("Redacta la seccion 'Recetas B'" in p for p in hint_prompts)
    # The outline listing travels in every draft prompt (S4), so discriminate by the
    # drafted section's own title: the intro is never re-drafted.
    assert not any("Redacta la seccion 'Introduccion'" in p and HINT in p for p in prompts)
    assert result["errors"] == []
    assert len(result["sections"]) == 3


# --- (b) recount still short -> honest degradation, exactly one re-draft ---

def test_recount_still_short_degrades_honestly_with_a_single_redraft(monkeypatch):
    """S2: when the re-draft still declares fewer headers than promised, the run degrades
    honestly: the section is kept, exactly ONE re-draft ran (no loop), and the existing
    assembler warning reports the shortfall end to end."""
    monkeypatch.setattr(cg, "get_settings", lambda: _gate_settings())
    monkeypatch.setattr(ap, "get_settings", lambda: SimpleNamespace(EXECUTOR_LLM_MODEL="m"), raising=False)
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        # The re-draft cannot recover: it declares the same 23 headers.
        return _recipe_bodies(23)

    monkeypatch.setattr(cg, "call_executor_model", call)

    generated = cg.content_generator({"spec": SPEC_25})

    # Exactly one targeted pass, never a loop.
    assert sum(1 for p in prompts if HINT in p) == 1
    assert len(prompts) == 2
    assert len(generated["sections"]) == 1
    assert generated["errors"] == []
    assert "## R-23" in generated["sections"][0]["body"]
    assert "## R-24" not in generated["sections"][0]["body"]

    # Honest degradation through the EXISTING assembler warning (S2 spec).
    result = ap.assemble_product({"spec": SPEC_25, "executor_id": "ex-gate", **generated})
    assert result["status"] == "succeeded"
    assert any(
        "declara 23 recetas numeradas" in w and "promete 25" in w
        for w in result["product"]["warnings"]
    )


# --- (c) flag False -> no pass; attribute absent -> default True, no AttributeError ---

def test_flag_off_skips_the_gate(monkeypatch):
    """S2: with EXECUTOR_ENFORCE_RECIPE_COUNT=false the gate never fires: no re-draft,
    no hint in any prompt, sections exactly as generated."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _gate_settings(EXECUTOR_ENFORCE_RECIPE_COUNT=False),
    )
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return _recipe_bodies(23)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": SPEC_25})

    assert not any(HINT in p for p in prompts)
    assert len(prompts) == 1
    assert result["sections"] == [{"title": "Recetas", "body": _recipe_bodies(23)}]
    assert result["errors"] == []


def test_gate_defaults_to_enabled_when_the_setting_is_absent(monkeypatch):
    """S2 compat: the flag is read with getattr default True, so the gate is active even
    while EXECUTOR_ENFORCE_RECIPE_COUNT does not exist in settings (the sibling wave adds
    it to config.py); nothing raises AttributeError."""
    settings = _gate_settings()  # no EXECUTOR_ENFORCE_RECIPE_COUNT attribute
    assert not hasattr(settings, "EXECUTOR_ENFORCE_RECIPE_COUNT")
    monkeypatch.setattr(cg, "get_settings", lambda: settings)
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        return _recipe_bodies(25) if HINT in prompt else _recipe_bodies(23)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": SPEC_25})

    assert sum(1 for p in prompts if HINT in p) == 1
    assert "## R-25" in result["sections"][0]["body"]


# --- (d) declared == promised -> no pass ---

def test_declared_matching_promised_skips_the_gate(monkeypatch):
    """S2: when the declared headers already match the promised count, no re-draft runs
    (no wasted LLM calls, no hint)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _gate_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return _recipe_bodies(25)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": SPEC_25})

    assert not any(HINT in p for p in prompts)
    assert len(prompts) == 1
    assert result["errors"] == []


# --- (e) promised None (non-recipe product) -> no pass ---

def test_non_recipe_product_skips_the_gate(monkeypatch):
    """S2: when the spec promises no recipe count (no first_version, or a number not
    anchored to a unit word), the gate never fires."""
    monkeypatch.setattr(cg, "get_settings", lambda: _gate_settings())

    for first_version in (None, "guia de 3 niveles"):
        prompts = []

        def call(messages, response_format=None):
            prompts.append(messages[0]["content"])
            return "texto de la seccion"

        monkeypatch.setattr(cg, "call_executor_model", call)

        spec = {
            "outline": ["Introduccion"],
            "title": "Guia",
            "audience": "a",
            "first_version": first_version,
        }
        result = cg.content_generator({"spec": spec})

        assert not any(HINT in p for p in prompts)
        assert len(prompts) == 1
        assert result["sections"] == [{"title": "Introduccion", "body": "texto de la seccion"}]


def test_gate_does_not_fire_when_no_section_declares_recipe_headers(monkeypatch):
    """S2 boundary: a promised count with sections that declare NO recipe headers leaves
    no section identified as a recipe section; the gate degrades honestly instead of
    re-drafting unrelated sections (the assembler warning reports the shortfall)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _gate_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return "texto de la seccion sin headers de receta"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": SPEC_25})

    assert not any(HINT in p for p in prompts)
    assert len(prompts) == 1
    assert result["sections"] == [
        {"title": "Recetas", "body": "texto de la seccion sin headers de receta"}
    ]


# --- Risk pin: the inert path stays byte-identical (no gate interference) ---

def test_inert_gate_returns_the_exact_pre_gate_payload(monkeypatch):
    """Risk pin (item 3): when the gate cannot fire (count already met), the returned
    payload is exactly the pre-gate shape — sections, errors and warnings unchanged and
    no corrective hint ever reaches a prompt."""
    monkeypatch.setattr(cg, "get_settings", lambda: _gate_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return _recipe_bodies(25)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": SPEC_25})

    assert result == {
        "sections": [{"title": "Recetas", "body": _recipe_bodies(25)}],
        "errors": [],
        "warnings": [],
    }
    assert not any(HINT in p for p in prompts)


# --- The re-draft flows through the same sanitize/proofread path ---

def test_redrafted_section_flows_through_sanitize_and_proofread(monkeypatch):
    """S2: the re-drafted body is not raw: it goes through the same sanitize/proofread
    path as any draft (the proofread result is the section body)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _gate_settings(EXECUTOR_PROOFREAD_ENABLED=True))
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if prompt.startswith("Redacta"):
            return _recipe_bodies(25) if HINT in prompt else _recipe_bodies(23)
        # Proofread keeps the R-NN signature intact; adds a marker to detect it.
        return "Cuerpo corregido por el proofread.\n" + _recipe_bodies(25)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": SPEC_25})

    assert result["errors"] == []
    body = result["sections"][0]["body"]
    assert body.startswith("Cuerpo corregido por el proofread.")
    assert "## R-25" in body
    # draft(23) + proofread + re-draft(25) + proofread: four calls, one pass.
    assert len(prompts) == 4


def test_redraft_proofread_failure_keeps_the_redraft_and_warns(monkeypatch):
    """S2 best-effort: a failing proofread over the re-drafted body keeps the re-drafted
    body and merges its warning; the section survives and the run never breaks."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _gate_settings(EXECUTOR_PROOFREAD_ENABLED=True, EXECUTOR_CONTENT_MAX_ATTEMPTS=1),
    )

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return _recipe_bodies(25) if HINT in prompt else _recipe_bodies(23)
        raise ValueError("boom del proofread")

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": SPEC_25})

    assert result["errors"] == []
    assert "## R-25" in result["sections"][0]["body"]
    assert any("proofreading" in w and "Recetas" in w for w in result["warnings"])


def test_failed_redraft_keeps_the_original_section(monkeypatch):
    """S2 honest degradation: a re-draft that exhausts its attempts keeps the ORIGINAL
    section body (never fabricates, never replaces with nothing); the assembler warning
    remains the honest report of the shortfall."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _gate_settings(EXECUTOR_CONTENT_MAX_ATTEMPTS=1),
    )
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if HINT in prompt:
            raise ServiceUnavailableError("El servicio de IA tardó demasiado en responder.")
        return _recipe_bodies(23)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": SPEC_25})

    assert result["sections"] == [{"title": "Recetas", "body": _recipe_bodies(23)}]
    assert result["errors"] == []
    assert sum(1 for p in prompts if HINT in p) == 1


# --- The re-draft respects the running glossary when one exists ---

def test_gate_redraft_respects_the_running_glossary(monkeypatch):
    """S2: the targeted re-draft runs after the waves and sees the running glossary
    extracted between waves (ingredients, names, structural promises), like any other
    draft of the last wave."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _gate_settings(EXECUTOR_GLOSSARY_WAVE_SIZE=1, EXECUTOR_PROOFREAD_ENABLED=False),
    )
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if prompt.startswith("De las siguientes"):
            return (
                '{"ingredientes": ["harina 500 g"], "nombres_propios": ["Chivito"], '
                '"promesas": ["25 recetas"]}'
            )
        if HINT in prompt:
            return _recipe_bodies(13)
        return _recipe_bodies(11)

    monkeypatch.setattr(cg, "call_executor_model", call)

    spec = {
        "outline": ["Recetas A", "Recetas B"],
        "title": "Recetario",
        "audience": "cocineros",
        "first_version": "25 recetas",
    }
    result = cg.content_generator({"spec": spec})

    # 11 + 11 = 22 < 25 -> both recipe sections re-drafted; the recount (13+13) meets
    # the promise, so no further pass runs.
    hint_prompts = [p for p in prompts if HINT in p]
    assert len(hint_prompts) == 2
    for hint_prompt in hint_prompts:
        assert "harina 500 g" in hint_prompt
        assert "Chivito" in hint_prompt
    assert result["errors"] == []
    # wave1 draft + extraction + wave2 draft + 2 re-drafts = 5 calls.
    assert len(prompts) == 5