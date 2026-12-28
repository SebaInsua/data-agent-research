"""S6 (odd/tasks/executor-quality-stabilization.md, T6): densidad minima por tipo.

Evidence: run 15 vs 16 — secciones comparables de 8873 vs 7280 chars y una seccion de
800 chars contaba como exito con el minimo global de 200. El umbral ahora es POR TIPO:
capitulo de recetas (declara headers de receta, via _recipe_header_ids) >= 3000 chars;
seccion de apoyo (sin headers: intro, listas, guias, portada, elementos de formato)
>= 1500 chars. Bajo umbral = _InsufficientContentError (mecanismo reintentable existente,
reusado) con hint correctivo de densidad en el reintento; el mismo budget de
attempts/backoff. Si tras los intentos sigue flaca: la ruta de hoy — la seccion NO se
pierde: sobrevive con su contenido + warning honesto. El flag global
EXECUTOR_CONTENT_MIN_SECTION_CHARS (default 200) queda como chequeo base inmutable.

Los thresholds por tipo se leen con getattr(settings, ..., default en codigo) para no
pisar config.py: si el atributo falta, aplican los defaults del spec (3000/1500).

Fakes discriminan por el prompt (prefijo 'Redacta') y devuelven bodies de longitud
exacta; proofread apagado en la mayoria de los tests para que los conteos de llamadas
sean exactos.
"""

import json
from types import SimpleNamespace

from app.nodes.executor import content_generator as cg

_FILLER = (
    "Se cocina a fuego medio y se remueve hasta que espese; el tiempo total de "
    "preparacion ronda los cuarenta minutos y el rendimiento es de cuatro porciones "
    "generosas. "
)


def _density_settings(**overrides):
    """Deterministic settings for the density tests.

    El flag global se fija en 200 (su default historico): los bodies de estos tests
    (1200+) lo superan, asi que todo rechazo que se observa proviene del chequeo POR
    TIPO (la capa que agrega S6), no del chequeo base. Proofread apagado por default
    para conteos de llamadas exactos; tests especificos lo opt-in.
    """
    base = dict(
        EXECUTOR_CONTENT_CONCURRENCY=2,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=False,
        EXECUTOR_CONTENT_MIN_SECTION_CHARS=200,
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=3000,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=1500,
        EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS=600.0,
        EXECUTOR_GLOSSARY_WAVE_SIZE=4,
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _body_of_length(n, header=False):
    """Body de exactamente n caracteres, sin bordes con espacios blancos.

    Con header=True declara un header de receta '## R-01.' -> clasificacion
    'capitulo de recetas'; sin header -> 'seccion de apoyo'. El relleno no crea
    tokens R-NN sueltos ni palabras duplicadas adyacentes (el sanitize es identidad
    sobre estos bodies).
    """
    head = "## R-01. Guiso de la casa\n\n" if header else ""
    text = head
    while len(text) < n:
        text += _FILLER
    text = text[:n].rstrip()
    while len(text) < n:
        text += "s"
    assert len(text) == n
    return text


def _support_body_with_inline_token(n):
    """Body de apoyo de exactamente n caracteres que menciona 'R-01' en el texto
    pero NO declara headers de receta (clasificacion: apoyo)."""
    text = "la receta R-01 "
    while len(text) < n:
        text += _FILLER
    text = text[:n].rstrip()
    while len(text) < n:
        text += "s"
    assert len(text) == n
    return text


# --- caso 1: capitulo de recetas flaco -> _InsufficientContentError -> reintento con hint ---

def test_recipe_chapter_below_threshold_is_insufficient_and_retried_with_hint(monkeypatch):
    """S6: un capitulo de recetas (declara headers) de 2500 chars (< 3000) NO cuenta
    como exito: el draft lanza _InsufficientContentError (mecanismo reintentable
    reusado) y el reintento lleva el hint correctivo de densidad; con un body que
    supera el umbral la seccion recupera (mismo budget de attempts/backoff)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _density_settings())
    prompts = []
    calls = {"count": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if prompt.startswith("Redacta"):
            calls["count"] += 1
            return _body_of_length(2500 if calls["count"] == 1 else 3200, header=True)
        return "texto pulido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Recetas"], "title": "Recetario", "audience": "a"}}
    )

    assert result["errors"] == []
    assert result["warnings"] == []
    assert len(result["sections"]) == 1
    # El body recuperado es el del segundo intento (>= umbral), intacto.
    assert result["sections"][0]["body"] == _body_of_length(3200, header=True)
    # Reintento: dos drafts; el primero NO lleva hint, el segundo si.
    draft_prompts = [p for p in prompts if p.startswith("Redacta")]
    assert len(draft_prompts) == 2
    assert "Hint correctivo de densidad" not in draft_prompts[0]
    assert "Hint correctivo de densidad" in draft_prompts[1]
    assert "3000" in draft_prompts[1]


def test_density_error_reuses_the_insufficient_content_mechanism():
    """S6: el error de densidad ES un _InsufficientContentError (subclase): el
    mecanismo reintentable existente lo atrapa sin tocar la tupla de transitorios."""
    assert issubclass(cg._DensityInsufficientError, cg._InsufficientContentError)


# --- caso 2: capitulo de recetas que supera el umbral pasa (frontera exacta) ---

def test_recipe_chapter_at_or_above_threshold_passes(monkeypatch):
    """S6: un capitulo de recetas de 3200 chars pasa con un solo draft; la frontera
    exacta (3000 = minimo) tambien pasa (solo se rechaza POR DEBAJO del umbral)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _density_settings())
    calls = {"count": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        calls["count"] += 1
        if prompt.startswith("Redacta la seccion 'Cap exacta'"):
            return _body_of_length(3000, header=True)
        return _body_of_length(3200, header=True)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Cap exacta", "Cap holgado"], "title": "Recetario", "audience": "a"}}
    )

    assert result["errors"] == []
    assert result["warnings"] == []
    assert [s["title"] for s in result["sections"]] == ["Cap exacta", "Cap holgado"]
    # Sin reintentos ni hints: dos drafts, uno por seccion.
    assert calls["count"] == 2


# --- caso 3: seccion de apoyo flaca (1200 < 1500) -> insuficiente, reintento con hint ---

def test_support_section_below_threshold_is_insufficient_and_retried_with_hint(monkeypatch):
    """S6: una seccion de apoyo (sin headers de receta) de 1200 chars (< 1500) es
    insuficiente y se reintenta con el hint correctivo de densidad (umbral 1500)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _density_settings())
    prompts = []
    calls = {"count": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if prompt.startswith("Redacta"):
            calls["count"] += 1
            return _body_of_length(1200 if calls["count"] == 1 else 1800)
        return "texto pulido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Introduccion"], "title": "Guia", "audience": "a"}}
    )

    assert result["errors"] == []
    assert result["warnings"] == []
    assert result["sections"][0]["body"] == _body_of_length(1800)
    draft_prompts = [p for p in prompts if p.startswith("Redacta")]
    assert len(draft_prompts) == 2
    assert "Hint correctivo de densidad" not in draft_prompts[0]
    assert "Hint correctivo de densidad" in draft_prompts[1]
    assert "1500" in draft_prompts[1]


# --- caso 4: seccion de apoyo que supera el umbral pasa ---

def test_support_section_at_or_above_threshold_passes(monkeypatch):
    """S6: una seccion de apoyo de 1800 chars pasa con un solo draft, sin hint."""
    monkeypatch.setattr(cg, "get_settings", lambda: _density_settings())
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return _body_of_length(1800)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Introduccion"], "title": "Guia", "audience": "a"}}
    )

    assert result["errors"] == []
    assert result["warnings"] == []
    assert result["sections"][0]["body"] == _body_of_length(1800)
    assert len([p for p in prompts if p.startswith("Redacta")]) == 1


# --- caso 5: clasificacion por headers de receta, no por tokens R-NN ---

def test_sections_are_classified_by_recipe_headers(monkeypatch):
    """S6: la clasificacion reusá _recipe_header_ids: una seccion que menciona R-01
    en el texto pero NO declara headers es apoyo (pasa con 1600 >= 1500); una de la
    misma longitud con header es capitulo de recetas (2500 < 3000 -> insuficiente).
    Con attempts=1 la flaca sobrevive con su warning (ruta de hoy), sin perderse."""
    monkeypatch.setattr(
        cg, "get_settings", lambda: _density_settings(EXECUTOR_CONTENT_MAX_ATTEMPTS=1)
    )

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta la seccion 'Guia'"):
            # 1600 chars que mencionan R-01 en el texto pero SIN headers de receta.
            return _support_body_with_inline_token(1600)
        return _body_of_length(2500, header=True)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Guia", "Recetas"], "title": "Guia y recetario", "audience": "a"}}
    )

    # La guia (apoyo, 1600 >= 1500) pasa intacta, sin warning de densidad.
    guia = result["sections"][0]
    assert guia["title"] == "Guia"
    assert len(guia["body"]) == 1600
    # Las recetas (capitulo, 2500 < 3000) agotan su unico intento y SOBREVIVEN con
    # su contenido + warning honesto (la ruta de hoy: nunca perder la seccion).
    recetario = result["sections"][1]
    assert recetario["title"] == "Recetas"
    assert recetario["body"] == _body_of_length(2500, header=True)
    assert result["errors"] == []
    assert any(
        "densidad" in w and "Recetas" in w and "minimo 3000" in w
        for w in result["warnings"]
    )
    assert not any("Guia" in w and "densidad" in w for w in result["warnings"])


# --- caso 6: tras agotar attempts, la seccion sobrevive con su contenido ---

def test_density_exhaustion_keeps_the_section_with_an_honest_warning(monkeypatch):
    """S6: si tras todos los intentos el capitulo sigue flaco, la ruta de hoy se
    respeta: la seccion NO se pierde — sobrevive con su contenido y un warning
    honesto con el detalle (caracteres obtenidos y umbral del tipo)."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _density_settings(EXECUTOR_CONTENT_MAX_ATTEMPTS=2),
    )
    calls = {"count": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            calls["count"] += 1
            return _body_of_length(2500, header=True)
        return "texto pulido"

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Recetas"], "title": "Recetario", "audience": "a"}}
    )

    # La seccion sobrevive con su contenido flaco (nunca se pierde).
    assert result["sections"] == [{"title": "Recetas", "body": _body_of_length(2500, header=True)}]
    assert result["errors"] == []
    # Mismo budget de attempts: 2 drafts.
    assert calls["count"] == 2
    # Warning honesto con el detalle de densidad.
    assert len(result["warnings"]) == 1
    warning = result["warnings"][0]
    assert "densidad" in warning
    assert "Recetas" in warning
    assert "2500 caracteres" in warning
    assert "minimo 3000" in warning


# --- caso 7 (pin, risk item 3): bodies que superan umbrales salen byte-identicos ---

def test_bodies_above_threshold_exit_byte_identical(monkeypatch):
    """S6 pin (risk item 3): content_generator es el corazon de todas las corridas.
    Un body que supera el umbral del tipo NO toca ninguna capa nueva: sin calls extra,
    sin warnings, y el payload es exactamente la forma pre-S6 (secciones sanear/
    proofreadeadas como siempre, errors y warnings vacios)."""
    monkeypatch.setattr(
        cg, "get_settings", lambda: _density_settings(EXECUTOR_PROOFREAD_ENABLED=True)
    )
    body = _body_of_length(3200, header=True)
    prompts = []

    def call(messages, response_format=None):
        prompts.append(messages[0]["content"])
        # Draft y proofread devuelven el mismo body: la pasada existe pero no altera.
        return body

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Recetas"], "title": "Recetario", "audience": "a"}}
    )

    # Payload exactamente la forma pre-S6: byte-identico al body sanear/proofreadeado.
    assert result == {
        "sections": [{"title": "Recetas", "body": body}],
        "errors": [],
        "warnings": [],
    }
    # Sin calls de densidad: solo draft + proofread (dos pasadas, ni una mas).
    assert len(prompts) == 2
    assert not any("Hint correctivo de densidad" in p for p in prompts)

    # Mismo pin con proofread apagado: una pasada, body identico.
    monkeypatch.setattr(
        cg, "get_settings", lambda: _density_settings(EXECUTOR_PROOFREAD_ENABLED=False)
    )
    prompts.clear()

    def call_plain(messages, response_format=None):
        prompts.append(messages[0]["content"])
        return body

    monkeypatch.setattr(cg, "call_executor_model", call_plain)

    result = cg.content_generator(
        {"spec": {"outline": ["Recetas"], "title": "Recetario", "audience": "a"}}
    )

    assert result == {
        "sections": [{"title": "Recetas", "body": body}],
        "errors": [],
        "warnings": [],
    }
    assert len(prompts) == 1


# --- configurabilidad: defaults del spec activos cuando el settings no trae los campos ---

def test_per_type_thresholds_default_to_spec_when_fields_absent(monkeypatch):
    """S6 configurabilidad: los umbrales se leen con getattr(settings, ..., default en
    codigo) para no pisar config.py. Un settings sin los campos nuevos (como los
    doubles existentes) aplica los defaults del spec: apoyo 1200 < 1500 es insuficiente."""
    settings = SimpleNamespace(
        EXECUTOR_CONTENT_CONCURRENCY=2,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=1,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=False,
        EXECUTOR_CONTENT_MIN_SECTION_CHARS=200,
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
    )
    assert not hasattr(settings, "EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS")
    assert not hasattr(settings, "EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS")
    monkeypatch.setattr(cg, "get_settings", lambda: settings)

    def call(messages, response_format=None):
        return _body_of_length(1200)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Introduccion"], "title": "Guia", "audience": "a"}}
    )

    # La seccion sobrevive (ruta de hoy) con el warning del default 1500 del spec.
    assert result["sections"] == [{"title": "Introduccion", "body": _body_of_length(1200)}]
    assert result["errors"] == []
    assert any(
        "densidad" in w and "minimo 1500" in w for w in result["warnings"]
    )


# --- el flag global sigue como chequeo base (PRESERVE de la capa de 200) ---

def test_global_minimum_still_applies_below_the_type_thresholds(monkeypatch):
    """S6 PRESERVE: el chequeo global EXECUTOR_CONTENT_MIN_SECTION_CHARS sigue en su
    ruta historica — un body por debajo del minimo global es error de seccion con su
    detalle (contenido insuficiente), no el warning de densidad."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _density_settings(
            EXECUTOR_CONTENT_MIN_SECTION_CHARS=5000, EXECUTOR_CONTENT_MAX_ATTEMPTS=1
        ),
    )

    def call(messages, response_format=None):
        return _body_of_length(1200)

    monkeypatch.setattr(cg, "call_executor_model", call)

    result = cg.content_generator(
        {"spec": {"outline": ["Introduccion"], "title": "Guia", "audience": "a"}}
    )

    # Ruta historica del minimo global: seccion error con detalle, no supervivencia.
    assert result["sections"] == []
    assert len(result["errors"]) == 1
    assert "contenido insuficiente" in result["errors"][0]
    assert "minimo 5000" in result["errors"][0]
    assert result["warnings"] == []