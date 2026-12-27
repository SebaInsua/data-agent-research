import re
import time
from concurrent.futures import ThreadPoolExecutor

from langchain_core.runnables import RunnableConfig

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.graph.executor.state import ExecutorState, report_node_progress
from app.nodes.executor.assemble_product import promised_recipe_count
from app.services.executor_llm_service import call_executor_model

# Characters from scripts that never legitimately appear in Spanish product text
# (CJK ideographs, hiragana, katakana, hangul). Observed contamination: "1包 pan rallado".
# Sentinel for a section that a lifecycle stop (T2/S2) prevented from starting.
_SKIPPED = "skipped"

_FOREIGN_SCRIPT_RE = re.compile(
    "[\u3040-\u30FF\u3400-\u4DBF\u4E00-\u9FFF\uAC00-\uD7AF\uF900-\uFAFF]"
)

# Adjacent identical words of 4+ letters on the same line are almost always a generation
# error ("comidas comidas"); collapse to one. Short repeats ("no no", "ay ay") can be
# legitimate emphasis, so words under 4 characters are left alone.
_DOUBLED_WORD_RE = re.compile(r"\b(\w{4,})[ \t]+\1\b", re.IGNORECASE)


def _collapse_doubled_words(text):
    """Collapse adjacent duplicated words (4+ letters) until stable; case-preserving."""
    previous = None
    while previous != text:
        previous = text
        text = _DOUBLED_WORD_RE.sub(lambda m: m.group(1), text)
    return text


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
    lines = [
        _collapse_doubled_words(re.sub(r"[ \t]+", " ", line).strip())
        for line in cleaned.split("\n")
    ]
    normalized = []
    previous_blank = False
    for line in lines:
        is_blank = not line
        if is_blank and previous_blank:
            continue
        normalized.append(line)
        previous_blank = is_blank
    return "\n".join(normalized)


def _error_detail(exc):
    """Human-readable error detail with its type, for honest section error records."""
    return f"{type(exc).__name__}: {exc}"


def _draft_section_prompt(spec, chapter_title, element=None):
    """Build the drafting prompt with coherence (S2) and language (S4) guardrails.

    When ``element`` is given the section is a planned format element (purpose-aware
    formatting, odd/tasks/purpose-aware-product-formatting.md S1/S2): the prompt
    carries per-element instructions on top of the shared guardrails.
    """
    parts = [
        f"Redacta la seccion '{chapter_title}' del producto digital "
        f"'{spec.get('title')}' dirigido a {spec.get('audience')}. "
        "Escribe todo el texto en espanol correcto y natural: nada de chino, "
        "catalan ni ingles sueltos, ni caracteres fuera del alfabeto latin, ni erratas. "
        "Ajustate estrictamente al titulo de la seccion: no describas estructuras "
        "o capitulos que no correspondan a ella. "
        "Devuelve solo el texto de la seccion.",
    ]
    if element:
        element_type = " ".join(str(element.get("type") or "").split())
        topic = " ".join(str(element.get("topic") or "").split())
        instruction = f"Esta seccion es un bloque de formato de tipo '{element_type}' del plan de producto"
        if topic:
            instruction += f" sobre '{topic}'"
        instruction += (
            ". Redacta solo contenido verosimil y util de ese tipo; no inventes "
            "datos, cifras ni promesas que el brief no sustente."
        )
        parts.append(instruction)
    promised = promised_recipe_count(spec)
    if promised:
        width = max(2, len(str(promised)))
        parts.append(
            f"El producto promete {promised} recetas. Numera cada receta de forma global "
            f"como R-01 hasta R-{promised:0{width}d}, consecutivas y sin saltos, y no "
            "menciones nunca un numero de receta fuera de ese rango."
        )
    return " ".join(parts)


def _draft_section(spec, chapter_title, element=None):
    prompt = _draft_section_prompt(spec, chapter_title, element)
    return call_executor_model([{"role": "user", "content": prompt}])


def _draft_with_retry(spec, chapter_title, settings, element=None):
    """Draft one section, retrying transient model failures with exponential backoff.

    S1/T1 (odd/tasks/executor-quality-hardening.md): a single Strata timeout must not
    drop an outline section; only after all attempts fail is the section reported.

    T1 (odd/tasks/executor-high-impact.md, S1): no exception may escape this function.
    ServiceUnavailableError is the transient class (the LLM client wraps timeouts,
    connection errors and malformed responses into it) and keeps the existing backoff
    policy. Any other exception is deterministic (JSON/parse errors, client bugs):
    retrying cannot help, so it is recorded immediately as THIS section's error with
    its type and detail; sibling sections stay intact.
    """
    attempts = max(1, settings.EXECUTOR_CONTENT_MAX_ATTEMPTS)
    backoff_base = settings.EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            return (True, chapter_title, _draft_section(spec, chapter_title, element))
        except ServiceUnavailableError as exc:
            last_error = str(exc)
            if attempt < attempts:
                time.sleep(backoff_base * (2 ** (attempt - 1)))
        except Exception as exc:
            return (False, chapter_title, _error_detail(exc))
    return (False, chapter_title, last_error)


# Recipe-id tokens must survive proofreading untouched: the assembler validates them
# against the promised count (assemble_product._validate_content), so a proofread that
# perturbs them would corrupt the artifact. \bR-(\d{1,3})\b matches the R-NN scheme.
_RECIPE_TOKEN_RE = re.compile(r"\bR-(\d{1,3})\b")


def _recipe_token_signature(text):
    return sorted(set(_RECIPE_TOKEN_RE.findall(str(text))))


def _proofread_prompt(chapter_title, body):
    """Best-effort typo/grammar correction that must not alter structure or recipe ids."""
    return (
        f"Corregi unicamente erratas de ortografia, tildacion y gramatica del texto de la "
        f"seccion '{chapter_title}' de un producto digital en espanol. "
        "Quita tambien cualquier palabra suelta en ingles u otro idioma extranjero que este "
        "fuera de lugar, y corrige las palabras que se duplicaron por error. "
        "NO cambies la estructura: conserva identicos todos los titulos, listas, saltos de "
        "linea y identificadores de receta (R-NN). NO agregues ni elimines contenido que "
        "aporte informacion, no reformules ideas: solo escribe correctamente las palabras. "
        "Devuelve solo el texto corregido, sin comentarios.\n\n" + body
    )


def _proofread_body(chapter_title, body, settings):
    """Run one best-effort LLM proofread pass over a drafted section body.

    Honest degradation: if the model is unavailable, returns empty text, or perturbs the
    recipe-id tokens, the original drafted body is kept unchanged. This reduces typos
    without ever risking the artifact's structural validation.

    T1 (odd/tasks/executor-high-impact.md, S1): a proofread failure must never kill the
    graph. ServiceUnavailableError keeps the existing retry/backoff and silently keeps
    the draft (previous behavior). Any other exception keeps the draft and returns a
    warning recording the proofread failure with its type and detail, so the section
    survives with its drafted body.

    Returns (body, warning) with ``warning`` None when no proofread error occurred.
    """
    attempts = max(1, settings.EXECUTOR_CONTENT_MAX_ATTEMPTS)
    backoff_base = settings.EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS
    for attempt in range(1, attempts + 1):
        try:
            corrected = call_executor_model(
                [{"role": "user", "content": _proofread_prompt(chapter_title, body)}]
            )
        except ServiceUnavailableError:
            if attempt < attempts:
                time.sleep(backoff_base * (2 ** (attempt - 1)))
            continue
        except Exception as exc:
            warning = (
                f"el proofreading de la seccion '{chapter_title}' fallo "
                f"({_error_detail(exc)}); se conservo el borrador"
            )
            return body, warning
        corrected = str(corrected or "")
        if not corrected.strip():
            return body, None
        if _recipe_token_signature(corrected) != _recipe_token_signature(body):
            return body, None
        return corrected, None
    return body, None


def _draft_and_proofread(spec, chapter_title, settings, element=None):
    """Draft one section, sanitize it, then proofread it. Both stages degrade honestly.

    When EXECUTOR_PROOFREAD_ENABLED is false the correction pass is skipped entirely and the
    sanitized draft is returned as-is (A/B switch: halves the generator's LLM calls).

    Returns (ok, chapter, payload, warning): ``warning`` is None except when the
    proofread failed with a non-transient error and the draft was kept (T1/S1).
    """
    ok, chapter, payload = _draft_with_retry(spec, chapter_title, settings, element)
    if not ok:
        return (False, chapter, payload, None)
    cleaned = _sanitize_body(payload)
    if not settings.EXECUTOR_PROOFREAD_ENABLED:
        return (True, chapter, cleaned, None)
    body, warning = _proofread_body(chapter_title, cleaned, settings)
    return (True, chapter, body, warning)


def _element_block_title(element):
    """Block title for a planned format element: '<type>: <topic>' (type alone if no topic)."""
    element_type = " ".join(str(element.get("type") or "").split())
    topic = " ".join(str(element.get("topic") or "").split())
    return f"{element_type}: {topic}" if topic else element_type


def content_generator(state: ExecutorState, config: RunnableConfig | None = None) -> dict:
    """Draft each outline chapter with the model, concurrently. Never fabricate a failed section.

    Planned format elements (purpose-aware formatting, S1/S2) are drafted the same way
    and rendered as content blocks appended to the sections pipeline; malformed entries
    are skipped and failed elements degrade honestly (no fabrication).

    T1 (odd/tasks/executor-high-impact.md, S1): no section error escapes this node.
    A failing section (draft or proofread) is recorded in ``errors`` (plain strings,
    as assemble_product consumes) without touching its siblings; proofread failures
    keep the drafted body and surface as ``warnings`` merged with any pre-existing
    state warnings (the state key has no reducer, so brief warnings must be carried).

    T2 (odd/tasks/executor-high-impact.md, S2): the worker may pass a ``lifecycle_check``
    callable through the graph config. At each section boundary (job start inside the
    map loop) it is consulted; a stop reason ('cancelled' / 'deadline_exceeded') means
    this section is NOT started — no LLM call, no section, no error (a lifecycle stop
    is not a section failure). Sections already in flight complete, because jobs are
    pre-submitted to the ThreadPoolExecutor and an in-flight LLM call cannot be
    interrupted. The stop reason itself is recorded by the worker's closure, not here.

    S3 (odd/tasks/executor-high-impact.md): records itself as current_node at start
    via the injected progress_reporter (best-effort; never interrupts the run).
    """
    report_node_progress(config, "content_generator")
    lifecycle_check = None
    if config:
        lifecycle_check = (config.get("configurable") or {}).get("lifecycle_check")

    spec = state.get("spec") or {}
    outline = spec.get("outline") or []
    format_elements = [
        element for element in (spec.get("format_elements") or [])
        if isinstance(element, dict) and str(element.get("type") or "").strip()
    ]
    settings = get_settings()

    max_workers = max(1, settings.EXECUTOR_CONTENT_CONCURRENCY)

    # Outline sections first, then the planned format elements as blocks; executor.map
    # preserves order, and draft + proofreading run concurrently per job.
    jobs = [("section", title) for title in outline] + [("element", element) for element in format_elements]

    def _run_job(job):
        kind, payload = job
        title = payload if kind == "section" else _element_block_title(payload)
        # Section boundary (T2/S2): a lifecycle stop means this section is never started.
        if lifecycle_check is not None and lifecycle_check():
            return (_SKIPPED, title, None, None)
        try:
            if kind == "section":
                return _draft_and_proofread(spec, payload, settings)
            return _draft_and_proofread(spec, _element_block_title(payload), settings, element=payload)
        except Exception as exc:
            # Last-resort guard (T1/S1): nothing may escape executor.map; the job is
            # recorded as this section's/element's error instead of killing the graph.
            return (False, title, _error_detail(exc), None)

    results = []
    if jobs:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            results = list(executor.map(_run_job, jobs))

    sections = []
    errors = []
    # 'warnings' has no state reducer: return the pre-existing warnings (brief
    # inheritance) plus this node's new proofread warnings, never overwrite them.
    warnings = list(state.get("warnings") or [])
    for (kind, _payload), (ok, chapter, payload, warning) in zip(jobs, results):
        if ok == _SKIPPED:
            # T2/S2: lifecycle stopped before this section started; not a section error.
            continue
        if ok:
            sections.append({"title": chapter, "body": _sanitize_body(payload)})
            if warning:
                warnings.append(warning)
        else:
            what = "la seccion" if kind == "section" else "el bloque de formato"
            errors.append(f"no se pudo redactar {what} '{chapter}': {payload}")

    return {"sections": sections, "errors": errors, "warnings": warnings}