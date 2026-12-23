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


def test_media_plan_image_query_is_deterministic_and_capped(monkeypatch):
    """S1/T1: image_query se deriva sin llamadas extra al modelo: minusculas,
    sin numeracion/marcadores, <= 6 palabras, identico en cada ejecucion."""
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
