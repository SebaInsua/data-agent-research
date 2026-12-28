import re
from datetime import datetime, timezone

from langchain_core.runnables import RunnableConfig

from app.core.config import get_settings
from app.graph.executor.state import ExecutorState, report_node_progress

# S6 (odd/tasks/executor-quality-wave-2.md): detection and rewrite share one
# digit range (1-4) so the R- namespace is consistent end to end.
_RECIPE_ID_RE = re.compile(r"\bR-(\d{1,4})\b")
# Recipe headers: '##'/'###' headings, bold '**R-NN' headers formatted as
# recipe headers ('**R-NN. Name**', '**R-NN · Name**', ...), or plain-text
# header lines at line start ('R-NN - Name', 'R-NN: Name', optionally with a
# RECETA/RECETAS prefix, case-insensitive; S2 of
# odd/tasks/executor-section-retry.md — run 17 wrote plain headers none of
# the old alternatives matched, so declared_recipe_count came out null).
# Bare bold headers without a separator ('**R-NN Name**') are base
# preparations (see below). The dot separator refuses '..' so an ellipsis
# range placeholder ('R-06 ... R-25') is not a header. Heading/bold forms
# stay case-sensitive; only the plain-text branch is case-insensitive, via a
# scoped (?i:...) group and re.M for the line anchor. Ids land in group 1
# (heading) or group 2 (bold/plain), the two groups _recipe_header_ids and
# content_generator's gate read.
_RECIPE_HEADER_ID_RE = re.compile(
    r"#{2,3}\s*R-(\d{1,4})"
    r"|(?:\*\*\s*R-|(?i:^\s*(?:recetas?\s+)?R-))\s*(\d{1,4})\s*(?:(?!\.\.)[.:·—–-])",
    re.M,
)
_RECIPE_TOKEN_RE = re.compile(r"\bR-(\d{1,4})\b")
_METHOD_HEADER_RE = re.compile(r"\*\*R-(\d{1,4})")

# S7 (odd/tasks/executor-quality-wave-2.md): the promised count is anchored to a
# unit word (receta/unidad/plato and their English forms) adjacent to the number,
# in either order; a bare number (e.g. 'guia de 3 niveles') is not a count.
_UNIT_WORDS = r"recetas?|unidades?|platos?|recipes|units|dishes"
_COUNT_RE = re.compile(
    rf"\b(\d+)\s+(?:{_UNIT_WORDS})\b|\b(?:{_UNIT_WORDS})\s+(?:de\s+)?(\d+)\b",
    re.IGNORECASE,
)


def promised_recipe_count(spec):
    """Extract the promised recipe count from the spec first_version.

    Returns None when the spec does not promise a numeric count (e.g. "25 recetas" -> 25).
    S7 (odd/tasks/executor-quality-wave-2.md): the number must be adjacent to a
    unit word (receta/unidad/plato/recipe/unit/dish, Spanish and English); any
    other number (e.g. "guia de 3 niveles") does not promise a count.
    Shared by the content generator (prompt) and the assembler (validation) so both
    agree on the same number. See odd/tasks/executor-quality-hardening.md S2/T2.
    """
    match = _COUNT_RE.search(str(spec.get("first_version") or ""))
    if not match:
        return None
    return int(match.group(1) or match.group(2))


def _recipe_header_ids(body):
    """Distinct recipe-header ids in document order (##/### headings, bold
    recipe headers, or plain-text header lines; S6/S2 of
    odd/tasks/executor-section-retry.md), via the detection regex with one
    digit range."""
    ids = []
    for match in _RECIPE_HEADER_ID_RE.finditer(body):
        value = match.group(1) or match.group(2)
        ids.append(int(value))
    return list(dict.fromkeys(ids))


def _renumber_recipes(sections, promised):
    """Deterministic global renumbering of recipe headers (S5/T7).

    Recipe sections declare recipes with markdown headers ('## R-NN' or
    '### R-NN', possibly preceded by '--- ') or bold recipe headers
    ('**R-NN. Name**', S6); their headers are renumbered consecutively
    R-01..R-NN in outline order, and every R-NN token inside a recipe section
    is rewritten with that section's old->new mapping in a single pass (new ids
    never cascade into other old ids). Detection and rewrite share the same
    digit range (S6). Non-recipe sections keep their R-NN references untouched:
    they point at the global recipe scheme. Heuristic note (S6): a bold 'R-NN'
    header WITH a separator ('R-NN.', 'R-NN ·', ...) is a recipe header; a bare
    bold 'R-NN Name' header in a non-recipe section is treated as a preparation
    (base preparations such as methods), renamed to 'P-NN' so it stops colliding
    with recipe ids.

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
            old_ids = _recipe_header_ids(body)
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

    S8 (odd/tasks/executor-quality-wave-2.md): provenance carries the LLM model
    (from config), the generation timestamp and honest section counters. At this
    point in the graph ``errors`` holds only the per-section failures recorded by
    content_generator (an invalid brief short-circuits before this node), so
    ``sections_failed`` is the error count; sections skipped by a lifecycle stop
    are counted as neither ok nor failed. No token counts: the executor LLM client
    returns only the content string and exposes no usage.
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
            "llm_model": get_settings().EXECUTOR_LLM_MODEL,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "sections_ok": len(sections),
            "sections_failed": len(errors),
        },
        "warnings": warnings,
        "errors": errors,
    }

    # Honest outcome: no generated content means no product was delivered.
    status = "succeeded" if sections else "failed"
    return {"product": product, "status": status}