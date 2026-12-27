import re

from langchain_core.runnables import RunnableConfig

from app.graph.executor.state import ExecutorState, report_node_progress

_RECIPE_ID_RE = re.compile(r"\bR-(\d{1,4})\b")
_RECIPE_HEADER_ID_RE = re.compile(r"##\s*R-(\d{1,3})")
_RECIPE_TOKEN_RE = re.compile(r"\bR-(\d{1,3})\b")
_METHOD_HEADER_RE = re.compile(r"\*\*R-(\d{1,3})")
_COUNT_RE = re.compile(r"\d+")


def promised_recipe_count(spec):
    """Extract the promised recipe count from the spec first_version.

    Returns None when the spec does not promise a numeric count (e.g. "25 recetas" -> 25).
    Shared by the content generator (prompt) and the assembler (validation) so both
    agree on the same number. See odd/tasks/executor-quality-hardening.md S2/T2.
    """
    match = _COUNT_RE.search(str(spec.get("first_version") or ""))
    return int(match.group(0)) if match else None


def _renumber_recipes(sections, promised):
    """Deterministic global renumbering of recipe headers (S5/T7).

    Recipe sections declare recipes with markdown headers ('## R-NN', possibly
    preceded by '--- '). Their headers are renumbered consecutively R-01..R-NN
    in outline order, and every R-NN token inside a recipe section is rewritten
    with that section's old->new mapping in a single pass (new ids never cascade
    into other old ids). Non-recipe sections keep their R-NN references
    untouched: they point at the global recipe scheme. Bold 'R-NN' headers in
    non-recipe sections (base preparations such as methods) are renamed to
    'P-NN' so they stop colliding with recipe ids. Heuristic note: a bold
    'R-NN' header in a non-recipe section is treated as a preparation, not a
    recipe reference.

    Returns (sections, declared_count) with copied section dicts; the input is
    not mutated. Without any recipe header the sections are returned unchanged
    and declared_count is 0 (guard for non-recipe products).
    """
    recipe_sections = {
        id(s) for s in sections if _RECIPE_HEADER_ID_RE.search(s.get("body") or "")
    }
    if not recipe_sections:
        return [dict(s) for s in sections], 0

    width = max(2, len(str(promised))) if promised else 2
    next_id = 1
    declared = 0
    out = []
    for section in sections:
        body = section.get("body") or ""
        new_section = dict(section)
        if id(section) in recipe_sections:
            old_ids = list(dict.fromkeys(int(m) for m in _RECIPE_HEADER_ID_RE.findall(body)))
            mapping = {}
            for old in old_ids:
                mapping[f"R-{old:0{width}d}"] = f"R-{next_id:0{width}d}"
                next_id += 1
            declared += len(mapping)
            body = _RECIPE_TOKEN_RE.sub(lambda m: mapping.get(m.group(0), m.group(0)), body)
        elif _METHOD_HEADER_RE.search(body):
            body = _METHOD_HEADER_RE.sub(lambda m: f"**P-{m.group(1)}", body)
        new_section["body"] = body
        out.append(new_section)
    return out, declared


def _validate_content(spec, sections, declared_recipes=0):
    """Coherence checks between spec and generated content (S2/T2, S5/T7).

    Honest degradation: violations become warnings on the product instead of
    fabricating content. Checks:
    - every outline section has generated content;
    - no recipe id (R-NN) referenced outside the promised count range;
    - the number of declared recipe headers matches the promised count.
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
        if declared_recipes and declared_recipes != promised:
            warnings.append(
                f"el contenido declara {declared_recipes} recetas numeradas; "
                f"el brief promete {promised}"
            )

    return warnings


def assemble_product(state: ExecutorState, config: RunnableConfig | None = None) -> dict:
    """Combine spec + generated content into the immutable product artifact.

    S3 (odd/tasks/executor-high-impact.md): records itself as current_node at start
    via the injected progress_reporter (best-effort; never interrupts the run).
    """
    report_node_progress(config, "assemble_product")
    spec = state.get("spec") or {}
    sections = state.get("sections") or []
    errors = state.get("errors") or []

    sections, declared_recipes = _renumber_recipes(sections, promised_recipe_count(spec))
    warnings = (state.get("warnings") or []) + _validate_content(spec, sections, declared_recipes)

    product = {
        "spec": spec,
        "content": sections,
        "metadata": {
            "executor_id": state.get("executor_id"),
            "generated_sections": len(sections),
            "promised_recipe_count": promised_recipe_count(spec),
            "declared_recipe_count": declared_recipes or None,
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