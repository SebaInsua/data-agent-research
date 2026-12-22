from concurrent.futures import ThreadPoolExecutor

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.graph.executor.state import ExecutorState
from app.services.executor_llm_service import call_executor_model


def _draft_section(spec, chapter_title):
    prompt = (
        f"Redacta la seccion '{chapter_title}' del producto digital "
        f"'{spec.get('title')}' dirigido a {spec.get('audience')}. "
        "Devuelve solo el texto de la seccion."
    )
    return call_executor_model([{"role": "user", "content": prompt}])


def content_generator(state: ExecutorState) -> dict:
    """Draft each outline chapter with the model, concurrently. Never fabricate a failed section."""
    spec = state.get("spec") or {}
    outline = spec.get("outline") or []

    max_workers = max(1, get_settings().EXECUTOR_CONTENT_CONCURRENCY)

    def draft(chapter):
        try:
            body = _draft_section(spec, chapter)
            return (True, chapter, body)
        except ServiceUnavailableError as exc:
            return (False, chapter, str(exc))

    # executor.map preserva el orden del outline; las secciones corren en paralelo.
    results = []
    if outline:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            results = list(executor.map(draft, outline))

    sections = []
    errors = []
    for ok, chapter, payload in results:
        if ok:
            sections.append({"title": chapter, "body": payload})
        else:
            errors.append(f"no se pudo redactar la seccion '{chapter}': {payload}")

    return {"sections": sections, "errors": errors}