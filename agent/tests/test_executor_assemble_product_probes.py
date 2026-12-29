"""Independent-verifier probes for S2 of odd/tasks/executor-section-retry.md.

Regex boundary probes from the verification report (task my7xcoat-t-6cjv,
2026-12-28): plain-text header detection, case-scoping of the (?i:...) branch,
and the two-capture-group contract that content_generator._recipe_header_ids
reads. Deliberately separate from the writer's table-driven tests.
"""
from app.nodes.executor import assemble_product as ap


def test_probe_plain_headers_detected_with_ids():
    assert ap._recipe_header_ids("RECETAS r-07: x") == [7]
    assert ap._recipe_header_ids("   R-02 - x") == [2]
    assert ap._recipe_header_ids("R-01 - X\nR-08: Y\nR-12 – Z") == [1, 8, 12]
    assert ap._recipe_header_ids("RECETA R-05: CREMOSO") == [5]


def test_probe_non_headers_not_detected():
    # Mid-sentence reference, second header on the same line, ellipsis range.
    assert ap._recipe_header_ids("La R-03 es rapida") == []
    assert ap._recipe_header_ids("R-01 - X y R-02 - Y") == [1]
    assert ap._recipe_header_ids("R-06 ... R-25") == []
    # Heading/bold forms stay case-sensitive (only the plain branch is (?i:)).
    assert ap._recipe_header_ids("## r-03. x") == []
    assert ap._recipe_header_ids("**r-04. x**") == []


def test_probe_capture_group_contract():
    """content_generator._recipe_header_ids reads int(group(1) or group(2)):
    heading matches land in group 1, bold/plain in group 2, the other None."""
    heading = ap._RECIPE_HEADER_ID_RE.search("## R-03. X")
    assert heading.group(1) == "03"
    assert heading.group(2) is None

    plain = ap._RECIPE_HEADER_ID_RE.search("R-01 - X")
    assert plain.group(1) is None
    assert plain.group(2) == "01"

    bold = ap._RECIPE_HEADER_ID_RE.search("**R-04. X**")
    assert bold.group(1) is None
    assert bold.group(2) == "04"