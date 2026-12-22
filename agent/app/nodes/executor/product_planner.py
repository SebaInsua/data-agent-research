import json

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.graph.executor.state import ExecutorState
from app.services.executor_llm_service import call_executor_model


def _derive_spec(brief):
    """Deterministic spec base derived from the brief (no model needed)."""
    concept = brief.get("concept") or {}
    mvp = brief.get("mvp_scope") or {}
    return {
        "title": concept.get("title_stem") or "",
        "product_type": concept.get("product_type") or "",
        "marketplace": concept.get("marketplace"),
        "niche": concept.get("niche"),
        "audience": brief.get("audience"),
        "value_prop": brief.get("differentiation") or brief.get("objective"),
        "format": mvp.get("format"),
        "first_version": mvp.get("first_version"),
        "success_criteria": brief.get("success_criteria"),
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