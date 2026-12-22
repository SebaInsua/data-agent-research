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