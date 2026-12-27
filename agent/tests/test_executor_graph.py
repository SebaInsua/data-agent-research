import json
from unittest.mock import patch

from app.core.exceptions import ServiceUnavailableError
from app.graph.executor.graph import build_executor_graph


BRIEF = {
    "concept": {
        "title_stem": "Recetario food trucks",
        "marketplace": "gumroad",
        "niche": "gastronomia",
        "product_type": "guia_pdf",
    },
    "audience": "cocineros caseros / food trucks",
    "objective": "vender un producto digital rentable",
    "sellability": 5.0,
    "price_band": {
        "min": 5, "median": 9, "max": 15, "currency": "USD",
        "sample_count": 4, "provenance": "derived",
    },
    "competition": {
        "gumroad_products": 12, "saturation_level": "media",
        "candidate_count": 4, "provenance": "real",
    },
    "demand_signals": {"observed_count": 0, "provenance": "unavailable"},
    "audience_channel": {
        "channels": ["tiktok"], "total_mentions": 3,
        "top_channels": ["tiktok"], "provenance": "derived", "advisory": True,
    },
    "differentiation": "recetas con costo y precio de venta sugerido",
    "mvp_scope": {"format": "pdf", "first_version": "25 recetas", "notes": "inicial"},
    "success_criteria": "publicable en Gumroad con descripcion y portada",
    "provenance": {
        "measured": {
            "price_band": "derived", "competition": "real",
            "demand_signals": "unavailable",
        },
        "advisory_note": "datos parciales",
    },
    "warnings": [],
}

CONFIG = {"configurable": {"thread_id": "t-test"}}

# Wave-2 (odd/tasks/executor-quality-wave-2.md, S3): drafts below EXECUTOR_CONTENT_MIN_SECTION_CHARS
# (default 200) are section errors, so the fake LLM content here must be realistic
# (>= 200 chars). Every assertion's intent is preserved (happy-path body equality,
# 3-section checks, R-28 flagging).
CONTENT_BODY = (
    "La base se prepara cociendo la cebolla con aceite a fuego medio hasta que "
    "transparente, agregando el ajo picado y cocinando un minuto mas. Se incorpora "
    "el tomate rallado y se cocina hasta que espese, salpimentando al gusto. "
    "Finalmente se mezcla con los demas ingredientes y se reserva hasta el armado "
    "final del plato, revisando la consistencia y ajustando la sal si es necesario "
    "antes de servir."
)

ANEXO_BODY = (
    "Anexo con R-28 y R-01: las recetas fuera del conteo prometido se listan aqui "
    "como referencia adicional para el comprador, junto con su costo estimado y el "
    "precio de venta sugerido de cada una, de modo que pueda ampliar el recetario "
    "por su cuenta si lo desea."
)

# Wave-3 (odd/tasks/executor-quality-wave-3.md, S3): the real Settings enable structured
# drafts ({"body": ...} via response_format json_object), so the draft call must return a
# JSON payload; the proofread pass stays plain text. Discriminating by prompt prefix
# keeps every assertion's intent intact (body equality, section counts, warnings,
# progress order, R-NN flagging).
def _structured_aware_fake(body):
    def fake(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            return json.dumps({"body": body})
        return body
    return fake


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(CONTENT_BODY))
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_executor_graph_nodes_report_progress_via_config(_planner, _generator):
    """S3 (odd/tasks/executor-high-impact.md): each node records itself as current_node
    through the progress_reporter injected via config.configurable (T2's channel),
    in graph order."""
    reported = []
    config = {"configurable": {
        "thread_id": "t-progress",
        "progress_reporter": reported.append,
    }}
    graph = build_executor_graph()
    result = graph.invoke({"executor_id": "ex-prog", "brief": BRIEF}, config=config)

    assert result["status"] == "succeeded"
    assert reported == [
        "brief_loader", "product_planner", "content_generator", "assemble_product",
    ]


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(CONTENT_BODY))
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_executor_graph_progress_failure_does_not_break_execution(_planner, _generator):
    """S3 best-effort contract: a failing progress write (e.g. fencing mismatch surfacing
    as an error) must never interrupt the graph execution."""
    def broken_reporter(node_name):
        raise RuntimeError("progress store down")

    config = {"configurable": {
        "thread_id": "t-prog-fail",
        "progress_reporter": broken_reporter,
    }}
    graph = build_executor_graph()
    result = graph.invoke({"executor_id": "ex-prog-fail", "brief": BRIEF}, config=config)

    assert result["status"] == "succeeded"
    assert len(result["product"]["content"]) == 3


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(CONTENT_BODY))
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_executor_graph_happy_path(_planner, _generator):
    graph = build_executor_graph()
    result = graph.invoke({"executor_id": "ex-1", "brief": BRIEF}, config=CONFIG)

    assert result["status"] == "succeeded"
    product = result["product"]
    assert product["spec"]["title"] == "Recetario food trucks"
    assert product["spec"]["outline_source"] == "llm"
    assert len(product["content"]) == 3
    assert product["content"][0]["title"] == "Introduccion"
    assert product["content"][0]["body"] == CONTENT_BODY


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(CONTENT_BODY))
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_executor_graph_artifact_carries_media_and_bonus_plan(_planner, _generator):
    """S1/T1: media_plan y bonus_plan sobreviven intactos al artefacto ensamblado."""
    graph = build_executor_graph()
    result = graph.invoke({"executor_id": "ex-media", "brief": BRIEF}, config=CONFIG)

    assert result["status"] == "succeeded"
    spec = result["product"]["spec"]
    assert [entry["section"] for entry in spec["media_plan"]] == [
        "Introduccion", "Recetas", "Lanzamiento",
    ]
    assert {entry["section"]: entry["needed"] for entry in spec["media_plan"]}["Recetas"] is True
    # "Recetario food trucks" -> cocina -> weekly_planner + checklist.
    assert spec["bonus_plan"] == ["weekly_planner", "checklist"]


def test_executor_graph_invalid_brief_fails():
    graph = build_executor_graph()
    result = graph.invoke({"executor_id": "ex-2", "brief": {"concept": {}}}, config=CONFIG)

    assert result["status"] == "failed"
    assert "product" not in result or result.get("product") is None
    assert any("brief" in error.lower() for error in result["errors"])


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(CONTENT_BODY))
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Recetas", "Lanzamiento"]}')
def test_executor_graph_carries_brief_warnings_to_product(_planner, _generator):
    """Los warnings del brief deben llegar intactos al artefacto (herencia brief -> producto)."""
    brief = {**BRIEF, "warnings": ["los puntajes de vendabilidad no miden demanda comercial real"]}
    graph = build_executor_graph()
    result = graph.invoke({"executor_id": "ex-warn-carry", "brief": brief}, config=CONFIG)

    assert result["status"] == "succeeded"
    assert "los puntajes de vendabilidad no miden demanda comercial real" in result["product"]["warnings"]


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=_structured_aware_fake(ANEXO_BODY))
@patch("app.nodes.executor.product_planner.call_executor_model", return_value='{"outline": ["Introduccion", "Anexos"]}')
def test_graph_flags_recipe_ids_outside_promised_count(_planner, _generator):
    """S2/T2: a 25-recipe promise with R-28 cited in content surfaces as a warning."""
    graph = build_executor_graph()
    result = graph.invoke({"executor_id": "ex-warn", "brief": BRIEF}, config=CONFIG)

    assert result["status"] == "succeeded"
    warnings = result["product"]["warnings"]
    assert any("R-28" in w for w in warnings)


@patch("app.nodes.executor.content_generator.call_executor_model", side_effect=ServiceUnavailableError("down"))
@patch("app.nodes.executor.product_planner.call_executor_model", side_effect=ServiceUnavailableError("down"))
def test_executor_graph_llm_unavailable_degrades_to_failed(_planner, _generator):
    graph = build_executor_graph()
    result = graph.invoke({"executor_id": "ex-3", "brief": BRIEF}, config=CONFIG)

    # El planner degrada a un outline derivado del brief (no lanza), pero la
    # generacion de contenido falla: sin secciones no hay producto -> failed.
    assert result["status"] == "failed"
    assert result["spec"]["outline_source"] == "derived"
    assert len(result["sections"]) == 0
    assert len(result["errors"]) > 0