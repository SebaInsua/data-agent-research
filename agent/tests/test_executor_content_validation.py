"""S2/T2: spec<->content coherence validation in assemble_product.

The assembled product must honestly flag when the generated content does not
satisfy the outline or references recipes outside the promised count
(evidence from job 2daa4c6f: annexes cited "R-28" for a 25-recipe product).
"""

from app.nodes.executor.assemble_product import assemble_product, promised_recipe_count


def _state(**overrides):
    base = {
        "spec": {
            "title": "Recetario vegano semanal",
            "outline": ["Introduccion", "Recetas", "Anexos"],
            "first_version": "25 recetas",
        },
        "sections": [
            {"title": "Introduccion", "body": "Bienvenida R-01 a R-05"},
            {"title": "Recetas", "body": "R-06 ... R-25"},
            {"title": "Anexos", "body": "Index R-01..R-25"},
        ],
        "errors": [],
        "warnings": [],
        "executor_id": "ex-val",
    }
    base.update(overrides)
    return base


def test_conforming_content_produces_no_validation_warnings():
    result = assemble_product(_state())

    assert result["product"]["warnings"] == []
    assert result["product"]["metadata"]["promised_recipe_count"] == 25


def test_missing_outline_section_is_flagged():
    state = _state(
        sections=[
            {"title": "Introduccion", "body": "hola"},
            {"title": "Anexos", "body": "R-01"},
        ]
    )
    result = assemble_product(state)

    warnings = result["product"]["warnings"]
    assert any("Recetas" in w for w in warnings)


def test_recipe_ids_within_promised_count_are_accepted():
    state = _state(
        sections=[
            {"title": "Introduccion", "body": "R-01"},
            {"title": "Recetas", "body": "R-25"},
            {"title": "Anexos", "body": "R-01, R-02, ..., R-25"},
        ]
    )
    result = assemble_product(state)

    assert result["product"]["warnings"] == []


def test_recipe_ids_outside_promised_count_are_flagged():
    # Evidence case: annexes cited R-28 for a 25-recipe product.
    state = _state(
        sections=[
            {"title": "Introduccion", "body": "R-01"},
            {"title": "Recetas", "body": "R-25"},
            {"title": "Anexos", "body": "R-26, R-28"},
        ]
    )
    result = assemble_product(state)

    warnings = result["product"]["warnings"]
    assert any("R-26" in w and "R-28" in w for w in warnings)
    assert any("25" in w for w in warnings)


def test_no_promised_count_skips_recipe_range_check():
    state = _state(
        spec={
            "title": "Guia",
            "outline": ["Intro"],
            "first_version": None,
        },
        sections=[{"title": "Intro", "body": "Receta R-99"}],
    )
    result = assemble_product(state)

    assert result["product"]["warnings"] == []
    assert result["product"]["metadata"].get("promised_recipe_count") is None


def test_preexisting_warnings_are_preserved_alongside_validation():
    state = _state(warnings=["warning previa del planner"])
    result = assemble_product(state)

    warnings = result["product"]["warnings"]
    assert "warning previa del planner" in warnings


# --- S7 (odd/tasks/executor-quality-wave-2.md): count anchored to a unit word ---


def test_count_requires_an_adjacent_unit_word():
    """S7: a bare number must not promise recipes ('guía de 3 niveles' -> None);
    the old regex took the first integer anywhere in the text."""
    assert promised_recipe_count({"first_version": "guía de 3 niveles"}) is None
    assert promised_recipe_count({"first_version": "3 fases de arranque"}) is None
    assert promised_recipe_count({"first_version": "a guide of 3 levels"}) is None
    assert promised_recipe_count({"first_version": "sin numeración"}) is None


def test_count_is_extracted_from_unit_anchored_numbers():
    """S7: number + unit word (receta/unidad/plato y sus formas en, es+en) in
    either adjacency order yields the count."""
    assert promised_recipe_count({"first_version": "25 recetas"}) == 25
    assert promised_recipe_count({"first_version": "1 receta"}) == 1
    assert promised_recipe_count({"first_version": "3 unidades"}) == 3
    assert promised_recipe_count({"first_version": "2 platos"}) == 2
    assert promised_recipe_count({"first_version": "25 recipes"}) == 25
    assert promised_recipe_count({"first_version": "10 units"}) == 10
    assert promised_recipe_count({"first_version": "5 dishes"}) == 5
    assert promised_recipe_count({"first_version": "25 Recetas"}) == 25
    assert promised_recipe_count({"first_version": "recetas 25"}) == 25