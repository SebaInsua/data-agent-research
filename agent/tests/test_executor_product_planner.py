import json
import re
from types import SimpleNamespace

from app.core.exceptions import ServiceUnavailableError
from app.nodes.executor import product_planner as pp


BRIEF = {
    "concept": {"title_stem": "Recetario food trucks", "product_type": "guia_pdf"},
    "mvp_scope": {"format": "pdf", "first_version": "25 recetas"},
}

# Brief evaluated in job 2daa4c6f: no product_type, differentiation, objective
# or success_criteria, so the spec used to come out with product_type "",
# value_prop null and success_criteria null (executor-quality-hardening S3).
EVALUATED_BRIEF = {
    "concept": {"title_stem": "Recetario vegano semanal", "niche": "gastronomia"},
    "audience": "personas que cocinan en casa",
    "tone": "claro",
    "mvp_scope": {"format": "pdf", "first_version": "25 recetas"},
}


def _outline_payload(monkeypatch):
    """Stub the model so tests never touch Strata (port 8080)."""
    payload = json.dumps({"outline": ["Introduccion"]}, ensure_ascii=False)
    monkeypatch.setattr(
        pp, "call_executor_model", lambda messages, response_format=None: payload
    )


def _stub_outline(monkeypatch, titles):
    """Stub the model with an explicit outline so tests never touch Strata."""
    payload = json.dumps({"outline": titles}, ensure_ascii=False)
    monkeypatch.setattr(
        pp, "call_executor_model", lambda messages, response_format=None: payload
    )


def _stub_model(monkeypatch, outline_titles, queries=None, query_error=None):
    """Stub the model routing by prompt: outline requests answer with the outline
    JSON; image-query requests answer with a queries JSON (or raise query_error).
    Tests never touch Strata (port 8080)."""

    def fake(messages, response_format=None):
        prompt = messages[0]["content"]
        if '"queries"' in prompt:
            if query_error is not None:
                raise query_error
            return json.dumps({"queries": queries or {}}, ensure_ascii=False)
        return json.dumps({"outline": outline_titles}, ensure_ascii=False)

    monkeypatch.setattr(pp, "call_executor_model", fake)


def test_planner_fills_missing_spec_fields_from_brief(monkeypatch):
    """S3/T3: value_prop, success_criteria and product_type must be non-empty
    even when the brief lacks them, derived from niche/audience/tone/format/
    first_version count."""
    _outline_payload(monkeypatch)

    spec = pp.product_planner({"brief": EVALUATED_BRIEF})["spec"]

    value_prop = spec["value_prop"]
    assert isinstance(value_prop, str) and value_prop.strip(), value_prop
    # Derived from the brief: title, promised count, audience, tone and format.
    assert "Recetario vegano semanal" in value_prop
    assert "25 recetas" in value_prop
    assert "personas que cocinan en casa" in value_prop
    assert "claro" in value_prop
    assert "pdf" in value_prop

    criteria = spec["success_criteria"]
    assert isinstance(criteria, list) and criteria
    assert all(isinstance(item, str) and item.strip() for item in criteria)
    # Tied to the promised count and the brief inputs (S2 coherence anchor).
    assert any("25" in item for item in criteria)
    assert any("personas que cocinan en casa" in item for item in criteria)
    assert any("claro" in item for item in criteria)
    assert any("pdf" in item for item in criteria)

    product_type = spec["product_type"]
    assert isinstance(product_type, str) and product_type.strip(), product_type
    assert "pdf" in product_type


def test_planner_derives_spec_fields_without_any_brief_hints(monkeypatch):
    """Even a near-empty brief must still produce non-empty spec fields."""
    _outline_payload(monkeypatch)

    spec = pp.product_planner({"brief": {}})["spec"]

    assert isinstance(spec["value_prop"], str) and spec["value_prop"].strip()
    assert isinstance(spec["success_criteria"], list) and spec["success_criteria"]
    assert all(item.strip() for item in spec["success_criteria"])
    assert isinstance(spec["product_type"], str) and spec["product_type"].strip()


def test_planner_preserves_explicit_spec_fields(monkeypatch):
    """PRESERVE: explicit brief values still pass through untouched."""
    _outline_payload(monkeypatch)

    brief = {
        "concept": {"title_stem": "Curso de jazz", "product_type": "course"},
        "objective": "enseñar jazz desde cero",
        "differentiation": ["enrollment abierto"],
        "success_criteria": ["primeros 10 alumnos"],
        "mvp_scope": {"format": "video", "first_version": "5 lecciones"},
    }

    spec = pp.product_planner({"brief": brief})["spec"]

    assert spec["product_type"] == "course"
    assert spec["value_prop"] == ["enrollment abierto"]
    assert spec["success_criteria"] == ["primeros 10 alumnos"]


def test_product_planner_caps_long_outline(monkeypatch):
    """El planner recorta el outline al tope configurado (default 10).

    Cada seccion cuesta ~85s en Strata (hasta ~250s bajo carga); sin tope, un
    outline de 18-23 secciones no entra en el deadline de 15 min.
    """
    titles = [f"Capitulo {i}" for i in range(15)]
    payload = json.dumps({"outline": titles}, ensure_ascii=False)
    monkeypatch.setattr(
        pp, "call_executor_model", lambda messages, response_format=None: payload
    )

    spec = pp.product_planner({"brief": BRIEF})["spec"]

    assert len(spec["outline"]) == 10
    assert spec["outline_source"] == "llm"


def test_product_planner_sanitizes_contaminated_titles(monkeypatch):
    """El planner sanitiza titulos contaminados por el LLM (scripts no latinos, espacios)."""
    # "адап" en cirilico y "计入" en CJK: basura que el modelo a veces emite.
    cyrillic = chr(0x0430) + chr(0x0434) + chr(0x0430) + chr(0x043F)
    cjk = chr(0x8BA1) + chr(0x5165)
    titles = [
        f"Versiones vegetarianas y sin gluten: 4 {cyrillic}tables sin duplicar tu inventario",
        f"No{cjk} las salsas",
        "  Capitulo   limpio  ",
    ]
    payload = json.dumps({"outline": titles}, ensure_ascii=False)
    monkeypatch.setattr(
        pp, "call_executor_model", lambda messages, response_format=None: payload
    )

    spec = pp.product_planner({"brief": BRIEF})["spec"]
    outline = spec["outline"]

    for titulo in outline:
        for ch in titulo:
            code = ord(ch)
            assert not (0x0400 <= code <= 0x04FF or 0x4E00 <= code <= 0x9FFF), titulo
    assert outline[2] == "Capitulo limpio"


# --- T1: media plan + bonus plan en el spec (odd/tasks/product-visual-media.md S1/S4) ---

MEDIA_TITLES = [
    "Introduccion",
    "Recetas semanales",
    "Como usar el producto",
    "Precio y lanzamiento",
]


def test_media_plan_has_one_entry_per_outline_section(monkeypatch):
    """S1/T1: media_plan cubre cada titulo del outline, una entrada por seccion,
    con keys exactas y tipos correctos (section: str, image_query: str, needed: bool)."""
    _stub_outline(monkeypatch, MEDIA_TITLES)

    spec = pp.product_planner({"brief": EVALUATED_BRIEF})["spec"]

    media = spec["media_plan"]
    assert isinstance(media, list)
    assert [entry["section"] for entry in media] == MEDIA_TITLES
    for entry in media:
        assert set(entry) == {"section", "image_query", "needed"}
        assert isinstance(entry["section"], str) and entry["section"]
        assert isinstance(entry["image_query"], str) and entry["image_query"].strip()
        assert isinstance(entry["needed"], bool)


def test_media_plan_needed_flags_follow_section_kind(monkeypatch):
    """S1/T1: needed=False para bienvenida/introduccion/conclusion/legal-ish;
    needed=True para how-to, recetas y ejercicios."""
    skip_titles = ["Bienvenida", "Introduccion", "Conclusions", "Aviso legal"]
    need_titles = [
        "Recetas faciles",
        "Tutorial paso a paso",
        "Ejercicios de fuerza",
        "Como usar el producto",
    ]
    _stub_outline(monkeypatch, skip_titles + need_titles)

    spec = pp.product_planner({"brief": EVALUATED_BRIEF})["spec"]
    needed = {entry["section"]: entry["needed"] for entry in spec["media_plan"]}

    for title in skip_titles:
        assert needed[title] is False, title
    for title in need_titles:
        assert needed[title] is True, title


def test_media_plan_deterministic_query_shape_preserved_as_fallback(monkeypatch):
    """PRESERVE (T1): cuando el modelo no entrega queries (stub solo de outline),
    la deriva determinista sigue viva: minusculas, sin numeracion/marcadores,
    <= 6 palabras, identica en cada ejecucion."""
    _stub_outline(monkeypatch, ["Capitulo 3: Recetas", "Como usar el producto"])

    spec = pp.product_planner({"brief": EVALUATED_BRIEF})["spec"]
    queries = [entry["image_query"] for entry in spec["media_plan"]]

    for query in queries:
        assert query
        assert query == query.lower()
        assert re.fullmatch(r"[a-z0-9]+(?: [a-z0-9]+)*", query), query
        assert 3 <= len(query.split()) <= 6, query

    # Determinista: la misma deriva se reproduce sin llamadas al modelo.
    spec_again = pp.product_planner({"brief": EVALUATED_BRIEF})["spec"]
    assert [entry["image_query"] for entry in spec_again["media_plan"]] == queries


# --- T10: queries de imagen por LLM + needs-image relajado (S1/S6) ---


def test_media_plan_image_queries_come_from_llm_per_section(monkeypatch):
    """S1/T10: el LLM del ejecutor emite una query de busqueda relevante por
    seccion (reemplaza la concatenacion de palabras del titulo)."""
    titles = ["Introduccion", "Recetas semanales", "Como usar el producto"]
    queries = {
        "Recetas semanales": "plato de comida colorido",
        "Como usar el producto": "persona cocinando en casa",
    }
    _stub_model(monkeypatch, titles, queries)

    spec = pp.product_planner({"brief": EVALUATED_BRIEF})["spec"]
    by_section = {entry["section"]: entry["image_query"] for entry in spec["media_plan"]}

    assert by_section["Recetas semanales"] == "plato de comida colorido"
    assert by_section["Como usar el producto"] == "persona cocinando en casa"
    # Con el codigo viejo (concatenacion de titulo) estas queries serian distintas.


def test_media_plan_llm_query_is_capped_and_missing_sections_fall_back(monkeypatch):
    """S1/T10: las queries del modelo se sanitizan (<= 8 palabras, whitespace
    colapsado); secciones ausentes/vacias caen a la deriva determinista."""
    titles = ["Recetas largas", "Recetas vacias", "Recetas ausentes"]
    long_query = " ".join(f"palabra{i}" for i in range(12))
    queries = {"Recetas largas": long_query, "Recetas vacias": "   "}
    _stub_model(monkeypatch, titles, queries)

    spec = pp.product_planner({"brief": EVALUATED_BRIEF})["spec"]
    by_section = {entry["section"]: entry["image_query"] for entry in spec["media_plan"]}

    assert len(by_section["Recetas largas"].split()) <= 8
    assert "  " not in by_section["Recetas largas"]
    # Vacias y ausentes -> fallback determinista no vacio.
    for title in ("Recetas vacias", "Recetas ausentes"):
        assert by_section[title].strip(), title
        assert by_section[title] == pp._build_image_query(title, spec)


def test_media_plan_query_llm_failure_falls_back_to_deterministic(monkeypatch):
    """S1/T10: si la llamada de queries falla, el plan degrada honestamente a la
    query determinista (mismo comportamiento que antes) sin romper el plan."""
    titles = ["Recetas semanales"]
    _stub_model(
        monkeypatch, titles, query_error=ServiceUnavailableError("down")
    )

    spec = pp.product_planner({"brief": EVALUATED_BRIEF})["spec"]

    assert len(spec["media_plan"]) == 1
    entry = spec["media_plan"][0]
    assert entry["image_query"] == "recetas semanales gastronomia guia pdf"
    assert entry["needed"] is True


def test_media_plan_relaxed_needs_image_covers_generic_sections(monkeypatch):
    """S1/T10: relajado — toda seccion que NO cae en _MEDIA_SKIP_HINTS tiene
    imagen (antes solo titulos con hints explicitos -> 1 de 10 capitulos)."""
    generic = [
        "Capitulo 1 empeza cero que podes",
        "Mitos y verdades",
        "Errores comunes",
        "Plan de 30 dias",
    ]
    skip = ["Introduccion", "Aviso legal", "Precio y lanzamiento", "Conclusions"]
    _stub_model(monkeypatch, generic + skip, {})

    spec = pp.product_planner({"brief": EVALUATED_BRIEF})["spec"]
    needed = {entry["section"]: entry["needed"] for entry in spec["media_plan"]}

    for title in generic:
        assert needed[title] is True, title
    for title in skip:
        assert needed[title] is False, title


def test_bonus_plan_maps_product_keywords(monkeypatch):
    """S1/T1: bonus_plan determinista por product_type/titulo: cocina/recetario y
    fitness -> [weekly_planner, checklist]; cualquier otro producto -> [checklist]."""
    cases = [
        ({"concept": {"title_stem": "Recetario food trucks"}}, ["weekly_planner", "checklist"]),
        ({"concept": {"title_stem": "Guia de cocina vegana"}}, ["weekly_planner", "checklist"]),
        ({"concept": {"title_stem": "Rutina de ejercicio en casa"}}, ["weekly_planner", "checklist"]),
        ({"concept": {"title_stem": "Programa de entrenamiento"}}, ["weekly_planner", "checklist"]),
        ({"concept": {"title_stem": "Nutrición para corredores amateur"}}, ["weekly_planner", "checklist"]),
        ({"concept": {"title_stem": "Running para principiantes"}}, ["weekly_planner", "checklist"]),
        ({"concept": {"title_stem": "Guía de nutrición deportiva"}}, ["weekly_planner", "checklist"]),
        ({"concept": {"title_stem": "Curso de jazz"}}, ["checklist"]),
        ({"concept": {"title_stem": "Plan de finanzas"}}, ["checklist"]),
    ]
    for brief, expected in cases:
        _stub_outline(monkeypatch, ["Introduccion"])
        spec = pp.product_planner({"brief": brief})["spec"]
        assert spec["bonus_plan"] == expected, brief
        assert set(spec["bonus_plan"]) <= {"weekly_planner", "checklist"}


def test_media_plan_disabled_emits_empty_lists(monkeypatch):
    """EXECUTOR_MEDIA_PLAN_ENABLED=false -> media_plan y bonus_plan son listas vacias."""
    _stub_outline(monkeypatch, MEDIA_TITLES)
    monkeypatch.setattr(
        pp,
        "get_settings",
        lambda: SimpleNamespace(
            EXECUTOR_MAX_OUTLINE_SECTIONS=10,
            EXECUTOR_MAX_FORMAT_ELEMENTS=4,
            EXECUTOR_MEDIA_PLAN_ENABLED=False,
        ),
    )

    spec = pp.product_planner({"brief": BRIEF})["spec"]

    assert spec["media_plan"] == []
    assert spec["bonus_plan"] == []


def test_media_plan_survives_derived_outline_fallback(monkeypatch):
    """Con el modelo caido el outline se deriva del brief y aun asi se emite el plan."""
    def unavailable(messages, response_format=None):
        raise ServiceUnavailableError("down")

    monkeypatch.setattr(pp, "call_executor_model", unavailable)

    spec = pp.product_planner({"brief": BRIEF})["spec"]

    assert spec["outline_source"] == "derived"
    assert [entry["section"] for entry in spec["media_plan"]] == spec["outline"]
    assert spec["bonus_plan"] == ["weekly_planner", "checklist"]


# --- T1 (odd/tasks/purpose-aware-product-formatting.md, S1/S2): purpose + format_elements ---

TEACH_BRIEF = {
    "concept": {"title_stem": "Curso de guitarra basica", "product_type": "course"},
    "objective": "ensenar guitarra desde cero",
    "mvp_scope": {"format": "pdf", "first_version": "10 lecciones"},
}

CONSULT_BRIEF = {
    "concept": {"title_stem": "Manual de referencia de cocina"},
    "objective": "consulta rapida de tecnicas",
    "mvp_scope": {"format": "pdf"},
}

PRACTICE_BRIEF = {
    "concept": {"title_stem": "Cuaderno de ejercicios de matemáticas"},
    "objective": "practicar con problemas resueltos paso a paso",
    "mvp_scope": {"format": "pdf"},
}

INSPIRE_BRIEF = {
    "concept": {"title_stem": "Diario de inspiracion creativa"},
    "objective": "inspirar y motivar a creadores",
    "mvp_scope": {"format": "pdf"},
}


def test_spec_carries_purpose_inferred_from_brief(monkeypatch):
    """S1: purpose se infiere del brief/research; enum cerrado; vive junto a product_type."""
    _stub_outline(monkeypatch, ["Introduccion"])

    cases = [
        (TEACH_BRIEF, "teach"),
        (CONSULT_BRIEF, "consult"),
        (PRACTICE_BRIEF, "practice"),
        (INSPIRE_BRIEF, "inspire"),
        (BRIEF, "other"),
    ]
    for brief, expected in cases:
        spec = pp.product_planner({"brief": brief})["spec"]
        assert spec["purpose"] == expected, (brief, spec["purpose"])
        assert "product_type" in spec and "purpose" in spec


def test_spec_explicit_purpose_in_brief_wins(monkeypatch):
    """S1: una finalidad explicita en el brief (campo opcional) gana sobre la inference."""
    _stub_outline(monkeypatch, ["Introduccion"])

    brief = dict(TEACH_BRIEF)
    brief["purpose"] = "consult"
    spec = pp.product_planner({"brief": brief})["spec"]
    assert spec["purpose"] == "consult"

    # Un valor explicito fuera del enum se ignora: cae a la inference del brief.
    brief["purpose"] = "banana"
    spec = pp.product_planner({"brief": brief})["spec"]
    assert spec["purpose"] == "teach"


def test_format_elements_fall_back_to_purpose_guide(monkeypatch):
    """S1: cuando el modelo no entrega format_elements, cae a la guia fija purpose->elementos."""
    _stub_outline(monkeypatch, ["Introduccion"])

    cases = [
        (TEACH_BRIEF, ["ejercicios", "ejemplos practicos", "pasos guiados"]),
        (CONSULT_BRIEF, ["tablas de referencia", "checklists", "glosario"]),
        (PRACTICE_BRIEF, ["ejercicios de practica", "checklists"]),
        (INSPIRE_BRIEF, ["ejemplos", "secciones de inspiracion"]),
        (BRIEF, []),
    ]
    for brief, expected_types in cases:
        spec = pp.product_planner({"brief": brief})["spec"]
        elements = spec["format_elements"]
        assert [e["type"] for e in elements] == expected_types, brief
        for element in elements:
            assert set(element) == {"type", "topic"}
            assert isinstance(element["type"], str) and element["type"]
            assert isinstance(element["topic"], str)


def test_format_elements_llm_discretion_and_sanitization(monkeypatch):
    """S1: el LLM puede agregar/quitar elementos por producto (dentro de la llamada
    de outline, sin llamada extra); entradas malformed se descartan."""
    payload = json.dumps({
        "outline": ["Introduccion"],
        "format_elements": [
            {"type": "ejercicios", "topic": "acordes basicos"},
            {"type": "checklist de estudio", "topic": "rutina diaria"},
            {"type": "  "},
            "junk",
            {"topic": "sin tipo"},
            None,
        ],
    }, ensure_ascii=False)
    monkeypatch.setattr(
        pp, "call_executor_model", lambda messages, response_format=None: payload
    )

    spec = pp.product_planner({"brief": TEACH_BRIEF})["spec"]
    elements = spec["format_elements"]

    # Discrecion: el modelo agrego "checklist de estudio" y quito dos guia.
    assert [e["type"] for e in elements] == ["ejercicios", "checklist de estudio"]
    assert elements[0]["topic"] == "acordes basicos"
    assert elements[1]["topic"] == "rutina diaria"


def test_format_elements_are_capped(monkeypatch):
    """E2E finding (job 3c73675c): the model proposed 11 format elements, so the
    content phase ran 17 LLM drafts (~34 min wall at concurrency 2) and blew the
    job deadline. EXECUTOR_MAX_FORMAT_ELEMENTS keeps the content workload inside
    the job's time budget; sanitization keeps order and drops junk before capping."""
    elements = [{"type": f"tipo-{i}", "topic": f"tema {i}"} for i in range(11)]
    payload = json.dumps(
        {"outline": ["Introduccion"], "format_elements": elements},
        ensure_ascii=False,
    )
    monkeypatch.setattr(
        pp, "call_executor_model", lambda messages, response_format=None: payload
    )

    spec = pp.product_planner({"brief": TEACH_BRIEF})["spec"]

    assert len(spec["format_elements"]) == 4
    assert [e["type"] for e in spec["format_elements"]] == ["tipo-0", "tipo-1", "tipo-2", "tipo-3"]


def test_format_elements_survive_model_failure(monkeypatch):
    """S1: con el modelo caido el outline se deriva y los elementos caen a la guia."""
    def unavailable(messages, response_format=None):
        raise ServiceUnavailableError("down")

    monkeypatch.setattr(pp, "call_executor_model", unavailable)

    spec = pp.product_planner({"brief": TEACH_BRIEF})["spec"]

    assert spec["outline_source"] == "derived"
    assert [e["type"] for e in spec["format_elements"]] == [
        "ejercicios", "ejemplos practicos", "pasos guiados",
    ]


# --- S9 (odd/tasks/executor-quality-wave-2.md): structured-output validation ---


def test_outline_malformed_entries_are_dropped(monkeypatch):
    """S9: non-string outline items no longer pass through str() coercion
    ("42", "None", "{'titulo': ...}"); they are dropped structurally."""
    payload = json.dumps(
        {"outline": ["Introduccion", 42, None, {"titulo": "x"}, "   ", "Recetas"]},
        ensure_ascii=False,
    )
    monkeypatch.setattr(
        pp, "call_executor_model", lambda messages, response_format=None: payload
    )

    spec = pp.product_planner({"brief": BRIEF})["spec"]

    assert spec["outline"] == ["Introduccion", "Recetas"]
    assert spec["outline_source"] == "llm"


def test_outline_non_object_payload_falls_back_to_derived(monkeypatch):
    """S9: a payload that is not a JSON object (e.g. an array) is a schema
    violation -> documented deterministic fallback instead of an AttributeError
    on data.get crashing the node."""
    monkeypatch.setattr(
        pp, "call_executor_model", lambda messages, response_format=None: '["a", "b"]'
    )

    spec = pp.product_planner({"brief": BRIEF})["spec"]

    assert spec["outline_source"] == "derived"
    assert spec["outline"] == pp._fallback_outline(BRIEF)[:10]


def test_image_queries_malformed_values_fall_back_to_deterministic(monkeypatch):
    """S9: query values that are not non-empty strings are dropped; those
    sections fall back to the deterministic builder instead of coercing junk
    (e.g. 42 -> "42", ["plato"] -> "['plato']") into a search query."""
    titles = ["Recetas", "Introduccion", "Como usar el producto"]
    queries = {
        "Recetas": ["plato colorido"],
        "Introduccion": 42,
        "Como usar el producto": "persona cocinando",
    }
    _stub_model(monkeypatch, titles, queries)

    spec = pp.product_planner({"brief": BRIEF})["spec"]
    by_section = {entry["section"]: entry["image_query"] for entry in spec["media_plan"]}

    assert by_section["Como usar el producto"] == "persona cocinando"
    assert by_section["Recetas"] == pp._build_image_query("Recetas", spec)
    assert by_section["Introduccion"] == pp._build_image_query("Introduccion", spec)


# --- S5 (odd/tasks/executor-quality-stabilization.md): outline con contrato ---
# Evidence: run 15 proposed a thematic outline with Portada (25/25 recipes, best
# product); run 16 proposed «Recetas 1-4/5-8/...» ranges without Portada (23/25).
# The S1 prompt hint is the first line of defense; the contract is the net: on
# violation, ONE corrective re-proposal states the violated invariants (same
# pattern as e2e-hardening S2), the best of two wins (tie -> original) and a
# warning surfaces — never a loop.

CONTRACT_HINT_MARKER = "no cumple el contrato"

VALID_CONTRACT_OUTLINE = [
    "Portada",
    "Recetas 1-4: Desayunos y arranques del dia",
    "Recetas 5-8: Entradas para compartir",
    "Recetas 9-12: Ensaladas y bowls",
    "Recetas 13-16: Platos principales",
    "Recetas 17-19: Guisos y classicos",
    "Recetas 20-22: Pescados y mariscos",
    "Recetas 23-25: Postres y bebidas",
    "Como usar el producto",
    "Precio y lanzamiento",
]  # 10 sections, 7 recipe chapters of 4/4/4/4/3/3/3 = 25, Portada present.

# 7 recipe chapters, sizes 4/4/3/3/4/3/2 -> sum 23 (short of 25), one chapter
# outside 3-4, and no Portada while the media plan needs section images.
RANGE_OUTLINE_SHORT = [
    "Recetas 1-4", "Recetas 5-8", "Recetas 9-11", "Recetas 12-14",
    "Recetas 15-18", "Recetas 19-21", "Recetas 22-23",
]

# Portada present and ranges summing to 25, but one chapter declares 2 recipes
# (outside 3-4): strictly fewer violations than RANGE_OUTLINE_SHORT.
RANGE_OUTLINE_SIZE2 = [
    "Portada", "Recetas 1-2", "Recetas 3-6", "Recetas 7-10",
    "Recetas 11-14", "Recetas 15-18", "Recetas 19-22", "Recetas 23-25",
]

NO_COUNT_BRIEF = {
    "concept": {"title_stem": "Recetario food trucks", "product_type": "guia_pdf"},
    "mvp_scope": {"format": "pdf", "first_version": "variedad de sabores"},
}


def _stub_contract_model(monkeypatch, first_outline, retry_outline=None):
    """Stub the model for contract tests: outline prompts answer `first_outline`,
    or `retry_outline` when the prompt carries the corrective hint marker;
    image-query prompts answer an empty queries payload. Returns the prompt log."""
    prompts = []

    def fake(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if '"queries"' in prompt:
            return json.dumps({"queries": {}}, ensure_ascii=False)
        if retry_outline is not None and CONTRACT_HINT_MARKER in prompt:
            return json.dumps({"outline": retry_outline}, ensure_ascii=False)
        return json.dumps({"outline": first_outline}, ensure_ascii=False)

    monkeypatch.setattr(pp, "call_executor_model", fake)
    return prompts


def _outline_calls(prompts):
    """Only the outline-proposal prompts (image-query calls excluded)."""
    return [prompt for prompt in prompts if '"queries"' not in prompt]


def test_valid_contract_outline_is_untouched(monkeypatch):
    """S5 + risk item 3: an outline satisfying every invariant flows through
    byte-identical — ONE outline call, no re-proposal, and the node result keeps
    its exact previous shape ({"spec": ...}, no warnings key). product_planner
    runs on EVERY job; the untouched path must not change."""
    prompts = _stub_contract_model(monkeypatch, VALID_CONTRACT_OUTLINE)

    result = pp.product_planner({"brief": BRIEF})

    assert set(result) == {"spec"}
    spec = result["spec"]
    assert spec["outline"] == VALID_CONTRACT_OUTLINE
    assert spec["outline_source"] == "llm"
    assert len(_outline_calls(prompts)) == 1


def test_thematic_outline_with_portada_stays_untouched(monkeypatch):
    """Run 15's shape (thematic chapters + Portada): nothing parses as a recipe
    count, so the chapter/sum invariants skip and the outline is not touched."""
    prompts = _stub_contract_model(monkeypatch, [
        "Portada", "Desayunos", "Almuerzos", "Cenas", "Postres",
        "Como usar el producto", "Precio y lanzamiento",
    ])

    result = pp.product_planner({"brief": BRIEF})

    assert set(result) == {"spec"}
    assert len(_outline_calls(prompts)) == 1


def test_ranges_not_summing_to_promised_repropose_with_hint(monkeypatch):
    """S5: declared ranges summing short of the promise (23 vs 25) and a missing
    Portada trigger ONE re-proposal carrying a hint that states what failed;
    the corrected outline replaces it and no warning remains."""
    prompts = _stub_contract_model(
        monkeypatch, RANGE_OUTLINE_SHORT, VALID_CONTRACT_OUTLINE
    )

    result = pp.product_planner({"brief": BRIEF})

    outline_calls = _outline_calls(prompts)
    assert len(outline_calls) == 2
    retry_prompt = outline_calls[1]
    assert CONTRACT_HINT_MARKER in retry_prompt
    # The hint states the violated invariants: the sum (23 vs 25) and the Portada.
    assert "23" in retry_prompt and "25" in retry_prompt
    assert "Portada" in retry_prompt
    assert result["spec"]["outline"] == VALID_CONTRACT_OUTLINE
    assert result["spec"]["outline_source"] == "llm"
    assert set(result) == {"spec"}  # fully corrected -> no warning


def test_second_invalid_proposal_keeps_best_of_two_with_warning(monkeypatch):
    """S5: when the re-proposal violates fewer invariants (1 vs 3) it wins, and
    the remaining violations surface as a warning (honest degradation)."""
    _stub_contract_model(monkeypatch, RANGE_OUTLINE_SHORT, RANGE_OUTLINE_SIZE2)

    result = pp.product_planner({"brief": BRIEF})

    assert result["spec"]["outline"] == RANGE_OUTLINE_SIZE2
    warnings = result["warnings"]
    assert warnings and any("contrato" in warning for warning in warnings)


def test_equal_violations_keep_original_with_warning(monkeypatch):
    """S5: when the re-proposal violates no less than the original, the original
    wins (tie-break) and a warning surfaces — exactly two calls, never a loop."""
    prompts = _stub_contract_model(monkeypatch, RANGE_OUTLINE_SHORT)

    result = pp.product_planner({"brief": BRIEF})

    assert len(_outline_calls(prompts)) == 2  # original + one corrective, no loop
    assert result["spec"]["outline"] == RANGE_OUTLINE_SHORT
    assert result["warnings"]


def test_without_promised_count_only_cover_and_cap_apply(monkeypatch):
    """S5: a product that promises no recipe count skips the chapter/sum
    invariants; the cover invariant still applies and its absence triggers the
    ONE re-proposal (hint states the missing Portada, not recipe math)."""
    prompts = _stub_contract_model(
        monkeypatch,
        ["Introduccion", "Recetas saladas", "Como usar el producto"],
        ["Portada", "Recetas saladas", "Como usar el producto"],
    )

    result = pp.product_planner({"brief": NO_COUNT_BRIEF})

    outline_calls = _outline_calls(prompts)
    assert len(outline_calls) == 2
    retry_prompt = outline_calls[1]
    assert CONTRACT_HINT_MARKER in retry_prompt
    assert "Portada" in retry_prompt
    # No recipe-count invariant fired: the corrective guidance for distributing a
    # promised count (and the 'prometidas' violation wording) is absent.
    assert "prometidas" not in retry_prompt
    assert "Distribui las" not in retry_prompt
    assert result["spec"]["outline"] == [
        "Portada", "Recetas saladas", "Como usar el producto",
    ]


def test_without_promised_count_cover_outline_untouched(monkeypatch):
    """S5: with a Portada present and no promised count, the outline is valid
    and flows through byte-identical (one call, no warnings)."""
    prompts = _stub_contract_model(monkeypatch, [
        "Portada", "Recetas saladas", "Como usar el producto",
    ])

    result = pp.product_planner({"brief": NO_COUNT_BRIEF})

    assert set(result) == {"spec"}
    assert len(_outline_calls(prompts)) == 1


def test_derived_fallback_outline_skips_contract(monkeypatch):
    """S5: the deterministic fallback is not a proposal to contract-check; with
    the model down there is no corrective re-proposal and the result keeps its
    previous shape (risk item 3: the untouched path stays byte-identical)."""
    calls = []

    def counting_unavailable(messages, response_format=None):
        calls.append(messages[0]["content"])
        raise ServiceUnavailableError("down")

    monkeypatch.setattr(pp, "call_executor_model", counting_unavailable)

    result = pp.product_planner({"brief": BRIEF})

    assert set(result) == {"spec"}
    assert result["spec"]["outline_source"] == "derived"
    assert len(_outline_calls(calls)) == 1  # no corrective retry against a dead model


def test_outline_prompt_distributes_promised_recipes(monkeypatch):
    """E2E run 13 (job 696389dc, odd/tasks/executor-e2e-hardening.md S1): the
    planner proposed a 4-section book outline ('como maximo 10 capitulos' is a
    cap, not a target) and put ALL 25 recipes in one section -> a 10k+ token
    draft that blew the output cap (502 structured_output_failed). The prompt
    must instruct the model to distribute a promised recipe count into
    ~3-4-recipe chapters so each section's structured JSON fits the budget."""
    prompts = []

    def capture(messages, response_format=None):
        prompts.append(messages[-1]["content"])
        return json.dumps({"outline": ["Introduccion", "Recetas"], "format_elements": []})

    monkeypatch.setattr(pp, "call_executor_model", capture)

    pp._propose_outline({"concept": "Recetario low carb con 25 recetas"}, "recetario")

    assert prompts, "the outline prompt must be sent"
    prompt = prompts[0]
    assert "3 a 4 recetas" in prompt
    assert "capitulos de recetas" in prompt
    assert "una sola respuesta" in prompt
