import re

from app.graph.executor.state import ExecutorState

_RECIPE_ID_RE = re.compile(r"\bR-(\d{1,4})\b")
_COUNT_RE = re.compile(r"\d+")


def promised_recipe_count(spec):
    """Extract the promised recipe count from the spec first_version.

    Returns None when the spec does not promise a numeric count (e.g. "25 recetas" -> 25).
    Shared by the content generator (prompt) and the assembler (validation) so both
    agree on the same number. See odd/tasks/executor-quality-hardening.md S2/T2.
    """
    match = _COUNT_RE.search(str(spec.get("first_version") or ""))
    return int(match.group(0)) if match else None


def _validate_content(spec, sections):
    """Coherence checks between spec and generated content (S2/T2).

    Honest degradation: violations become warnings on the product instead of
    fabricating content. Checks:
    - every outline section has generated content;
    - no recipe id (R-NN) referenced outside the promised count range.
    """
    warnings = []

    outline = spec.get("outline") or []
    generated_titles = {section.get("title") for section in sections}
    for title in outline:
        if title not in generated_titles:
            warnings.append(f"la seccion del outline '{title}' no tiene contenido generado")

    promised = promised_recipe_count(spec)
    if promised:
        width = max(2, len(str(promised)))
        referenced = set()
        for section in sections:
            referenced.update(int(m) for m in _RECIPE_ID_RE.findall(section.get("body") or ""))
        out_of_range = sorted(n for n in referenced if n < 1 or n > promised)
        if out_of_range:
            listed = ", ".join(f"R-{n:0{width}d}" for n in out_of_range)
            warnings.append(
                f"el contenido referencia recetas fuera del conteo prometido ({promised}): {listed}"
            )

    return warnings


def assemble_product(state: ExecutorState) -> dict:
    """Combine spec + generated content into the immutable product artifact."""
    spec = state.get("spec") or {}
    sections = state.get("sections") or []
    errors = state.get("errors") or []

    warnings = (state.get("warnings") or []) + _validate_content(spec, sections)

    product = {
        "spec": spec,
        "content": sections,
        "metadata": {
            "executor_id": state.get("executor_id"),
            "generated_sections": len(sections),
            "promised_recipe_count": promised_recipe_count(spec),
        },
        "provenance": {
            "spec": "derived",
            "outline": spec.get("outline_source"),
            "content": "generated",
            "brief_provenance": spec.get("provenance"),
        },
        "warnings": warnings,
        "errors": errors,
    }

    # Honest outcome: no generated content means no product was delivered.
    status = "succeeded" if sections else "failed"
    return {"product": product, "status": status}