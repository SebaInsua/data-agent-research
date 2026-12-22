import json

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.graph.executor.state import ExecutorState
from app.nodes.executor.assemble_product import promised_recipe_count
from app.services.executor_llm_service import call_executor_model


def _derive_product_type(concept, mvp):
    """product_type: explicit brief value, else derived from the format.

    Job 2daa4c6f produced product_type "" because the brief carried no
    product_type; the format (e.g. "pdf") is an honest fallback (S3/T3).
    """
    explicit = str(concept.get("product_type") or "").strip()
    if explicit:
        return explicit
    fmt = str(mvp.get("format") or "").strip()
    if fmt:
        return f"guia_{fmt}"
    return "digital_product"


def _derive_value_prop(brief, concept, mvp):
    """value_prop: explicit brief value, else a sentence derived from the brief.

    Built from niche, audience, tone, format and first_version (S3/T3), never
    fabricated market claims.
    """
    explicit = brief.get("differentiation") or brief.get("objective")
    if explicit:
        return explicit
    niche = str(concept.get("niche") or "").strip()
    audience = str(brief.get("audience") or "").strip()
    tone = str(brief.get("tone") or concept.get("tone") or "").strip()
    fmt = str(mvp.get("format") or "").strip()
    first_version = str(mvp.get("first_version") or "").strip()

    subject = str(concept.get("title_stem") or "").strip()
    if not subject:
        subject = f"producto de {niche}" if niche else "producto digital"

    sentence = subject
    if first_version:
        sentence += f" con {first_version}"
    if audience:
        sentence += f" para {audience}"
    qualifiers = []
    if tone:
        qualifiers.append(f"tono {tone}")
    if fmt:
        qualifiers.append(f"formato {fmt}")
    if qualifiers:
        sentence += ", en " + " y ".join(qualifiers)
    return sentence + "."


def _derive_success_criteria(brief, concept, mvp):
    """success_criteria: explicit brief value, else criteria derived from the brief.

    Anchored to the promised first_version count (shared with the assembler so
    both agree on the number) plus audience, tone and format (S3/T3).
    """
    explicit = brief.get("success_criteria")
    if explicit:
        return explicit
    first_version = str(mvp.get("first_version") or "").strip()
    promised = promised_recipe_count({"first_version": first_version})
    criteria = []
    if promised:
        criteria.append(f"La primera version contiene las {promised} unidades prometidas en el brief.")
    elif first_version:
        criteria.append(f"La primera version cumple el alcance '{first_version}' del brief.")
    else:
        criteria.append("La primera version cumple el alcance minimo definido en el brief.")
    audience = str(brief.get("audience") or "").strip()
    if audience:
        criteria.append(f"El contenido resuelve la necesidad de {audience}.")
    tone = str(brief.get("tone") or concept.get("tone") or "").strip()
    if tone:
        criteria.append(f"Todo el contenido se mantiene en tono {tone}.")
    fmt = str(mvp.get("format") or "").strip()
    if fmt:
        criteria.append(f"El producto es coherente y utilizable en formato {fmt}.")
    return criteria


def _derive_spec(brief):
    """Deterministic spec base derived from the brief (no model needed)."""
    concept = brief.get("concept") or {}
    mvp = brief.get("mvp_scope") or {}
    return {
        "title": concept.get("title_stem") or "",
        "product_type": _derive_product_type(concept, mvp),
        "marketplace": concept.get("marketplace"),
        "niche": concept.get("niche"),
        "audience": brief.get("audience"),
        "value_prop": _derive_value_prop(brief, concept, mvp),
        "format": mvp.get("format"),
        "first_version": mvp.get("first_version"),
        "success_criteria": _derive_success_criteria(brief, concept, mvp),
        "price_band": brief.get("price_band"),
        "provenance": brief.get("provenance"),
    }


def _fallback_outline(brief):
    """Deterministic outline derived from the brief when the model is unavailable."""
    mvp = brief.get("mvp_scope") or {}
    first_version = mvp.get("first_version")
    return [
        "Introduccion y propuesta de valor",
        first_version or "Contenido principal",
        "Como usar el producto",
        "Precio y lanzamiento",
    ]


_ALLOWED_TITLE_CHARS = set(
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789"
    "áéíóúüñÁÉÍÓÚÜÑ"
    " :;,.()/%&+-?!¡¿#\t"
    "'\""
)


def _sanitize_title(title):
    """Drop characters the model sometimes emits outside Latin/Spanish (e.g. Cyrillic or
    CJK tokens) and collapse whitespace, so artifact titles stay readable."""
    cleaned = "".join(ch for ch in str(title) if ch in _ALLOWED_TITLE_CHARS)
    return " ".join(cleaned.split())


def _propose_outline(brief):
    """Ask the model for an outline; degrade to a brief-derived outline honestly."""
    max_sections = max(1, get_settings().EXECUTOR_MAX_OUTLINE_SECTIONS)
    prompt = (
        f"Propone un outline de como maximo {max_sections} capitulos para este producto digital. "
        'Responde SOLO con JSON: {"outline": ["titulo", ...]}. '
        f"Basic: {json.dumps(brief, ensure_ascii=False)}"
    )
    try:
        raw = call_executor_model(
            [{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        data = json.loads(raw)
        outline = data.get("outline")
        if isinstance(outline, list) and outline:
            return [_sanitize_title(item) for item in outline][:max_sections], "llm"
    except (ServiceUnavailableError, json.JSONDecodeError, TypeError, ValueError):
        pass
    return [_sanitize_title(item) for item in _fallback_outline(brief)][:max_sections], "derived"


def product_planner(state: ExecutorState) -> dict:
    """Build the product spec from the brief, enriching the outline with the model."""
    brief = state.get("brief") or {}
    spec = _derive_spec(brief)
    outline, source = _propose_outline(brief)
    spec["outline"] = outline
    spec["outline_source"] = source
    return {"spec": spec}