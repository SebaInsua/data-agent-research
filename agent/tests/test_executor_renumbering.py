"""S5/T7: deterministic global recipe renumbering in assemble_product.

The model does not honor global numbering reliably (job 6ab72027: recipe
sections restart at R-01, base preparations share the R- namespace, and the
declared recipe count drifts from the promised one). The assembler must
renumber recipe headers deterministically, rewrite in-section references,
move base-preparation headers out of the recipe namespace, and flag a
declared-vs-promised count mismatch honestly.
"""

from app.nodes.executor.assemble_product import assemble_product

# Shape mirrors the real job 6ab72027 artifact: cross-reference sections,
# a methods section with bold R-NN headers, recipe sections whose headers
# restart at R-01 per section, and a weekly-plan section referencing the
# global scheme.
_RECIPE_SECTIONS = [
    {
        "title": "Bienvenida y cómo usar este recetario",
        "body": "Este recetario numera sus recetas de R-01 a R-04. Bienvenida.",
    },
    {
        "title": "Métodos base: caldos y sofritos",
        "body": "**R-01 Caldo de verduras base** Rinde: 1 litro. **R-02 Sofrito base** Rinde: 500 ml.",
    },
    {
        "title": "Desayunos y arranques de día (4 recetas)",
        "body": (
            "--- ## R-01. Porras rápidas de masa express **Tiempo:** 30 minutos "
            "La masa de las porras (R-01) se fríe el domingo. "
            "--- ## R-02. Tostada de revuelto de tofu **Tiempo:** 15 minutos"
        ),
    },
    {
        "title": "Sopas, cremas y entrantes (5 recetas)",
        "body": (
            "--- ## R-01 · Crema de calabaza, puerro y jengibre La olla grande "
            "seguí la base (R-01) de la sección. "
            "--- ## R-02 · Sopa de lentejas rojas con cúrcuma"
        ),
    },
    {
        "title": "Plan de semana: organiza 7 días",
        "body": "**Lunes:** desayuno R-01, comida R-02. **Martes:** cena R-03.",
    },
]


def _state(**overrides):
    base = {
        "spec": {
            "title": "Recetario vegano semanal",
            "outline": [s["title"] for s in _RECIPE_SECTIONS],
            "first_version": "25 recetas",
        },
        "sections": [dict(s) for s in _RECIPE_SECTIONS],
        "errors": [],
        "warnings": [],
        "executor_id": "ex-renum",
    }
    base.update(overrides)
    return base


def _bodies(result):
    return {s["title"]: s["body"] for s in result["product"]["content"]}


def test_recipe_headers_are_renumbered_globally_in_outline_order():
    result = assemble_product(_state())
    bodies = _bodies(result)

    desayunos = bodies["Desayunos y arranques de día (4 recetas)"]
    sopas = bodies["Sopas, cremas y entrantes (5 recetas)"]

    # First recipe section keeps R-01/R-02; the second continues R-03/R-04.
    assert "## R-01. Porras rápidas" in desayunos
    assert "## R-02. Tostada de revuelto" in desayunos
    assert "## R-03 · Crema de calabaza" in sopas
    assert "## R-04 · Sopa de lentejas" in sopas


def test_in_section_references_use_the_section_mapping():
    result = assemble_product(_state())
    bodies = _bodies(result)

    # Desayunos mapping is identity (R-01 stays R-01).
    assert "(R-01)" in bodies["Desayunos y arranques de día (4 recetas)"]
    # Sopas restarts locally at R-01; its in-section prose reference must
    # follow the header it points at (R-01 -> R-03), not stay ambiguous.
    assert "(R-03)" in bodies["Sopas, cremas y entrantes (5 recetas)"]
    assert "(R-01)" not in bodies["Sopas, cremas y entrantes (5 recetas)"]


def test_method_bold_headers_move_out_of_the_recipe_namespace():
    result = assemble_product(_state())
    methods = _bodies(result)["Métodos base: caldos y sofritos"]

    assert "**P-01 Caldo de verduras base**" in methods
    assert "**P-02 Sofrito base**" in methods
    assert "**R-01" not in methods


def test_cross_reference_sections_keep_their_references():
    result = assemble_product(_state())
    bodies = _bodies(result)

    # Sections without recipe headers reference the global scheme verbatim.
    assert "R-01 a R-04" in bodies["Bienvenida y cómo usar este recetario"]
    assert "desayuno R-01, comida R-02" in bodies["Plan de semana: organiza 7 días"]


def test_declared_recipe_count_mismatch_is_flagged_honestly():
    result = assemble_product(_state())  # 4 declared headers vs 25 promised

    warnings = result["product"]["warnings"]
    assert any("4" in w and "25" in w for w in warnings)


def test_declared_count_matching_promised_has_no_count_warning():
    state = _state()
    state["spec"]["first_version"] = "4 recetas"
    result = assemble_product(state)

    warnings = result["product"]["warnings"]
    assert not any("recetas numeradas" in w for w in warnings)


def test_sections_without_recipe_headers_are_untouched():
    state = _state(
        sections=[
            {"title": "Introduccion", "body": "Bienvenida R-01 a R-05"},
            {"title": "Recetas", "body": "R-06 ... R-25"},
            {"title": "Anexos", "body": "Index R-01..R-25"},
        ]
    )
    result = assemble_product(state)
    bodies = _bodies(result)

    assert bodies["Introduccion"] == "Bienvenida R-01 a R-05"
    assert bodies["Recetas"] == "R-06 ... R-25"
    assert bodies["Anexos"] == "Index R-01..R-25"
    # No recipe headers -> no declared-count warning (guard for non-recipe products).
    assert not any("recetas numeradas" in w for w in result["product"]["warnings"])


def test_renumbering_does_not_mutate_the_input_state():
    state = _state()
    original = {s["title"]: s["body"] for s in state["sections"]}
    assemble_product(state)

    assert {s["title"]: s["body"] for s in state["sections"]} == original


# --- S6 (odd/tasks/executor-quality-wave-2.md): robust recipe-header detection ---


def test_triple_hash_recipe_headers_are_detected_and_renumbered():
    """S6: '### R-NN' headers used to evade detection (only literal '## R-NN'
    counted), leaving their numbering and in-section references unrenumbered."""
    state = _state(
        sections=[
            {
                "title": "Desayunos",
                "body": (
                    "--- ### R-01. Porras rápidas de masa express **Tiempo:** 30 minutos "
                    "--- ### R-02. Tostada de revuelto de tofu **Tiempo:** 15 minutos"
                ),
            },
            {
                "title": "Sopas",
                "body": (
                    "--- ### R-01 · Crema de calabaza La olla grande "
                    "--- ### R-02 · Sopa de lentejas rojas"
                ),
            },
        ]
    )
    result = assemble_product(state)
    bodies = _bodies(result)

    # First recipe section keeps R-01/R-02; the second continues R-03/R-04.
    assert "### R-01. Porras" in bodies["Desayunos"]
    assert "### R-02. Tostada" in bodies["Desayunos"]
    assert "### R-03 · Crema" in bodies["Sopas"]
    assert "### R-04 · Sopa" in bodies["Sopas"]


def test_bold_recipe_headers_are_detected_and_renumbered():
    """S6: bold recipe headers ('**R-NN. Name**') used to evade detection too;
    they are renumbered like heading headers."""
    state = _state(
        sections=[
            {
                "title": "Desayunos",
                "body": "**R-01. Porras** Tiempo 30 minutos. **R-02. Tostada** Tiempo 15 minutos.",
            },
            {
                "title": "Sopas",
                "body": "**R-01. Crema** La olla grande. **R-02. Sopa** Lentejas rojas.",
            },
        ]
    )
    result = assemble_product(state)
    bodies = _bodies(result)

    assert "**R-01. Porras**" in bodies["Desayunos"]
    assert "**R-02. Tostada**" in bodies["Desayunos"]
    assert "**R-03. Crema**" in bodies["Sopas"]
    assert "**R-04. Sopa**" in bodies["Sopas"]


def test_detection_and_rewrite_share_the_same_digit_range():
    """S6: detection allowed 4-digit ids while rewrite tokens allowed only 3;
    R-0001 headers must be detected, renumbered and their in-section references
    rewritten with the same width."""
    state = _state(
        spec={
            "title": "Recetario",
            "outline": ["Desayunos", "Sopas"],
            "first_version": "2000 recetas",
        },
        sections=[
            {"title": "Desayunos", "body": "## R-0001. Porras rápidas la masa (R-0001) se fríe"},
            {"title": "Sopas", "body": "## R-0001 · Crema de calabaza seguimos la base (R-0001)"},
        ],
    )
    result = assemble_product(state)
    bodies = _bodies(result)

    assert "## R-0001. Porras" in bodies["Desayunos"]
    assert "(R-0001)" in bodies["Desayunos"]
    # The second section continues the global scheme with the same 4-digit width.
    assert "## R-0002 · Crema" in bodies["Sopas"]
    assert "(R-0002)" in bodies["Sopas"]
    assert "(R-0001)" not in bodies["Sopas"]