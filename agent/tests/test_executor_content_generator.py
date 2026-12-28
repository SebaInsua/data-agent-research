import json
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.core.exceptions import ServiceUnavailableError
from app.nodes.executor import content_generator as cg


def _resilience_settings(**overrides):
    """Deterministic settings for retry-focused tests (fast backoff, bounded attempts).

    Wave-2 (odd/tasks/executor-quality-wave-2.md, S1/S3) fields: the proofread budget
    threshold and the draft sanity minimum. The minimum is set to 1 so the historical
    short fake content in these tests keeps passing (PRESERVE); the S3 tests override
    it explicitly to exercise the check.

    Wave-3 (odd/tasks/executor-quality-wave-3.md) fields: the rich proofread tier
    threshold, the glossary wave size and the structured-output flag. The flag is
    pinned OFF here: the historical fakes return plain strings, so these tests pin
    the plain-text draft path (PRESERVE); the wave-3 S3 tests opt in explicitly
    with honest JSON-returning doubles.

    S6 (odd/tasks/executor-quality-stabilization.md, T6) fields: the per-type density
    minimums (recipe chapter / support section). Pinned to 1 here — the intent of these
    tests is the retry/sanitize/prompt behavior, not density, and the historical fake
    bodies are short; the S6 density tests in tests/test_executor_section_density.py
    opt in explicitly with honest thresholds (3000/1500).
    """
    base = dict(
        EXECUTOR_CONTENT_CONCURRENCY=2,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=True,
        EXECUTOR_PROOFREAD_MIN_REMAINING_SECONDS=120.0,
        EXECUTOR_CONTENT_MIN_SECTION_CHARS=1,
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=1,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=1,
        EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS=600.0,
        EXECUTOR_GLOSSARY_WAVE_SIZE=4,
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_section_retries_transient_failure_until_success(monkeypatch):
    """S1/T1: a section that times out is retried and recovered, never dropped."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    calls = {"count": 0}

    def flaky_call(messages, response_format=None):
        calls["count"] += 1
        if calls["count"] < 3:
            raise ServiceUnavailableError("El servicio de IA tardó demasiado en responder.")
        return "seccion recuperada"

    monkeypatch.setattr(cg, "call_executor_model", flaky_call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "seccion recuperada"}]
    assert result["errors"] == []
    # 3 intentos de borrado + 1 pasada de proofreading sobre la seccion recuperada.
    assert calls["count"] == 4


def test_section_fails_only_after_exhausting_attempts(monkeypatch):
    """S1/T1: a section is dropped only after every attempt has failed."""
    monkeypatch.setattr(
        cg, "get_settings", lambda: _resilience_settings(EXECUTOR_CONTENT_MAX_ATTEMPTS=2)
    )
    calls = {"count": 0}

    def always_failing(messages, response_format=None):
        calls["count"] += 1
        raise ServiceUnavailableError("El servicio de IA tardó demasiado en responder.")

    monkeypatch.setattr(cg, "call_executor_model", always_failing)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 2"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == []
    assert len(result["errors"]) == 1
    assert "Semana 2" in result["errors"][0]
    assert calls["count"] == 2


def test_retry_backoff_grows_exponentially(monkeypatch):
    """S1/T1: backoff delays grow exponentially between attempts."""
    monkeypatch.setattr(
        cg, "get_settings", lambda: _resilience_settings(EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=1.0)
    )
    sleeps = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    calls = {"count": 0}

    def flaky_call(messages, response_format=None):
        calls["count"] += 1
        if calls["count"] < 3:
            raise ServiceUnavailableError("timeout")
        return "ok"

    monkeypatch.setattr(cg, "call_executor_model", flaky_call)

    cg.content_generator({"spec": {"outline": ["Semana 3"], "title": "t", "audience": "a"}})

    assert sleeps == [1.0, 2.0]


def test_prompt_includes_global_recipe_numbering_and_language_rules(monkeypatch):
    """S2/T2 + S4/T4: the drafting prompt must demand global R-01..R-NN numbering,
    strict Spanish, and no foreign-language artifacts."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    prompts = []

    def capture(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return "texto"

    monkeypatch.setattr(cg, "call_executor_model", capture)

    cg.content_generator({
        "spec": {
            "outline": ["Recetas"],
            "title": "Recetario vegano semanal",
            "audience": "cocineros",
            "first_version": "25 recetas",
        }
    })

    prompt = prompts[0]
    assert "R-01" in prompt
    assert "R-25" in prompt
    assert "25" in prompt
    lowered = prompt.lower()
    assert "espanol" in lowered
    assert "chino" in lowered
    assert "catalan" in lowered
    assert "ingles" in lowered


def test_generated_text_strips_cjk_artifacts(monkeypatch):
    """S4/T4: CJK characters emitted by the model are stripped deterministically."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())

    def cjk_call(messages, response_format=None):
        return "1包 pan rallado   y 2 cucharadas"

    monkeypatch.setattr(cg, "call_executor_model", cjk_call)

    result = cg.content_generator(
        {"spec": {"outline": ["Recetas"], "title": "t", "audience": "a"}}
    )

    assert result["sections"][0]["body"] == "1 pan rallado y 2 cucharadas"


def test_sanitize_collapses_adjacent_duplicated_words():
    """Guarda determinista de duplicacion (calidad): 'X X' con 4+ letras -> 'X'.

    Catchea errores de generacion como 'comidas comidas'; deja intactas las repeticiones
    cortas que pueden ser enfasis legitimo ('no no', 'ay ay') y no cruza saltos de linea.
    """
    s = cg._sanitize_body
    # Duplicacion de 4+ letras se colapsa (error de generacion).
    assert s("cuantas comidas comidas preparaste") == "cuantas comidas preparaste"
    assert s("Comidas Comidas listas") == "Comidas listas"
    # Triple duplicacion colapsa por completo.
    assert s("comidas comidas comidas") == "comidas"
    # Repeticiones cortas (enfasis legitimo) se conservan.
    assert s("no no, asi no") == "no no, asi no"
    assert s("ay ay que duelen") == "ay ay que duelen"
    # No cruza el limite de linea.
    assert s("comidas\ncomidas") == "comidas\ncomidas"


def test_content_generator_drafts_sections_concurrently(monkeypatch):
    """A+B: las secciones se redactan en paralelo (no en serie) preservando el orden del outline.

    Wave-2 (S3): el fake devuelve contenido realista (>= EXECUTOR_CONTENT_MIN_SECTION_CHARS,
    default 200) porque los drafts cortos ahora son error de seccion; el resto del test
    (paralelismo + orden) conserva su intencion original.

    Wave-3 (S3): este test corre contra el Settings REAL (structured output activado por
    default), asi que el fake distingue: el draft devuelve el payload JSON {"body": ...}
    y la pasada de proofreading texto plano. El paralelismo y el orden conservan su
    intencion original.

    S6 (odd/tasks/executor-quality-stabilization.md, T6): el body del fake se paddpear
    al umbral de apoyo del spec (1500, default activo del Settings REAL — mismo
    precedente que el paddpear a >= 200 de wave-2): el chequeo de densidad por tipo no
    debe dispararse aqui, porque la intencion del test es el paralelismo y el orden.
    """
    lock = threading.Lock()
    inflight = {"current": 0, "max": 0}

    def fake_call(messages, response_format=None):
        prompt = messages[0]["content"]
        with lock:
            inflight["current"] += 1
            inflight["max"] = max(inflight["max"], inflight["current"])
        time.sleep(0.05)
        with lock:
            inflight["current"] -= 1
        body = (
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
            "de coccion ni la metodologia de trabajo de la base. Las evidencias de este "
            "plato se documentan con fotos de cada etapa clave y un cronograma sugerido "
            "de compra y organizacion para que el comprador avance con calma sin perder "
            "el hilo de la preparacion ni de los ingredientes principales del plato."
        )
        assert len(body) >= 1500  # pin S6: body del fake sobre el umbral de apoyo
        if prompt.startswith("Redacta"):
            return json.dumps({"body": body})
        return body

    monkeypatch.setattr(cg, "call_executor_model", fake_call)

    outline = [f"capitulo {i}" for i in range(4)]
    result = cg.content_generator({"spec": {"outline": outline, "title": "t", "audience": "a"}})

    assert len(result["sections"]) == 4
    assert result["errors"] == []
    assert [s["title"] for s in result["sections"]] == outline
    # En serie el max seria 1; en paralelo debe ser > 1.
    assert inflight["max"] > 1


def test_proofread_pass_corrects_typos_without_changing_structure(monkeypatch):
    """La pasada de proofreading corrige erratas sin alterar titulo ni cantidad de secciones."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())

    # borrador con errata -> proofreading la corrige
    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return "El batch cookin te aforra tiempo y dinero"
        return "El batch cooking te ahorra tiempo y dinero"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": {"outline": ["Introduccion"], "title": "t", "audience": "a"}})

    assert result["sections"] == [{"title": "Introduccion", "body": "El batch cooking te ahorra tiempo y dinero"}]
    assert result["errors"] == []


def test_proofread_keeps_draft_when_model_unavailable(monkeypatch):
    """Degradacion honesta: si el proofreading falla, se conserva el borrador sin erratas nuevas."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings(EXECUTOR_CONTENT_MAX_ATTEMPTS=1))

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return "texto del borrador"
        raise ServiceUnavailableError("El servicio de IA no está disponible.")

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}})

    assert result["sections"] == [{"title": "Semana 1", "body": "texto del borrador"}]
    assert result["errors"] == []


def test_proofread_rejected_when_it_perturbs_recipe_ids(monkeypatch):
    """Guarda: si el proofreading altera los tokens R-NN, se rechaza y queda el borrador."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return "La receta R-01 queda lista"
        # el proofreading rompe el id de receta -> debe rechazarse
        return "La receta R-99 queda lista"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({"spec": {"outline": ["Recetas"], "title": "t", "audience": "a"}})

    assert result["sections"][0]["body"] == "La receta R-01 queda lista"
    assert "R-99" not in result["sections"][0]["body"]


def test_proofread_disabled_skips_the_correction_pass(monkeypatch):
    """Con EXECUTOR_PROOFREAD_ENABLED=false no se invoca el proofreading: solo se redacta.

    Sirve para el A/B de calidad vs velocidad: apagando el flag el generador hace la mitad
    de las llamadas LLM y conserva el borrador (sin pasada de correccion).
    """
    monkeypatch.setattr(
        cg, "get_settings", lambda: _resilience_settings(EXECUTOR_PROOFREAD_ENABLED=False)
    )
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return "texto del borrador con errata"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto del borrador con errata"}]
    assert result["errors"] == []
    # Una sola llamada (el borrador); el proofreading NO se ejecuta.
    assert len(prompts) == 1
    assert prompts[0].startswith("Redacta")

# --- T2 (odd/tasks/purpose-aware-product-formatting.md, S1/S2): format elements ---

def test_format_elements_render_as_content_blocks(monkeypatch):
    """S1: cada elemento planificado se renderiza como bloque de contenido dentro
    del pipeline de secciones, con instrucciones por elemento en el prompt."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return "contenido del bloque"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({
        "spec": {
            "outline": ["Introduccion"],
            "title": "Curso de guitarra",
            "audience": "principiantes",
            "format_elements": [{"type": "checklists", "topic": "organizacion semanal"}],
        }
    })

    # El outline se redacta primero; el elemento se anade como bloque posterior.
    assert [s["title"] for s in result["sections"]] == [
        "Introduccion",
        "checklists: organizacion semanal",
    ]
    assert result["sections"][1]["body"] == "contenido del bloque"
    assert result["errors"] == []
    # Instruccion por elemento presente en el prompt de borrado del bloque.
    element_prompts = [p for p in prompts if p.startswith("Redacta") and "checklists" in p]
    assert element_prompts, prompts
    assert "organizacion semanal" in element_prompts[0]


def test_failed_format_element_degrades_without_fabrication(monkeypatch):
    """S1: si un elemento no se puede redactar, se degrada honestamente: sin bloque,
    sin invencion, y el resto del pipeline intacto."""
    monkeypatch.setattr(
        cg, "get_settings", lambda: _resilience_settings(EXECUTOR_CONTENT_MAX_ATTEMPTS=1)
    )

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if "checklists" in prompt:
            raise ServiceUnavailableError("El servicio de IA tardó demasiado en responder.")
        return "texto de la introduccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({
        "spec": {
            "outline": ["Introduccion"],
            "title": "t",
            "audience": "a",
            "format_elements": [{"type": "checklists", "topic": "organizacion"}],
        }
    })

    assert [s["title"] for s in result["sections"]] == ["Introduccion"]
    assert result["errors"]
    assert any("checklists" in err for err in result["errors"])


def test_malformed_format_elements_are_skipped(monkeypatch):
    """S1: entradas malformed (sin tipo) se omiten; un elemento sin topic se
    renderiza con su tipo como titulo."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())

    def call(messages, response_format=None):
        return "contenido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({
        "spec": {
            "outline": [],
            "title": "t",
            "audience": "a",
            "format_elements": [
                {"type": "  ", "topic": "x"},
                "junk",
                None,
                {"topic": "sin tipo"},
                {"type": "glosario", "topic": ""},
            ],
        }
    })

    assert [s["title"] for s in result["sections"]] == ["glosario"]
    assert result["errors"] == []


# --- T1 (odd/tasks/executor-high-impact.md, S1): catch-all de error por seccion ---

def test_non_service_unavailable_draft_error_fails_only_that_section(monkeypatch):
    """S1: cualquier excepcion no-ServiceUnavailable del draft queda registrada como
    error de ESA seccion (con tipo y detalle); las secciones hermanas completan y
    nada se propaga por executor.map."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    draft_calls = []

    def broken_call(messages, response_format=None):
        prompt = messages[0]["content"]
        # Discrimina por la instruccion de borrado con el titulo entrecomillado: el outline
        # completo viaja en cada prompt (S4), asi que "Semana 2" suelto ya no discrimina.
        if prompt.startswith("Redacta la seccion 'Semana 2'"):
            draft_calls.append(prompt)
            raise ValueError("respuesta ilegible del modelo")
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", broken_call)

    result = cg.content_generator({
        "spec": {"outline": ["Semana 1", "Semana 2"], "title": "t", "audience": "a"}
    })

    assert [s["title"] for s in result["sections"]] == ["Semana 1"]
    assert len(result["errors"]) == 1
    assert "Semana 2" in result["errors"][0]
    assert "ValueError" in result["errors"][0]
    assert "respuesta ilegible del modelo" in result["errors"][0]
    # El ValueError es un error determinista (no transitorio): no se reintenta;
    # solo ServiceUnavailableError entra en el backoff existente.
    assert len(draft_calls) == 1


def test_non_service_unavailable_proofread_error_keeps_draft_and_warns(monkeypatch):
    """S1: un proofread que explota no mata el grafo: se conserva el borrador y se
    registra un warning de proofreading (degradacion honesta, sin fabricar nada)."""
    monkeypatch.setattr(
        cg, "get_settings", lambda: _resilience_settings(EXECUTOR_CONTENT_MAX_ATTEMPTS=1)
    )

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return "texto del borrador"
        raise KeyError("choices")

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto del borrador"}]
    assert result["errors"] == []
    assert any("proofreading" in w and "Semana 1" in w for w in result.get("warnings", []))


def test_proofread_warning_preserves_preexisting_state_warnings(monkeypatch):
    """PRESERVE: los warnings previos del estado (herencia del brief) sobreviven al
    warning nuevo de proofreading; el nodo los devuelve combinados."""
    monkeypatch.setattr(
        cg, "get_settings", lambda: _resilience_settings(EXECUTOR_CONTENT_MAX_ATTEMPTS=1)
    )

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return "texto del borrador"
        raise ValueError("boom")

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({
        "spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"},
        "warnings": ["warning del brief"],
    })

    assert "warning del brief" in result["warnings"]
    assert any("proofreading" in w for w in result["warnings"])


def test_failed_section_artifact_keeps_successful_sections_and_lists_errors(monkeypatch):
    """S1 ponta a ponta (nodo + ensamblador): con una seccion rota el artefacto se
    arma igual, conserva las secciones exitosas, lista la fallida en errors y no
    fabrica contenido para la ausente."""
    from app.nodes.executor.assemble_product import assemble_product

    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())

    def broken_call(messages, response_format=None):
        prompt = messages[0]["content"]
        # Discrimina por la instruccion de borrado con el titulo entrecomillado: el outline
        # completo viaja en cada prompt (S4), asi que "Semana 2" suelto ya no discrimina.
        if prompt.startswith("Redacta la seccion 'Semana 2'"):
            raise ValueError("respuesta ilegible del modelo")
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", broken_call)

    spec = {"outline": ["Semana 1", "Semana 2"], "title": "t", "audience": "a"}
    generated = cg.content_generator({"spec": spec})
    result = assemble_product({"spec": spec, "executor_id": "ex-t1", **generated})

    assert result["status"] == "succeeded"
    assert [s["title"] for s in result["product"]["content"]] == ["Semana 1"]
    assert len(result["product"]["errors"]) == 1
    assert "Semana 2" in result["product"]["errors"][0]
    assert result["product"]["metadata"]["generated_sections"] == 1


# --- T2 (odd/tasks/executor-high-impact.md, S2): section-boundary lifecycle checks ---

def test_lifecycle_check_stops_new_sections_without_starting_them(monkeypatch):
    """S2: when the lifecycle check returns a stop reason, sections whose boundary has
    not run yet are NOT started: no LLM call, no section, and no error (cancellation or
    deadline is not a section failure). Sections already in flight complete."""
    monkeypatch.setattr(
        cg, "get_settings", lambda: _resilience_settings(EXECUTOR_PROOFREAD_ENABLED=False)
    )
    calls = {"count": 0}
    checks = {"count": 0}

    def fake_call(messages, response_format=None):
        calls["count"] += 1
        return "texto de la seccion"

    def lifecycle_check():
        # The first two section boundaries proceed; every later boundary sees the stop.
        checks["count"] += 1
        return "cancelled" if checks["count"] > 2 else None

    monkeypatch.setattr(cg, "call_executor_model", fake_call)

    result = cg.content_generator(
        {
            "spec": {
                "outline": ["Semana 1", "Semana 2", "Semana 3", "Semana 4"],
                "title": "t",
                "audience": "a",
            }
        },
        config={"configurable": {"lifecycle_check": lifecycle_check}},
    )

    # Exactly the two sections whose boundary ran before the stop were drafted; the
    # other two were never started (no calls, no sections, no errors).
    assert calls["count"] == 2
    assert len(result["sections"]) == 2
    assert result["errors"] == []


def test_lifecycle_stop_lets_the_inflight_section_finish(monkeypatch):
    """S2 honest semantics: with one worker, the section already in flight completes and
    lands in `sections`; every later section is skipped without an LLM call."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_CONTENT_CONCURRENCY=1, EXECUTOR_PROOFREAD_ENABLED=False
        ),
    )
    stopped = threading.Event()
    calls = {"count": 0}

    def fake_call(messages, response_format=None):
        calls["count"] += 1
        stopped.set()  # the first section is now in flight -> lifecycle is stopped
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", fake_call)

    def lifecycle_check():
        return "cancelled" if stopped.is_set() else None

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1", "Semana 2"], "title": "t", "audience": "a"}},
        config={"configurable": {"lifecycle_check": lifecycle_check}},
    )

    assert calls["count"] == 1
    assert [s["title"] for s in result["sections"]] == ["Semana 1"]
    assert result["errors"] == []


def test_spec_without_format_elements_keeps_section_pipeline(monkeypatch):
    """PRESERVE: sin format_elements el pipeline de secciones no cambia."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())

    def call(messages, response_format=None):
        return "texto"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto"}]
    assert result["errors"] == []


# --- Wave 2 (odd/tasks/executor-quality-wave-2.md, T1): S1-S5 quality bundle ---

# --- S1: budget-aware proofread skip (deadline signal via config.configurable) ---

def test_tight_deadline_budget_skips_proofread_with_honest_warning(monkeypatch):
    """S1: when the remaining deadline budget cannot justify a second full LLM call,
    the section keeps its draft (proofread skipped) and an honest warning is emitted;
    the run never breaks."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return "texto del borrador"

    monkeypatch.setattr(cg, "call_executor_model", call)

    # 60s remaining, under the 120s configurable threshold.
    deadline = datetime.now(timezone.utc) + timedelta(seconds=60)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto del borrador"}]
    assert result["errors"] == []
    # Solo el borrado corrio; el proofread se salteo por budget.
    assert len(prompts) == 1
    assert prompts[0].startswith("Redacta")
    assert any(
        "proofread" in w and "Semana 1" in w and "borrador" in w
        for w in result["warnings"]
    )


def test_budget_accepts_iso_deadline_string(monkeypatch):
    """S1: the deadline signal also arrives as an ISO-8601 string (the worker passes
    the execution row's field shape); the same budget skip applies."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return "texto del borrador"

    monkeypatch.setattr(cg, "call_executor_model", call)

    deadline = (datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat()
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto del borrador"}]
    assert len(prompts) == 1
    assert any("proofread" in w for w in result["warnings"])


def test_generous_budget_keeps_the_proofread_pass(monkeypatch):
    """PRESERVE S1: with plenty of budget left, the proofread still runs as before."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        if prompts[-1].startswith("Redacta"):
            return "texto del borrador"
        return "texto corregido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    # 300s remaining: over the 120s skip threshold (proofread runs) and under the
    # 600s rich threshold (no extra polish pass) — a deterministic middle tier. An
    # exact-600s deadline would make the tier depend on clock granularity.
    deadline = datetime.now(timezone.utc) + timedelta(seconds=300)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto corregido"}]
    # borrado + proofread: ninguna pasada se saltea con budget amplio
    assert len(prompts) == 2
    assert not any("budget" in w for w in result["warnings"])


def test_missing_or_unparseable_deadline_keeps_the_proofread_pass(monkeypatch):
    """PRESERVE S1 backward-compat: no deadline signal (or an unparseable one) means
    no budget skipping; the proofread behaves exactly as before."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        return "texto del borrador" if prompt.startswith("Redacta") else "texto corregido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    # Sin senal de deadline en absoluto (configs que preceden a S1).
    result = cg.content_generator(
        {"spec": {"outline": ["S1"], "title": "t", "audience": "a"}}
    )
    assert result["sections"] == [{"title": "S1", "body": "texto corregido"}]
    assert not any("budget" in w for w in result["warnings"])

    # Deadline ilegible: se trata como senal ausente (honesto, nunca rompe la corrida).
    result = cg.content_generator(
        {"spec": {"outline": ["S2"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": "no-es-una-fecha"}},
    )
    assert result["sections"] == [{"title": "S2", "body": "texto corregido"}]
    assert not any("budget" in w for w in result["warnings"])


# --- S3: draft sanity check (empty/below-minimum is a section error, not success) ---

def test_empty_draft_is_a_section_error_not_a_silent_success(monkeypatch):
    """S3: un draft vacio no cuenta como exito: se registra como error de seccion con
    su detalle (misma forma que los errores de T1/S1 de executor-high-impact). El
    chequeo entra con retry (la spec pide 'con retry'): agota los intentos y reporta."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(EXECUTOR_CONTENT_MIN_SECTION_CHARS=50),
    )
    calls = {"count": 0}

    def call(messages, response_format=None):
        calls["count"] += 1
        return ""

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == []
    assert len(result["errors"]) == 1
    assert "Semana 1" in result["errors"][0]
    assert "contenido insuficiente" in result["errors"][0]
    assert "minimo 50" in result["errors"][0]
    # Con retry: el draft vacio se reintenta hasta agotar EXECUTOR_CONTENT_MAX_ATTEMPTS.
    assert calls["count"] == 3


def test_short_draft_below_minimum_is_a_section_error(monkeypatch):
    """S3: un draft corto (por debajo del minimo configurable) tampoco cuenta como
    exito; el detalle informa caracteres obtenidos y minimo exigido."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_CONTENT_MIN_SECTION_CHARS=100, EXECUTOR_CONTENT_MAX_ATTEMPTS=1
        ),
    )
    calls = {"count": 0}

    def call(messages, response_format=None):
        calls["count"] += 1
        return "corto"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == []
    assert len(result["errors"]) == 1
    assert "contenido insuficiente" in result["errors"][0]
    assert "5 caracteres" in result["errors"][0]
    assert "minimo 100" in result["errors"][0]
    assert calls["count"] == 1


def test_draft_at_the_minimum_is_accepted(monkeypatch):
    """S3 boundary (PRESERVE): un draft exactamente en el minimo si cuenta como exito
    (el chequeo es estricto: solo rechaza por DEBAJO del minimo)."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_CONTENT_MIN_SECTION_CHARS=5, EXECUTOR_PROOFREAD_ENABLED=False
        ),
    )

    def call(messages, response_format=None):
        return "abcde"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "abcde"}]
    assert result["errors"] == []


def test_transient_service_error_still_retries_under_the_sanity_check(monkeypatch):
    """S3 clarification: ServiceUnavailableError conserva su politica transitorio de
    retry; el sanity-check solo rechaza drafts VACIOS/CORTOS que venían como exito."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(EXECUTOR_CONTENT_MIN_SECTION_CHARS=50),
    )
    calls = {"count": 0}
    content = "texto suficientemente largo para superar el minimo configurable"

    def call(messages, response_format=None):
        calls["count"] += 1
        if calls["count"] == 1:
            raise ServiceUnavailableError("El servicio de IA tardó demasiado en responder.")
        return content

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": content}]
    assert result["errors"] == []
    # 2 intentos de borrado (1 transitorio + 1 exitoso) + 1 pasada de proofreading.
    assert calls["count"] == 3


# --- S2: Cyrillic/Greek ranges in the body sanitizer ---

def test_sanitize_strips_cyrillic_and_greek_contamination():
    """S2 (wave-2): _sanitize_body cubre cirílico y griego además del CJK/hangul
    existente; el texto en espanol (con tildes) y el comportamiento CJK quedan intactos."""
    s = cg._sanitize_body
    assert s("pan rallado Привет") == "pan rallado"
    assert s("γειά σου") == ""
    assert s("1包 2Привет 3γειά") == "1 2 3"
    #PRESERVE: espanol con tildes y la extraccion CJK historica no se ven afectados.
    assert s("Receta de aquí, año y ñopo") == "Receta de aquí, año y ñopo"
    assert s("1包 pan rallado\n## Receta") == "1 pan rallado\n## Receta"


# --- S4: outline + spec context in the drafting prompts ---

def test_draft_prompt_carries_full_outline_and_coherence_rules(monkeypatch):
    """S4 (wave-2): las secciones se redactan en paralelo y nunca ven entre si; cada
    prompt lleva el outline completo (todos los titulos) y la regla de coherencia para
    que las secciones no se contradigan. El contexto es estatico por corrida."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    prompts = []

    def capture(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", capture)

    spec = {
        "outline": ["Introduccion", "Recetas", "Anexos"],
        "title": "Recetario",
        "audience": "cocineros",
        "purpose": "vender un producto digital rentable",
    }
    result = cg.content_generator({"spec": spec})

    assert len(result["sections"]) == 3
    # Solo los prompts de borrado llevan outline/contexto (el proofread no los recibe).
    draft_prompts = [p for p in prompts if p.startswith("Redacta")]
    assert len(draft_prompts) == 3
    for prompt in draft_prompts:
        for title in ("Introduccion", "Recetas", "Anexos"):
            assert title in prompt
        assert "outline" in prompt
        assert "coherente" in prompt
        assert "no contradigas" in prompt


def test_draft_prompt_includes_spec_context_and_element_blocks_see_the_outline(monkeypatch):
    """S4: el prompt lleva el contexto del spec relevante (proposito / propuesta de
    valor) y los bloques de formato tambien ven el outline (estatico, sin glossary)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    prompts = []

    def capture(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return "contenido"

    monkeypatch.setattr(cg, "call_executor_model", capture)

    spec = {
        "outline": ["Introduccion", "Recetas"],
        "title": "Curso de guitarra",
        "audience": "principiantes",
        "purpose": "vender un producto digital rentable",
        "value_prop": "lecciones practicas con audio",
        "format_elements": [{"type": "checklists", "topic": "organizacion"}],
    }
    result = cg.content_generator({"spec": spec})

    assert result["errors"] == []
    # Solo los prompts de borrado llevan contexto del spec (el proofread no los recibe).
    draft_prompts = [p for p in prompts if p.startswith("Redacta")]
    for prompt in draft_prompts:
        assert "vender un producto digital rentable" in prompt
        assert "lecciones practicas con audio" in prompt
    element_prompts = [p for p in draft_prompts if "checklists" in p]
    assert element_prompts, prompts
    for prompt in element_prompts:
        assert "Introduccion" in prompt
        assert "Recetas" in prompt


# --- Wave 3 (odd/tasks/executor-quality-wave-3.md, T1): S1-S3 content-quality bundle ---

# --- S1: adaptive proofread tiers (rich polish pass when the budget allows it) ---

def test_rich_budget_runs_an_extra_style_polish_pass(monkeypatch):
    """S1 (wave-3): with remaining budget >= the rich threshold, after the proofread
    returns a body ONE extra style-polish pass runs over it (flow/consistency/clarity,
    recipe ids/structure/facts intact); the polished body is the section body.

    S7 (odd/tasks/executor-quality-stabilization.md, T7) update: the tier is now decided
    by the per-section ALLOCATION (EXECUTOR_PROOFREAD_BUDGET_PER_SECTION), not by the raw
    clock at proofread time; the allocation is pinned >= the rich threshold so the intent
    (rich tier when the budget allows it) is preserved under the deterministic tier."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(EXECUTOR_PROOFREAD_BUDGET_PER_SECTION=3600.0),
    )
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        prompt = prompts[-1]
        if prompt.startswith("Redacta"):
            return "texto del borrador"
        if prompt.startswith("Corregi"):
            return "texto corregido"
        return "texto pulido y fluido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    deadline = datetime.now(timezone.utc) + timedelta(seconds=3600)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto pulido y fluido"}]
    assert result["errors"] == []
    # borrado + proofread + pulido de estilo: tres pasadas con budget rico
    assert len(prompts) == 3
    assert prompts[2].startswith("Pule el estilo")
    assert not any("budget" in w for w in result["warnings"])


def test_rich_polish_failure_keeps_the_proofread_body_and_warns(monkeypatch):
    """S1 (wave-3) best-effort: a failed polish pass keeps the previous (proofread)
    body and merges a warning, like the existing proofread warnings; the run never
    breaks and no content is fabricated.

    S7 (odd/tasks/executor-quality-stabilization.md, T7) update: the rich tier now comes
    from the per-section ALLOCATION, not the raw clock; the allocation is pinned >= the
    rich threshold so the polish pass still runs (and its failure is what this test
    pins) under the deterministic tier."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_CONTENT_MAX_ATTEMPTS=1,
            EXECUTOR_PROOFREAD_BUDGET_PER_SECTION=3600.0,
        ),
    )

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return "texto del borrador"
        if prompt.startswith("Corregi"):
            return "texto corregido"
        raise ValueError("boom del pulido")

    monkeypatch.setattr(cg, "call_executor_model", call)

    deadline = datetime.now(timezone.utc) + timedelta(seconds=3600)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto corregido"}]
    assert result["errors"] == []
    assert any("pulido" in w and "Semana 1" in w for w in result["warnings"])


def test_rich_polish_rejected_when_it_perturbs_recipe_ids(monkeypatch):
    """S1 (wave-3): the polish pass carries the SAME R-NN signature protection as
    proofread: a pass that perturbs recipe ids is rejected and the previous body
    is kept.

    S7 (odd/tasks/executor-quality-stabilization.md, T7) update: the rich tier now comes
    from the per-section ALLOCATION, not the raw clock; the allocation is pinned >= the
    rich threshold so the polish pass actually runs here (its R-NN rejection is the
    intent) under the deterministic tier."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(EXECUTOR_PROOFREAD_BUDGET_PER_SECTION=3600.0),
    )

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return "La receta R-01 queda lista"
        if prompt.startswith("Corregi"):
            return "La receta R-01 queda lista"
        return "La receta R-99 queda lista"

    monkeypatch.setattr(cg, "call_executor_model", call)

    deadline = datetime.now(timezone.utc) + timedelta(seconds=3600)
    result = cg.content_generator(
        {"spec": {"outline": ["Recetas"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"][0]["body"] == "La receta R-01 queda lista"
    assert "R-99" not in result["sections"][0]["body"]


def test_middle_tier_without_deadline_runs_plain_proofread_only(monkeypatch):
    """S1 (wave-3) PRESERVE/middle tier: absent deadline signal -> plain proofread
    only (draft + proofread, two calls); no polish pass ever runs."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        prompt = prompts[-1]
        return "texto del borrador" if prompt.startswith("Redacta") else "texto corregido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto corregido"}]
    assert len(prompts) == 2
    assert not any(p.startswith("Pule") for p in prompts)


def test_budget_between_thresholds_runs_plain_proofread_only(monkeypatch):
    """S1 (wave-3): remaining budget above the low skip threshold but below the rich
    threshold stays in the middle tier: proofread runs, no polish pass."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        prompt = prompts[-1]
        return "texto del borrador" if prompt.startswith("Redacta") else "texto corregido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    # 300s remaining: >= 120 (no skip), < 600 (no rich pass).
    deadline = datetime.now(timezone.utc) + timedelta(seconds=300)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto corregido"}]
    assert len(prompts) == 2
    assert not any("budget" in w for w in result["warnings"])


def test_rich_polish_is_skipped_when_proofread_is_disabled(monkeypatch):
    """S1 (wave-3) boundary: the rich polish pass runs AFTER the existing proofread
    returns a body; with EXECUTOR_PROOFREAD_ENABLED=false there is no proofread
    pass, so no polish pass either (A/B switch keeps halving the calls)."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(EXECUTOR_PROOFREAD_ENABLED=False),
    )
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return "texto del borrador"

    monkeypatch.setattr(cg, "call_executor_model", call)

    deadline = datetime.now(timezone.utc) + timedelta(seconds=3600)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto del borrador"}]
    assert len(prompts) == 1
    assert prompts[0].startswith("Redacta")


# --- S2: running glossary between section waves ---

def test_sections_run_in_waves_and_glossary_feeds_the_next_wave(monkeypatch):
    """S2 (wave-3): sections run in waves of EXECUTOR_GLOSSARY_WAVE_SIZE; within a
    wave they draft in parallel as before; between waves ONE extra LLM call
    (response_format json_object) extracts key facts from the completed sections'
    bodies, and the glossary is injected into the NEXT wave's draft prompts
    alongside the static S4 context. Wave 1 sees only the static context."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_GLOSSARY_WAVE_SIZE=2, EXECUTOR_PROOFREAD_ENABLED=False
        ),
    )
    prompts = []
    formats = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        formats.append(response_format)
        if prompt.startswith("De las siguientes"):
            return (
                '{"ingredientes": ["harina 500 g"], "nombres_propios": ["Chivito"], '
                '"promesas": ["20 recetas"]}'
            )
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    outline = ["S1", "S2", "S3", "S4"]
    result = cg.content_generator(
        {"spec": {"outline": outline, "title": "t", "audience": "a"}}
    )

    assert [s["title"] for s in result["sections"]] == outline
    assert result["errors"] == []
    # 4 drafts + 1 extraction between the two waves, in that order.
    assert len(prompts) == 5
    assert prompts[2].startswith("De las siguientes")
    assert formats[2] == {"type": "json_object"}
    # Wave 2 drafts carry the extracted facts; wave 1 drafts do not.
    for prompt in prompts[3:]:
        assert "harina 500 g" in prompt
        assert "Chivito" in prompt
        assert "20 recetas" in prompt
    for prompt in prompts[:2]:
        assert "harina" not in prompt
        assert "De las siguientes" not in prompt


def test_glossary_extraction_failure_falls_back_to_static_context(monkeypatch):
    """S2 (wave-3) best-effort: an extraction that raises (timeout/outage) never
    breaks the run: the next wave drafts with the static context only, no warning
    required, no section lost."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_GLOSSARY_WAVE_SIZE=2, EXECUTOR_PROOFREAD_ENABLED=False
        ),
    )
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if prompt.startswith("De las siguientes"):
            raise ServiceUnavailableError("El servicio de IA tardó demasiado en responder.")
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    outline = ["S1", "S2", "S3", "S4"]
    result = cg.content_generator(
        {"spec": {"outline": outline, "title": "t", "audience": "a"}}
    )

    assert [s["title"] for s in result["sections"]] == outline
    assert result["errors"] == []
    # The next wave still drafted; no glossary facts leaked into its prompts.
    assert len(prompts) == 5
    assert prompts[2].startswith("De las siguientes")


@pytest.mark.parametrize(
    "payload",
    [
        "no-es-json",
        '["lista", "no-dict"]',
        '{"otro": "clave desconocida"}',
        '{"ingredientes": [], "nombres_propios": [], "promesas": []}',
    ],
)
def test_unusable_glossary_payload_falls_back_to_static_context(monkeypatch, payload):
    """S2 (wave-3): an unusable extraction payload (non-JSON, non-dict, no known
    keys, empty facts) degrades to the static wave-2 S4 context; the run completes
    and the next wave still drafts."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_GLOSSARY_WAVE_SIZE=2, EXECUTOR_PROOFREAD_ENABLED=False
        ),
    )
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if prompt.startswith("De las siguientes"):
            return payload
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["S1", "S2", "S3", "S4"], "title": "t", "audience": "a"}}
    )

    assert [s["title"] for s in result["sections"]] == ["S1", "S2", "S3", "S4"]
    assert result["errors"] == []
    assert len(prompts) == 5


def test_single_wave_outline_performs_no_extraction(monkeypatch):
    """S2 (wave-3): an outline that fits in one wave (or exactly fills it) performs
    no glossary extraction at all."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_GLOSSARY_WAVE_SIZE=4, EXECUTOR_PROOFREAD_ENABLED=False
        ),
    )

    for outline in (["S1", "S2", "S3"], ["S1", "S2", "S3", "S4"]):
        prompts = []

        def call(messages, response_format=None):
            prompts.append(messages[0]["content"])
            return "texto de la seccion"

        monkeypatch.setattr(cg, "call_executor_model", call)

        result = cg.content_generator(
            {"spec": {"outline": outline, "title": "t", "audience": "a"}}
        )

        assert [s["title"] for s in result["sections"]] == outline
        assert len(prompts) == len(outline)
        assert not any(p.startswith("De las siguientes") for p in prompts)


def test_wave_chunking_extracts_between_every_wave(monkeypatch):
    """S2 (wave-3) chunking: 5 sections with wave size 2 -> 3 waves (2+2+1) and
    exactly TWO between-wave extractions; every section still lands, in order."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_GLOSSARY_WAVE_SIZE=2, EXECUTOR_PROOFREAD_ENABLED=False
        ),
    )
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if prompt.startswith("De las siguientes"):
            return '{"ingredientes": ["azucar 100 g"], "nombres_propios": [], "promesas": []}'
        return "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    outline = ["S1", "S2", "S3", "S4", "S5"]
    result = cg.content_generator(
        {"spec": {"outline": outline, "title": "t", "audience": "a"}}
    )

    assert [s["title"] for s in result["sections"]] == outline
    assert result["errors"] == []
    extraction_prompts = [p for p in prompts if p.startswith("De las siguientes")]
    assert len(extraction_prompts) == 2


def test_lifecycle_stop_inside_a_wave_does_not_resurrect_items(monkeypatch):
    """S2 (wave-3) PRESERVE T2/S2: the lifecycle check still runs before EACH item
    of every wave; a stop inside a wave skips the remaining items of that wave and
    of later waves (no LLM call, no section, no error)."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_GLOSSARY_WAVE_SIZE=2, EXECUTOR_PROOFREAD_ENABLED=False
        ),
    )
    checks = {"count": 0}

    def fake_call(messages, response_format=None):
        return "texto de la seccion"

    def lifecycle_check():
        checks["count"] += 1
        return "cancelled" if checks["count"] > 1 else None

    monkeypatch.setattr(cg, "call_executor_model", fake_call)

    result = cg.content_generator(
        {
            "spec": {
                "outline": ["S1", "S2", "S3", "S4"],
                "title": "t",
                "audience": "a",
            }
        },
        config={"configurable": {"lifecycle_check": lifecycle_check}},
    )

    # Only the first section's boundary proceeded before the stop; the rest of
    # wave 1 and all of wave 2 were never started.
    assert [s["title"] for s in result["sections"]] == ["S1"]
    assert result["errors"] == []


def test_format_elements_join_the_wave_sequence(monkeypatch):
    """S2 (wave-3): planned format elements participate in the same wave sequence
    (outline first, then elements); with wave size 2 and 2 sections + 1 element the
    element is drafted in wave 2, after the between-wave extraction, and renders
    as a content block after the sections (order preserved)."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_GLOSSARY_WAVE_SIZE=2, EXECUTOR_PROOFREAD_ENABLED=False
        ),
    )
    prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if prompt.startswith("De las siguientes"):
            return '{"ingredientes": [], "nombres_propios": [], "promesas": []}'
        return "contenido del bloque" if "checklists" in prompt else "texto de la seccion"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator({
        "spec": {
            "outline": ["Introduccion", "Recetas"],
            "title": "Curso de guitarra",
            "audience": "principiantes",
            "format_elements": [{"type": "checklists", "topic": "organizacion"}],
        }
    })

    assert [s["title"] for s in result["sections"]] == [
        "Introduccion",
        "Recetas",
        "checklists: organizacion",
    ]
    assert result["errors"] == []
    # The element drafts after the extraction (wave 2) and sees the static context.
    element_prompts = [p for p in prompts if p.startswith("Redacta") and "checklists" in p]
    assert element_prompts
    assert prompts.index(element_prompts[0]) > prompts.index(
        next(p for p in prompts if p.startswith("De las siguientes"))
    )


# --- S3: structured output per section ({"body": "..."} via json_object) ---

def test_structured_draft_requests_json_and_parses_the_body(monkeypatch):
    """S3 (wave-3): with the flag on, the draft call requests response_format
    json_object and the model must return {"body": "..."}; the validated body
    flows through the existing sanitize/proofread path unchanged."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(EXECUTOR_SECTION_STRUCTURED_OUTPUT=True),
    )
    calls = []

    def call(messages, response_format=None):
        calls.append((messages[0]["content"], response_format))
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return json.dumps({"body": "cuerpo estructurado de la seccion"})
        return "cuerpo pulido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "cuerpo pulido"}]
    assert result["errors"] == []
    # El draft pide json_object; el proofread (texto plano) no.
    assert calls[0][1] == {"type": "json_object"}
    assert calls[1][1] is None


@pytest.mark.parametrize(
    "malformed",
    [
        "no-es-json",          # payload ilegible como JSON
        '["lista", "no-dict"]',  # JSON valido pero no es un objeto
        '{"body": 42}',          # body no-string
        '{"body": ""}',          # body vacio
        '{"body": "   "}',       # body solo blancos
        '{}',                    # sin campo body
    ],
)
def test_structured_malformed_payload_is_retried_as_transient(monkeypatch, malformed):
    """S3 (wave-3): a malformed structured payload is treated as transient and
    retried (same backoff policy as ServiceUnavailableError); while it keeps being
    malformed the attempts are consumed."""
    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings(
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=True
    ))
    calls = {"count": 0}

    def call(messages, response_format=None):
        calls["count"] += 1
        return malformed

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == []
    assert len(result["errors"]) == 1
    assert "Semana 1" in result["errors"][0]
    # Con retry: el payload malformed se reintenta hasta agotar los intentos.
    assert calls["count"] == 3


def test_structured_malformed_then_valid_payload_recovers(monkeypatch):
    """S3 (wave-3): a malformed payload followed by a valid one recovers: the
    section succeeds with the validated body (retry works like other transients)."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(EXECUTOR_SECTION_STRUCTURED_OUTPUT=True),
    )
    calls = {"count": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            calls["count"] += 1
            if calls["count"] == 1:
                return "no-es-json"
            return json.dumps({"body": "cuerpo recuperado de la seccion"})
        return "cuerpo pulido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "cuerpo pulido"}]
    assert result["errors"] == []
    assert calls["count"] == 2


def test_structured_exhaustion_reports_section_error_with_detail(monkeypatch):
    """S3 (wave-3): when every attempt returns a malformed payload, the section
    fails with its detail (same reporting shape as the wave-2 _InsufficientContent
    error: 'no se pudo redactar la seccion <titulo>: <detalle>'), never silently."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_SECTION_STRUCTURED_OUTPUT=True, EXECUTOR_CONTENT_MAX_ATTEMPTS=2
        ),
    )

    def call(messages, response_format=None):
        return '{"body": ""}'

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == []
    assert len(result["errors"]) == 1
    assert result["errors"][0].startswith("no se pudo redactar la seccion 'Semana 1'")
    assert "body" in result["errors"][0]


def test_structured_body_below_minimum_still_fails_the_sanity_check(monkeypatch):
    """S3 (wave-3) interop with wave-2 S3: the VALIDATED body still goes through
    the min-chars sanity check; a short valid body is a section error with its
    detail (contenido insuficiente), not a silent success."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(
            EXECUTOR_SECTION_STRUCTURED_OUTPUT=True,
            EXECUTOR_CONTENT_MIN_SECTION_CHARS=50,
            EXECUTOR_CONTENT_MAX_ATTEMPTS=1,
        ),
    )

    def call(messages, response_format=None):
        return json.dumps({"body": "corto"})

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == []
    assert len(result["errors"]) == 1
    assert "contenido insuficiente" in result["errors"][0]
    assert "minimo 50" in result["errors"][0]


def test_structured_flag_off_pins_the_plain_text_path(monkeypatch):
    """S3 (wave-3) PRESERVE: with the flag off the draft keeps today's plain-text
    path — no response_format is requested and the plain string IS the body."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _resilience_settings(EXECUTOR_SECTION_STRUCTURED_OUTPUT=False),
    )
    calls = []

    def call(messages, response_format=None):
        calls.append((messages[0]["content"], response_format))
        prompt = messages[0]["content"]
        return "texto del borrador" if prompt.startswith("Redacta") else "texto corregido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto corregido"}]
    assert result["errors"] == []
    # Ninguna llamada pide response_format en la ruta plana.
    assert all(fmt is None for _prompt, fmt in calls)





def test_malformed_payload_retry_appends_shape_reminder(monkeypatch):
    """E2E run 13 (job 696389dc, odd/tasks/executor-e2e-hardening.md S2): three
    sections returned valid JSON without the 'body' key and retry_with_backoff
    re-sent the identical prompt, missing the shape 3x. After the first failed
    attempt the retry must carry an explicit shape reminder so the model can
    correct the envelope; the first attempt must not carry it."""
    prompts = []

    def wrong_then_right(messages, response_format=None):
        prompts.append(messages[-1]["content"])
        if len(prompts) == 1:
            return json.dumps({"contenido": "texto sin la clave body"}, ensure_ascii=False)
        return json.dumps(
            {"body": "Cuerpo valido de la seccion con suficientemente largo. " * 8},
            ensure_ascii=False,
        )

    monkeypatch.setattr(cg, "get_settings", lambda: _resilience_settings())
    monkeypatch.setattr(cg, "call_executor_model", wrong_then_right)

    spec = {"first_version": "Recetario: 25 recetas", "outline": ["Seccion"]}
    ok, chapter, value, warning = cg._draft_with_retry(
        spec, "Seccion", _resilience_settings(), structured=True,
    )

    assert ok is True
    assert value.startswith("Cuerpo valido")
    # S6: un body sobre el umbral no produce warning de densidad (capa inerte).
    assert warning is None
    assert len(prompts) == 2
    assert "Recordatorio de formato" not in prompts[0]
    assert "Recordatorio de formato" in prompts[1]
    assert '"body"' in prompts[1]
