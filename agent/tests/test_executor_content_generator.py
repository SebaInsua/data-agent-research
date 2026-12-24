import threading
import time
from types import SimpleNamespace

from app.core.exceptions import ServiceUnavailableError
from app.nodes.executor import content_generator as cg


def _resilience_settings(**overrides):
    """Deterministic settings for retry-focused tests (fast backoff, bounded attempts)."""
    base = dict(
        EXECUTOR_CONTENT_CONCURRENCY=2,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=True,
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
    """A+B: las secciones se redactan en paralelo (no en serie) preservando el orden del outline."""
    lock = threading.Lock()
    inflight = {"current": 0, "max": 0}

    def fake_call(messages, response_format=None):
        with lock:
            inflight["current"] += 1
            inflight["max"] = max(inflight["max"], inflight["current"])
        time.sleep(0.05)
        with lock:
            inflight["current"] -= 1
        return "texto de la seccion"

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