import json

from app.nodes.executor import product_planner as pp


BRIEF = {
    "concept": {"title_stem": "Recetario food trucks", "product_type": "guia_pdf"},
    "mvp_scope": {"format": "pdf", "first_version": "25 recetas"},
}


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