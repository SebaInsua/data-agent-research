"""S7 (odd/tasks/executor-quality-stabilization.md, T7): budget de proofread por asignacion.

Evidence: run 16 — el tier proofread dependia del `remaining` bruto al momento de cada
seccion (distinto cada corrida); la ultima seccion quedo en ~95s restantes y salteo el
proofread («el budget de tiempo restante (~95s) no alcanza»). El tier salia del azar del
reloj.

Mecanismo (S7): cada seccion tiene una asignacion deterministica
(EXECUTOR_PROOFREAD_BUDGET_PER_SECTION, default 240s en config.py) capped por el
remaining real cuando el deadline es mas corto (el reloj es el piso, la asignacion el
techo). La decision de tier (skip / basico / rich) sale de ESA asignacion, no del reloj
al momento de la seccion:

- asignacion >= EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS -> proofread + pulido;
- entre el umbral basico (EXECUTOR_PROOFREAD_MIN_REMAINING_SECONDS) y el rico -> proofread;
- por debajo del basico -> skip honesto con el warning de hoy (se conserva el borrador);
  el numero del warning es el budget vinculante (min entre asignacion y remaining).

Fakes discriminan por prefijo de prompt (patron wave-3 de los tests de proofread):
'Redacta' (draft), 'Corregi' (proofread), 'Pule el estilo' (polish), 'De las siguientes'
(glossary entre oleadas). Los settings son un doble propio (no chocan con los del gate
S2 ni con los de densidad S6: los minimos de caracteres van en 1 para que la intencion
de estos tests sea el budget, no la densidad).
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.nodes.executor import content_generator as cg

_BASE_NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


def _budget_settings(**overrides):
    """Deterministic settings for the budget tests.

    EXECUTOR_PROOFREAD_BUDGET_PER_SECTION default 240.0 (el default del spec, mirado en
    config.py); cada test lo sobreescribe cuando necesita otra asignacion. Concurrency 1
    para que el orden de las secciones sea determinista bajo el reloj falso. Los minimos
    de caracteres en 1: la intencion de este archivo es el tier de budget, no la densidad
    (S6) ni el sanity del draft (wave-2 S3).
    """
    base = dict(
        EXECUTOR_CONTENT_CONCURRENCY=1,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=True,
        EXECUTOR_PROOFREAD_MIN_REMAINING_SECONDS=120.0,
        EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS=600.0,
        EXECUTOR_PROOFREAD_BUDGET_PER_SECTION=240.0,
        EXECUTOR_CONTENT_MIN_SECTION_CHARS=1,
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=1,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=1,
        EXECUTOR_GLOSSARY_WAVE_SIZE=4,
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


class _FakeDatetime(datetime):
    """Reloj controlable para cg.datetime.now(): la caja avanza en cada draft.

    Subclase del datetime real para que los isinstance de _parse_deadline_at sigan
    válidos; el deadline de los tests se construye con esta misma clase.
    """

    box = {"now": _BASE_NOW}

    @classmethod
    def now(cls, tz=None):
        return cls.box["now"]


def _make_deadline(remaining_seconds):
    """Deadline como instancia de _FakeDatetime a `remaining_seconds` del reloj actual."""
    target = _BASE_NOW + timedelta(seconds=remaining_seconds)
    return _FakeDatetime(
        target.year, target.month, target.day, target.hour,
        target.minute, target.second, target.microsecond, tzinfo=target.tzinfo,
    )


def _tiered_fake(prompts, clock=None, consumed_seconds=0):
    """Fake por prefijo: draft/proofread/polish/glossary. Cada draft avanza el reloj
    falso `consumed_seconds` (cuando se pasa una caja), simulando el paso del tiempo
    entre secciones como en una corrida real."""

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if prompt.startswith("Redacta"):
            if clock is not None and consumed_seconds:
                clock["now"] = clock["now"] + timedelta(seconds=consumed_seconds)
            return "texto del borrador"
        if prompt.startswith("Corregi"):
            return "texto corregido"
        if prompt.startswith("Pule el estilo"):
            return "texto pulido y fluido"
        if prompt.startswith("De las siguientes"):
            return '{"ingredientes": [], "nombres_propios": [], "promesas": []}'
        raise AssertionError(f"prompt inesperado en el test de budget: {prompt[:60]!r}")

    return call


def _count(prompts, prefix):
    return sum(1 for p in prompts if p.startswith(prefix))


# --- (a) determinismo bajo reloj que se agota: TODAS las secciones, mismo tier ---

def test_depleting_clock_gives_every_section_the_same_deterministic_tier(monkeypatch):
    """S7 (caso a): con 14 secciones (la forma del run 16) y reloj que se agota 200s
    por draft, el tier ya NO depende del minuto de llegada de cada seccion: la asignacion
    (240s) capéa por debajo del umbral rico, asi que TODAS salen con el tier basico
    deterministico (draft + proofread, cero pulido). Hoy el tier leia el remaining bruto
    (>= 800s en cada seccion) y las 14 salian en tier RICO: el cambio lo mueve."""
    monkeypatch.setattr(cg, "get_settings", lambda: _budget_settings(
        EXECUTOR_GLOSSARY_WAVE_SIZE=14,
    ))
    monkeypatch.setattr(cg, "datetime", _FakeDatetime)
    _FakeDatetime.box = {"now": _BASE_NOW}
    prompts = []
    monkeypatch.setattr(
        cg, "call_executor_model",
        _tiered_fake(prompts, clock=_FakeDatetime.box, consumed_seconds=200),
    )

    deadline = _make_deadline(3600)
    outline = [f"capitulo {i}" for i in range(1, 15)]
    result = cg.content_generator(
        {"spec": {"outline": outline, "title": "Recetario", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["errors"] == []
    assert len(result["sections"]) == 14
    # Tier uniforme basico: proofread en todas, pulido en NINGUNA (la asignacion es el
    # techo: 240 < 600 rico, aunque el reloj tenga 3600s iniciales).
    assert all(s["body"] == "texto corregido" for s in result["sections"])
    assert _count(prompts, "Redacta") == 14
    assert _count(prompts, "Corregi") == 14
    assert _count(prompts, "Pule") == 0
    assert result["warnings"] == []


# --- (a/bis) asignacion que alcanza el umbral rico: rich deterministico en TODAS ---

def test_allocation_at_or_above_rich_threshold_gives_rich_tier_to_every_section(monkeypatch):
    """S7 (caso a, pin de preservacion del camino rico): con remaining abundante y una
    asignacion >= umbral rico, TODAS las secciones salen draft + proofread + pulido,
    identico al comportamiento rico de hoy (el risk item pide pinpear que el camino con
    remaining abundante no cambia cuando la asignacion lo permite)."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _budget_settings(EXECUTOR_PROOFREAD_BUDGET_PER_SECTION=1200.0),
    )
    prompts = []
    monkeypatch.setattr(cg, "call_executor_model", _tiered_fake(prompts))

    deadline = datetime.now(timezone.utc) + timedelta(seconds=3600)
    outline = ["Introduccion", "Recetas A", "Recetas B"]
    result = cg.content_generator(
        {"spec": {"outline": outline, "title": "Recetario", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["errors"] == []
    assert len(result["sections"]) == 3
    assert all(s["body"] == "texto pulido y fluido" for s in result["sections"])
    assert _count(prompts, "Redacta") == 3
    assert _count(prompts, "Corregi") == 3
    assert _count(prompts, "Pule") == 3
    assert result["warnings"] == []


# --- (b) la asignación es el techo: remaining abundante NO eleva el tier ---

def test_generous_remaining_does_not_raise_the_tier_above_the_allocation(monkeypatch):
    """S7: con remaining 3600s y asignacion 240s, el tier sale de la asignacion (basico):
    cero pasadas de pulido aunque el reloj tenga margen de sobra. Hoy el remaining bruto
    (>= 600) disparaba el tier rico en cada seccion — el clock-dejado de morir."""
    monkeypatch.setattr(cg, "get_settings", lambda: _budget_settings())
    prompts = []
    monkeypatch.setattr(cg, "call_executor_model", _tiered_fake(prompts))

    deadline = datetime.now(timezone.utc) + timedelta(seconds=3600)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1", "Semana 2"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [
        {"title": "Semana 1", "body": "texto corregido"},
        {"title": "Semana 2", "body": "texto corregido"},
    ]
    assert _count(prompts, "Pule") == 0
    assert result["warnings"] == []


# --- (b) remaining real menor que la asignación: tier por el mínimo ---

def test_allocation_below_basic_threshold_skips_honestly_even_with_clock_margin(monkeypatch):
    """S7 (caso b): la asignacion real es el minimo entre asignacion y remaining; cuando
    ese minimo no alcanza ni para el tier basico, el skip es honesto con el warning de
    hoy. Aqui la asignacion (100s) esta bajo el umbral basico (120s) aunque el reloj
    tenga 300s: skip con borrador conservado. Hoy el remaining bruto (300 >= 120) hacia
    correr el proofread: el cambio lo mueve."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _budget_settings(EXECUTOR_PROOFREAD_BUDGET_PER_SECTION=100.0),
    )
    prompts = []
    monkeypatch.setattr(cg, "call_executor_model", _tiered_fake(prompts))

    deadline = datetime.now(timezone.utc) + timedelta(seconds=300)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto del borrador"}]
    assert result["errors"] == []
    # Solo el borrado: el proofread se salteo por la asignacion minima (100 < 120).
    assert len(prompts) == 1
    assert prompts[0].startswith("Redacta")
    assert any(
        "proofread" in w and "Semana 1" in w and "borrador" in w
        for w in result["warnings"]
    )


# --- (b/d) el reloj sigue siendo el piso: skip honesto con el texto de hoy ---

def test_clock_short_skip_keeps_the_today_warning_text_verbatim(monkeypatch):
    """S7 (casos b+d): cuando el remaining real (95s, la evidencia del run 16) es menor
    que la asignacion (240s), el tier sale del minimo (95 < 120 basico) y el skip es
    honesto: borrador conservado y el warning de hoy con su texto exacto, cuyo numero es
    el budget vinculante (~95s = el reloj, que es el piso)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _budget_settings())
    prompts = []
    monkeypatch.setattr(cg, "call_executor_model", _tiered_fake(prompts))

    # 95.5s para que int(remaining) trunque a 95 (el warning de hoy trunca).
    deadline = datetime.now(timezone.utc) + timedelta(seconds=95.5)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto del borrador"}]
    assert result["errors"] == []
    assert len(prompts) == 1
    assert prompts[0].startswith("Redacta")
    # Texto/mecanismo del warning de hoy, verbatim (numero = budget vinculante).
    assert any(
        w == (
            "el budget de tiempo restante (~95s) no alcanza para el proofread de la "
            "seccion 'Semana 1'; se conservo el borrador"
        )
        for w in result["warnings"]
    )


# --- (c) proofread deshabilitado: intocado por el budget ---

def test_disabled_proofread_is_untouched_by_the_budget(monkeypatch):
    """S7 (caso c, pin del risk item 3): con EXECUTOR_PROOFREAD_ENABLED=false el camino
    de hoy no cambia — solo el borrado, sin warnings de budget ni pulido, aunque el
    remaining sea abundante y la asignacion alcanzara el tier rico."""
    monkeypatch.setattr(
        cg, "get_settings",
        lambda: _budget_settings(EXECUTOR_PROOFREAD_ENABLED=False),
    )
    prompts = []
    monkeypatch.setattr(cg, "call_executor_model", _tiered_fake(prompts))

    deadline = datetime.now(timezone.utc) + timedelta(seconds=3600)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto del borrador"}]
    assert result["errors"] == []
    assert result["warnings"] == []
    assert len(prompts) == 1
    assert prompts[0].startswith("Redacta")


# --- (e) pin del camino basico (con deadline y sin deadline) ---

def test_basic_tier_path_is_preserved_with_and_without_deadline(monkeypatch):
    """S7 (caso e, PRESERVE): el camino basico de hoy queda intacto — con remaining 300s
    y asignacion 240s (minimo 240 >= 120, < 600) corre draft + proofread sin pulido ni
    warnings; sin senal de deadline la asignacion (240) tambien da el tier medio de hoy
    (proofread simple, cero pulido)."""
    monkeypatch.setattr(cg, "get_settings", lambda: _budget_settings())
    prompts = []
    monkeypatch.setattr(cg, "call_executor_model", _tiered_fake(prompts))

    deadline = datetime.now(timezone.utc) + timedelta(seconds=300)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "t", "audience": "a"}},
        config={"configurable": {"deadline_at": deadline}},
    )

    assert result["sections"] == [{"title": "Semana 1", "body": "texto corregido"}]
    assert result["errors"] == []
    assert result["warnings"] == []
    assert _count(prompts, "Redacta") == 1
    assert _count(prompts, "Corregi") == 1
    assert _count(prompts, "Pule") == 0

    # Sin deadline: tier medio (comportamiento ola 2/3 de hoy), sin skip ni pulido.
    prompts.clear()
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 2"], "title": "t", "audience": "a"}}
    )

    assert result["sections"] == [{"title": "Semana 2", "body": "texto corregido"}]
    assert result["warnings"] == []
    assert _count(prompts, "Redacta") == 1
    assert _count(prompts, "Corregi") == 1
    assert _count(prompts, "Pule") == 0