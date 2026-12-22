"""Tests for the executor section-body sanitizer (prerequisite for the PDF product).

``_sanitize_body`` must strip non-Latin contamination but PRESERVE newlines so the
markdown block structure (headings, lists, horizontal rules) survives into the
product artifact and renders correctly. It originally collapsed every newline
(``" ".join(cleaned.split())``), flattening each body into one line.
"""

from app.nodes.executor.content_generator import _sanitize_body


def test_preserves_newlines_and_markdown_structure():
    body = "## Título\n\nPrimer párrafo.\n\n- item uno\n- item dos"
    assert _sanitize_body(body) == body


def test_collapses_runs_of_spaces_and_tabs_within_lines():
    assert _sanitize_body("Muchos    espacios\taquí.") == "Muchos espacios aquí."


def test_collapses_consecutive_blank_lines_to_one():
    assert _sanitize_body("Línea uno\n\n\n\nLínea dos") == "Línea uno\n\nLínea dos"


def test_strips_foreign_scripts_but_keeps_structure():
    assert _sanitize_body("1包 pan rallado\n## Receta") == "1 pan rallado\n## Receta"