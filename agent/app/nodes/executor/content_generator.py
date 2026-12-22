import re
import time
from concurrent.futures import ThreadPoolExecutor

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.graph.executor.state import ExecutorState
from app.nodes.executor.assemble_product import promised_recipe_count
from app.services.executor_llm_service import call_executor_model

# Characters from scripts that never legitimately appear in Spanish product text
# (CJK ideographs, hiragana, katakana, hangul). Observed contamination: "1包 pan rallado".
_FOREIGN_SCRIPT_RE = re.compile(
    "[\u3040-\u30FF\u3400-\u4DBF\u4E00-\u9FFF\uAC00-\uD7AF\uF900-\uFAFF]"
)


def _sanitize_body(text):
    """Deterministic S4/T4 cleanup of generated section text.

    Strips non-Latin script artifacts and normalizes whitespace while PRESERVING
    newlines, so the markdown block structure (headings, lists, horizontal rules)
    survives into the product artifact and renders correctly. Runs of spaces/tabs
    within a line collapse to a single space; consecutive blank lines collapse to
    at most one blank line. Latin-script contamination (foreign words, typos) is
    addressed by the prompt rules below; deterministic typo correction is not
    generalizable.

    History: this originally returned ``" ".join(cleaned.split())``, which collapsed
    every newline and flattened each section body into a single line, destroying the
    block structure the PDF product renderer relies on.
    """
    cleaned = _FOREIGN_SCRIPT_RE.sub("", str(text))
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.split("\n")]
    normalized = []
    previous_blank = False
    for line in lines:
        is_blank = not line
        if is_blank and previous_blank:
            continue
        normalized.append(line)
        previous_blank = is_blank
    return "\n".join(normalized)


def _draft_section_prompt(spec, chapter_title):
    """Build the drafting prompt with coherence (S2) and language (S4) guardrails."""
    parts = [
        f"Redacta la seccion '{chapter_title}' del producto digital "
        f"'{spec.get('title')}' dirigido a {spec.get('audience')}. "
        "Escribe todo el texto en espanol correcto y natural: nada de chino, "
        "catalan ni ingles sueltos, ni caracteres fuera del alfabeto latin, ni erratas. "
        "Ajustate estrictamente al titulo de la seccion: no describas estructuras "
        "o capitulos que no correspondan a ella. "
        "Devuelve solo el texto de la seccion.",
    ]
    promised = promised_recipe_count(spec)
    if promised:
        width = max(2, len(str(promised)))
        parts.append(
            f"El producto promete {promised} recetas. Numera cada receta de forma global "
            f"como R-01 hasta R-{promised:0{width}d}, consecutivas y sin saltos, y no "
            "menciones nunca un numero de receta fuera de ese rango."
        )
    return " ".join(parts)


def _draft_section(spec, chapter_title):
    prompt = _draft_section_prompt(spec, chapter_title)
    return call_executor_model([{"role": "user", "content": prompt}])


def _draft_with_retry(spec, chapter_title, settings):
    """Draft one section, retrying transient model failures with exponential backoff.

    S1/T1 (odd/tasks/executor-quality-hardening.md): a single Strata timeout must not
    drop an outline section; only after all attempts fail is the section reported.
    """
    attempts = max(1, settings.EXECUTOR_CONTENT_MAX_ATTEMPTS)
    backoff_base = settings.EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            return (True, chapter_title, _draft_section(spec, chapter_title))
        except ServiceUnavailableError as exc:
            last_error = str(exc)
            if attempt < attempts:
                time.sleep(backoff_base * (2 ** (attempt - 1)))
    return (False, chapter_title, last_error)


def content_generator(state: ExecutorState) -> dict:
    """Draft each outline chapter with the model, concurrently. Never fabricate a failed section."""
    spec = state.get("spec") or {}
    outline = spec.get("outline") or []
    settings = get_settings()

    max_workers = max(1, settings.EXECUTOR_CONTENT_CONCURRENCY)

    # executor.map preserva el orden del outline; las secciones corren en paralelo.
    results = []
    if outline:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            results = list(
                executor.map(lambda chapter: _draft_with_retry(spec, chapter, settings), outline)
            )

    sections = []
    errors = []
    for ok, chapter, payload in results:
        if ok:
            sections.append({"title": chapter, "body": _sanitize_body(payload)})
        else:
            errors.append(f"no se pudo redactar la seccion '{chapter}': {payload}")

    return {"sections": sections, "errors": errors}