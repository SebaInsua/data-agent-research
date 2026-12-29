import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from langchain_core.runnables import RunnableConfig

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.graph.executor.state import ExecutorState, report_node_progress
from app.nodes.executor.assemble_product import _RECIPE_HEADER_ID_RE, promised_recipe_count
from app.services.backoff import KIND_DETERMINISTIC, retry_with_backoff
from app.services.executor_llm_service import call_executor_model

# Sentinel for a section that a lifecycle stop (T2/S2) prevented from starting.
_SKIPPED = "skipped"

# Characters from scripts that never legitimately appear in Spanish product text
# (Greek, Cyrillic, CJK ideographs, hiragana, katakana, hangul). Observed contamination:
# "1包 pan rallado". S2 (odd/tasks/executor-quality-wave-2.md) extends the former
# CJK/hangul coverage with the Greek and Cyrillic ranges; CJK/hangul behavior is intact.
_FOREIGN_SCRIPT_RE = re.compile(
    "[\u0370-\u03FF\u0400-\u04FF\u3040-\u30FF\u3400-\u4DBF"
    "\u4E00-\u9FFF\uAC00-\uD7AF\uF900-\uFAFF]"
)

# Fallbacks mirroring the app/core/config.py defaults. The real Settings always defines
# these fields; getattr fallbacks keep minimal test doubles (fake settings objects that
# predate the wave-2/wave-3 fields) working instead of raising AttributeError.
_DEFAULT_MIN_SECTION_CHARS = 200
_DEFAULT_PROOFREAD_MIN_REMAINING_SECONDS = 120.0
_DEFAULT_PROOFREAD_RICH_MIN_REMAINING_SECONDS = 600.0
_DEFAULT_PROOFREAD_BUDGET_PER_SECTION = 240.0
_DEFAULT_GLOSSARY_WAVE_SIZE = 4
_DEFAULT_SECTION_STRUCTURED_OUTPUT = True

# S1 (odd/tasks/executor-section-retry.md): second pass for sections lost to transient
# service errors. The REAL default (config.py) is enabled=True with a 60.0s cooldown;
# the getattr fallback here is INERT (False) so settings doubles that predate the field
# (the existing SimpleNamespace fakes) keep the pre-retry behavior byte-identically.
_DEFAULT_SECTION_RETRY_ENABLED = False
_DEFAULT_SECTION_RETRY_COOLDOWN_SECONDS = 60.0


def _section_retry_enabled(settings):
    """Toggle of the section retry pass (S1); inert fallback for pre-field doubles."""
    return bool(getattr(settings, "EXECUTOR_SECTION_RETRY_ENABLED", _DEFAULT_SECTION_RETRY_ENABLED))


def _section_retry_cooldown_seconds(settings):
    """Cooldown slept ONCE before the retry pass (S1); mirrors the config.py default."""
    return float(getattr(
        settings, "EXECUTOR_SECTION_RETRY_COOLDOWN_SECONDS", _DEFAULT_SECTION_RETRY_COOLDOWN_SECONDS
    ))


def _lifecycle_stopped(lifecycle_check):
    """True when the lifecycle check currently signals a stop (None/absent = proceed).

    S1 (odd/tasks/executor-section-retry.md): the retry pass respects the lifecycle
    through this check only — no new deadline math (the worker closure already stops
    at the deadline).
    """
    if lifecycle_check is None:
        return False
    return bool(lifecycle_check())

# S6 (odd/tasks/executor-quality-stabilization.md, T6): per-type density minimums. The
# code defaults ARE the spec values (3000/1500) and are read with getattr so the fields
# can be configured from config.py by a sibling wave without this file needing it; an
# absent attribute means the spec default applies (enforcement is active by default).
_DEFAULT_MIN_RECIPE_SECTION_CHARS = 3000
_DEFAULT_MIN_SUPPORT_SECTION_CHARS = 1500

# Caps bounding the between-wave glossary extraction prompt (up to one wave of section
# bodies could be long; the extraction is a short auxiliary call, not a full re-read).
_GLOSSARY_BODY_CHAR_LIMIT = 1200
_GLOSSARY_TOTAL_CHAR_LIMIT = 4800
_GLOSSARY_ITEMS_PER_KEY = 8


class _InsufficientContentError(Exception):
    """S3 (odd/tasks/executor-quality-wave-2.md): a draft came back empty or below the
    configured minimum length. It is retried like a transient failure (the spec asks for
    the check 'con retry'); when every attempt stays short it is recorded as THIS
    section's error with its detail — never a silent success."""


class _DensityInsufficientError(_InsufficientContentError):
    """S6 (odd/tasks/executor-quality-stabilization.md, T6): a draft came back below the
    PER-TYPE density minimum (recipe chapter 3000 / support section 1500). It is a
    subclass of _InsufficientContentError so the existing retry policy catches it
    without touching the transient tuple; exhaustion degrades differently: the section
    SURVIVES with its content and an honest warning (the route of today), never lost."""


class _SectionOutputError(Exception):
    """S3 (odd/tasks/executor-quality-wave-3.md): a structured draft payload that is not
    a dict with a non-empty string 'body'. It is retried like a transient failure (the
    model can recover with a well-formed payload); when every attempt stays malformed it
    is recorded as THIS section's error with its detail — the same reporting shape as
    _InsufficientContentError, never a silent success."""


def _min_section_chars(settings):
    """Configurable draft minimum (S3); getattr fallback keeps pre-wave-2 doubles working."""
    return getattr(settings, "EXECUTOR_CONTENT_MIN_SECTION_CHARS", _DEFAULT_MIN_SECTION_CHARS)


def _min_recipe_section_chars(settings):
    """S6 (odd/tasks/executor-quality-stabilization.md, T6): minimum chars of a recipe
    chapter (a section declaring recipe headers). getattr fallback = spec default 3000:
    enforcement is active by default while config.py does not carry the field yet."""
    return getattr(
        settings, "EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS", _DEFAULT_MIN_RECIPE_SECTION_CHARS
    )


def _min_support_section_chars(settings):
    """S6 (T6): minimum chars of a support section (no recipe headers: intro, lists,
    guides, cover, format elements). getattr fallback = spec default 1500."""
    return getattr(
        settings, "EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS", _DEFAULT_MIN_SUPPORT_SECTION_CHARS
    )


def _proofread_min_remaining_seconds(settings):
    """Configurable proofread budget threshold (S1); same getattr fallback rationale."""
    return getattr(
        settings, "EXECUTOR_PROOFREAD_MIN_REMAINING_SECONDS",
        _DEFAULT_PROOFREAD_MIN_REMAINING_SECONDS,
    )


def _proofread_rich_min_remaining_seconds(settings):
    """S1 (odd/tasks/executor-quality-wave-3.md): rich-tier threshold; above it, one
    extra style-polish pass runs after the proofread. Same getattr fallback rationale."""
    return getattr(
        settings, "EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS",
        _DEFAULT_PROOFREAD_RICH_MIN_REMAINING_SECONDS,
    )


def _proofread_budget_per_section(settings):
    """S7 (odd/tasks/executor-quality-stabilization.md, T7): the proofread budget
    ALLOCATED per section (seconds). The tier decision (skip/basic/rich) comes from this
    allocation, not from the raw clock at the moment the section arrives. Same getattr
    fallback rationale: the fallback mirrors the config.py default (240.0)."""
    return float(getattr(
        settings, "EXECUTOR_PROOFREAD_BUDGET_PER_SECTION",
        _DEFAULT_PROOFREAD_BUDGET_PER_SECTION,
    ))


def _glossary_wave_size(settings):
    """S2 (odd/tasks/executor-quality-wave-3.md): sections run in waves of this size."""
    return getattr(settings, "EXECUTOR_GLOSSARY_WAVE_SIZE", _DEFAULT_GLOSSARY_WAVE_SIZE)


def _structured_output_enabled(settings):
    """S3 (odd/tasks/executor-quality-wave-3.md): structured {"body": ...} drafts."""
    return getattr(
        settings, "EXECUTOR_SECTION_STRUCTURED_OUTPUT", _DEFAULT_SECTION_STRUCTURED_OUTPUT
    )


def _parse_deadline_at(value):
    """Parse the configurable deadline (ISO string or datetime) to an aware datetime.

    S1 (odd/tasks/executor-quality-wave-2.md): the worker passes the execution deadline
    through the config channel. Returns None when absent or unparseable — no budget
    signal means no budget-based proofread skipping (backward compatible with configs
    that predate S1); the run never breaks on a bad deadline value.
    """
    if value is None:
        return None
    deadline = value
    if isinstance(deadline, str):
        try:
            deadline = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(deadline, datetime):
        return None
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    return deadline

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


def _draft_section_prompt(spec, chapter_title, element=None, glossary=None, recipe_hint=None, density_hint=None):
    """Build the drafting prompt with coherence (S2) and language (S4) guardrails.

    When ``element`` is given the section is a planned format element (purpose-aware
    formatting, odd/tasks/purpose-aware-product-formatting.md S1/S2): the prompt
    carries per-element instructions on top of the shared guardrails.

    S4 (odd/tasks/executor-quality-wave-2.md): the prompt also carries the full outline
    (all section titles) plus the relevant spec context (purpose/value proposal), because
    sections are drafted in parallel and never see each other.

    S2 (odd/tasks/executor-quality-wave-3.md): ``glossary`` is the best-effort running
    glossary extracted from the previous wave's completed sections; when present it is
    injected alongside the static outline+spec context so later waves do not contradict
    earlier facts (ingredients, names, structural promises). None = static context only.

    S2 (odd/tasks/executor-quality-stabilization.md): ``recipe_hint`` is the corrective
    hint of the ONE targeted recipe-completeness re-draft pass (demands declaring the
    exact recipe count with recipe headers); None = no hint (every other draft).

    S6 (odd/tasks/executor-quality-stabilization.md, T6): ``density_hint`` is the
    corrective density hint carried by EVERY retry after a per-type density failure
    (demands extending the section to the type's minimum); None = no hint.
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
    outline_titles = []
    for title in spec.get("outline") or []:
        clean = " ".join(str(title or "").split())
        if clean:
            outline_titles.append(clean)
    if outline_titles:
        listing = "; ".join(f"{i}) {t}" for i, t in enumerate(outline_titles, 1))
        parts.append(
            f"El producto completo tiene estas secciones (outline): {listing}. "
            "Tu seccion debe ser coherente con las demas: no contradigas titulos, "
            "ingredientes, cantidades, estructura ni promesas que las otras secciones "
            "establecen."
        )
    context_bits = []
    purpose = " ".join(str(spec.get("purpose") or "").split())
    value_prop = " ".join(str(spec.get("value_prop") or "").split())
    if purpose:
        context_bits.append(f"proposito: {purpose}")
    if value_prop:
        context_bits.append(f"propuesta de valor: {value_prop}")
    if context_bits:
        parts.append("Contexto del producto: " + "; ".join(context_bits) + ".")
    if glossary:
        parts.append(
            "Hechos clave de secciones ya redactadas (respetalos, no los contradigas): "
            f"{glossary}."
        )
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
    if recipe_hint:
        parts.append(recipe_hint)
    if density_hint:
        parts.append(density_hint)
    return " ".join(parts)


def _structured_body(content):
    """Validate a structured draft payload (S3, odd/tasks/executor-quality-wave-3.md).

    The payload must be a dict with a non-empty string ``body``. Any malformed shape
    (non-JSON, non-dict, missing/empty/non-string body) raises _SectionOutputError so
    the retry loop treats it as transient; the validated body then flows through the
    existing sanitize/proofread path unchanged.
    """
    try:
        data = json.loads(content) if isinstance(content, str) else content
    except (ValueError, TypeError) as exc:
        raise _SectionOutputError(
            f"salida estructurada invalida: payload JSON ilegible ({exc})"
        ) from exc
    if not isinstance(data, dict):
        raise _SectionOutputError(
            f"salida estructurada invalida: payload no es un objeto JSON ({type(data).__name__})"
        )
    body = data.get("body")
    if not isinstance(body, str) or not body.strip():
        raise _SectionOutputError(
            "salida estructurada invalida: payload sin un campo 'body' string no vacio"
        )
    return body


def _draft_section(spec, chapter_title, element=None, min_chars=0, structured=False, glossary=None, corrective=False, recipe_hint=None, density_hint=None):
    prompt = _draft_section_prompt(spec, chapter_title, element, glossary=glossary, recipe_hint=recipe_hint, density_hint=density_hint)
    if corrective:
        # S2 (odd/tasks/executor-e2e-hardening.md): after a failed attempt the retry
        # carries an explicit shape reminder. E2E run 13 re-sent the identical prompt
        # after a wrong-shape payload and missed the shape 3x; the model needs the
        # exact envelope spelled out to correct it.
        prompt = (
            prompt
            + "\n\nRecordatorio de formato obligatorio: la respuesta debe ser un unico "
            'objeto JSON {"body": "<texto completo de la seccion>"} con la clave exacta '
            '"body". No uses otras claves, no envuelvas el texto en markdown de codigo '
            "ni devuelvas el texto suelto."
        )
    if structured:
        # S3 (odd/tasks/executor-quality-wave-3.md): request a JSON object and validate
        # {"body": "..."}; a malformed payload raises _SectionOutputError, retried like
        # any transient failure by the caller. The validated body is what flows onward.
        content = call_executor_model(
            [{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        text = _structured_body(content)
        if len(text) < min_chars:
            raise _InsufficientContentError(
                f"contenido insuficiente: {len(text)} caracteres (minimo {min_chars})"
            )
        return text
    content = call_executor_model([{"role": "user", "content": prompt}])
    text = str(content or "").strip()
    if len(text) < min_chars:
        # S3 (odd/tasks/executor-quality-wave-2.md): empty or below-minimum draft is NOT
        # a success; raise so the retry loop treats it like a transient failure ('con
        # retry'), and exhaustion records it as the section's error with its detail.
        raise _InsufficientContentError(
            f"contenido insuficiente: {len(text)} caracteres (minimo {min_chars})"
        )
    return content


def _density_requirement(settings, body):
    """S6 (odd/tasks/executor-quality-stabilization.md, T6): the per-type density
    requirement of a drafted body — (threshold, label).

    Classification reuses _recipe_header_ids (assemble_product._RECIPE_HEADER_ID_RE):
    a section declaring recipe headers is a RECIPE CHAPTER (default minimum 3000);
    every other section (intro, lists, guides, cover, format elements) is a SUPPORT
    section (default minimum 1500). Inline R-NN mentions are NOT headers, so a guide
    citing recipes stays in the support tier."""
    if _recipe_header_ids(body):
        return _min_recipe_section_chars(settings), "capitulo de recetas"
    return _min_support_section_chars(settings), "seccion de apoyo"


def _density_corrective_hint(threshold, label):
    """Corrective hint of the density retry (S6, T6): demands extending the section to
    the type's minimum with real substance (no filler). Rides on EVERY attempt after
    the first density failure, like the recipe-completeness hint rides its pass."""
    return (
        f"Hint correctivo de densidad: la redaccion anterior de esta seccion fue "
        f"demasiado corta para un '{label}' (minimo {threshold} caracteres). "
        f"Extendela a al menos {threshold} caracteres con contenido util y sustancial: "
        "desarrollo completo, detalles reales y contexto; no rellenes con texto "
        "repetido ni vacio."
    )


def _draft_with_retry(spec, chapter_title, settings, element=None, structured=False, glossary=None, recipe_hint=None):
    """Draft one section, retrying transient model failures with exponential backoff.

    S1/T1 (odd/tasks/executor-quality-hardening.md): a single Strata timeout must not
    drop an outline section; only after all attempts fail is the section reported.

    T1 (odd/tasks/executor-high-impact.md, S1): no exception may escape this function.
    ServiceUnavailableError is the transient class (the LLM client wraps timeouts,
    connection errors and malformed responses into it) and keeps the existing backoff
    policy. Any other exception is deterministic (JSON/parse errors, client bugs):
    retrying cannot help, so it is recorded immediately as THIS section's error with
    its type and detail; sibling sections stay intact.

    S5 (odd/tasks/executor-quality-wave-2.md): the retry/backoff loop now lives in the
    shared helper app/services/backoff.py; the policy above is unchanged.
    S3 (odd/tasks/executor-quality-wave-2.md): an empty or below-minimum draft raises
    _InsufficientContentError and is retried like a transient failure; when every
    attempt stays short the section fails with its detail (never a silent success).
    S3 (odd/tasks/executor-quality-wave-3.md): a malformed structured payload raises
    _SectionOutputError and joins the same transient retry policy; exhaustion records
    it as the section's error with its detail.

    S2 (odd/tasks/executor-quality-stabilization.md): ``recipe_hint`` is the corrective
    recipe-completeness hint of the one targeted re-draft pass; it rides on EVERY
    attempt of that pass (the hint is the point of the pass), alongside the existing
    per-attempt shape reminder.

    S6 (odd/tasks/executor-quality-stabilization.md, T6): every drafted body is checked
    against the PER-TYPE density minimum (recipe chapter 3000 / support 1500, getattr
    spec defaults); below it the body raises _DensityInsufficientError (an
    _InsufficientContentError subclass — the existing retry policy catches it) and the
    retry carries the corrective density hint. The same attempts/backoff budget applies.
    Exhaustion degrades differently from the global minimum: the section SURVIVES with
    its drafted content and an honest warning (the route of today), never lost.

    Returns (ok, chapter, value, warning): ``warning`` is None except for the S6 density
    exhaustion survival path, where ``value`` is the kept thin draft and ``warning``
    explains it (ok True, the section is not dropped).
    """
    # S2 (odd/tasks/executor-e2e-hardening.md): the retry carries a corrective shape
    # reminder from the second attempt onward (the first attempt may fail on payload
    # shape; re-sending the identical prompt repeats the same miss).
    # S6: the attempt box also tracks the density failures of the CURRENT attempt
    # (last_density/last_body) and the density hint for the following ones.
    attempt_box = {"n": 0, "last_density": False, "last_body": None, "density_hint": None}

    def _attempt():
        corrective = attempt_box["n"] >= 1
        attempt_box["n"] += 1
        attempt_box["last_density"] = False
        text = _draft_section(
            spec, chapter_title, element, min_chars=_min_section_chars(settings),
            structured=structured, glossary=glossary, corrective=corrective,
            recipe_hint=recipe_hint, density_hint=attempt_box["density_hint"],
        )
        # S6 (T6): per-type density check AFTER the global minimum (the global flag
        # stays the base check; both layers are independent). Bodies above the type
        # threshold flow on byte-identically — the check adds no calls of its own.
        threshold, label = _density_requirement(settings, text)
        length = len(str(text).strip())
        if length < threshold:
            attempt_box["last_density"] = True
            attempt_box["last_body"] = text
            attempt_box["density_hint"] = _density_corrective_hint(threshold, label)
            raise _DensityInsufficientError(
                f"densidad insuficiente: {length} caracteres (minimo {threshold} "
                f"para '{label}')"
            )
        return text

    ok, value, error, _kind = retry_with_backoff(
        _attempt,
        attempts=max(1, settings.EXECUTOR_CONTENT_MAX_ATTEMPTS),
        backoff_base=settings.EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS,
        transient_errors=(
            ServiceUnavailableError, _InsufficientContentError, _SectionOutputError,
        ),
    )
    if not ok:
        if attempt_box["last_density"] and attempt_box["last_body"] is not None:
            # S6 (T6): density exhaustion never loses the section (the route of today):
            # it survives with its drafted content and an honest warning.
            warning = (
                f"la seccion '{chapter_title}' no alcanzo la densidad minima por tipo "
                f"({error}); se conservo su contenido"
            )
            return (True, chapter_title, attempt_box["last_body"], warning)
        return (False, chapter_title, error, None)
    return (True, chapter_title, value, None)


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

    S5 (odd/tasks/executor-quality-wave-2.md): the retry/backoff loop now lives in the
    shared helper app/services/backoff.py; the policy above is unchanged.
    """
    ok, corrected, error, kind = retry_with_backoff(
        lambda: call_executor_model(
            [{"role": "user", "content": _proofread_prompt(chapter_title, body)}]
        ),
        attempts=max(1, settings.EXECUTOR_CONTENT_MAX_ATTEMPTS),
        backoff_base=settings.EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS,
    )
    if not ok:
        if kind == KIND_DETERMINISTIC:
            warning = (
                f"el proofreading de la seccion '{chapter_title}' fallo ({error}); "
                "se conservo el borrador"
            )
            return body, warning
        # Transient exhaustion: silently keep the draft (previous behavior).
        return body, None
    corrected = str(corrected or "")
    if not corrected.strip():
        return body, None
    if _recipe_token_signature(corrected) != _recipe_token_signature(body):
        return body, None
    return corrected, None


def _polish_prompt(chapter_title, body):
    """Style-polish pass prompt (S1, odd/tasks/executor-quality-wave-3.md): flow/
    consistency/clarity over the already-proofread body, keeping recipe ids, structure
    and facts intact."""
    return (
        f"Pule el estilo y la fluidez del texto de la seccion '{chapter_title}' de un "
        "producto digital en espanol: mejora la claridad, la coherencia y la fluidez "
        "entre parrafos y oraciones. NO cambies la estructura: conserva identicos "
        "todos los titulos, listas, saltos de linea y identificadores de receta "
        "(R-NN). No alteres los hechos: ingredientes, cantidades, nombres propios ni "
        "promesas deben quedar intactos; no agregues ni elimines informacion que "
        "aporte datos. Devuelve solo el texto pulido, sin comentarios.\n\n" + body
    )


def _polish_body(chapter_title, body, settings):
    """Run ONE best-effort style-polish pass over an already-proofread body.

    S1 (odd/tasks/executor-quality-wave-3.md): the rich budget tier. Same protections
    as the proofread pass: an empty result or perturbed R-NN tokens keep the previous
    body; a deterministic failure keeps the body and returns a warning (merged with
    the section's other warnings); transient exhaustion silently keeps the body
    (previous proofread behavior). Never fabricates, never breaks the run.

    Returns (body, warning) with ``warning`` None when no polish error occurred.
    """
    ok, polished, error, kind = retry_with_backoff(
        lambda: call_executor_model(
            [{"role": "user", "content": _polish_prompt(chapter_title, body)}]
        ),
        attempts=max(1, settings.EXECUTOR_CONTENT_MAX_ATTEMPTS),
        backoff_base=settings.EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS,
    )
    if not ok:
        if kind == KIND_DETERMINISTIC:
            warning = (
                f"el pulido de estilo de la seccion '{chapter_title}' fallo ({error}); "
                "se conservo el body proofreadeado"
            )
            return body, warning
        # Transient exhaustion: silently keep the proofread body (proofread behavior).
        return body, None
    polished = str(polished or "")
    if not polished.strip():
        return body, None
    if _recipe_token_signature(polished) != _recipe_token_signature(body):
        return body, None
    return polished, None


def _glossary_prompt(bodies_text):
    """Short between-wave extraction prompt (S2, odd/tasks/executor-quality-wave-3.md):
    key facts from the completed sections' bodies that the next wave must respect."""
    return (
        "De las siguientes secciones ya redactadas de un producto digital en espanol, "
        "extrae los hechos clave que las secciones restantes deben respetar: ingredientes "
        "clave con sus cantidades, nombres propios o marcas, y promesas estructurales "
        "(conteos de recetas o unidades, promesas hechas). "
        'Devuelve JSON con las claves "ingredientes", "nombres_propios" y "promesas", '
        "cada una una lista de strings cortas; usa listas vacias si no hay hechos de "
        f"ese tipo.\n\n{bodies_text}"
    )


def _glossary_text_from_payload(data):
    """Build the injectable glossary text from a validated extraction payload.

    Only the three requested keys are consumed; each contributes up to
    _GLOSSARY_ITEMS_PER_KEY short string items. Returns None when there are no usable
    facts (unusable payload -> static context only, S2 best-effort).
    """
    bits = []
    for key, label in (
        ("ingredientes", "ingredientes clave"),
        ("nombres_propios", "nombres propios"),
        ("promesas", "promesas estructurales"),
    ):
        items = data.get(key)
        if not isinstance(items, list):
            continue
        clean = []
        for item in items:
            if isinstance(item, str):
                text = " ".join(item.split())
                if text:
                    clean.append(text)
            if len(clean) >= _GLOSSARY_ITEMS_PER_KEY:
                break
        if clean:
            bits.append(f"{label}: " + "; ".join(clean))
    return "; ".join(bits) or None


def _extract_wave_glossary(wave, wave_results):
    """ONE best-effort LLM call between waves (S2, odd/tasks/executor-quality-wave-3.md).

    Extracts key facts (ingredients with quantities, proper nouns/brands, structural
    promises) from the completed sections' bodies of the finished wave; the text is
    injected into the next wave's draft prompts alongside the static S4 context.

    Decision (documented per delegation): only outline-section bodies feed the
    glossary. Format-element bodies (checklists, planners) are templated formatting
    content rather than product facts, and mixing them would add noise.

    Best-effort: an extraction error, timeout or unusable payload returns None
    (static context only); the run never breaks and no warning is required.
    """
    bodies = []
    for (kind, _payload), (ok, _chapter, payload, _warning) in zip(wave, wave_results):
        # Elements deliberately excluded (see docstring); only successful sections.
        if kind != "section" or ok is not True or not isinstance(payload, str):
            continue
        cleaned = payload.strip()
        if cleaned:
            bodies.append(cleaned[:_GLOSSARY_BODY_CHAR_LIMIT])
    if not bodies:
        return None
    joined = "\n---\n".join(bodies)[:_GLOSSARY_TOTAL_CHAR_LIMIT]
    try:
        raw = call_executor_model(
            [{"role": "user", "content": _glossary_prompt(joined)}],
            response_format={"type": "json_object"},
        )
        data = json.loads(raw)
    except Exception:
        # Timeout, outage, non-JSON payload: static context only (S2 best-effort).
        return None
    if not isinstance(data, dict):
        return None
    return _glossary_text_from_payload(data)


def _draft_and_proofread(spec, chapter_title, settings, element=None, deadline_at=None, glossary=None, recipe_hint=None):
    """Draft one section, sanitize it, then proofread it. Both stages degrade honestly.

    When EXECUTOR_PROOFREAD_ENABLED is false the correction pass is skipped entirely and the
    sanitized draft is returned as-is (A/B switch: halves the generator's LLM calls).

    S1 (odd/tasks/executor-quality-wave-2.md): when a deadline budget signal is present
    (``deadline_at``) and the section's budget allocation cannot justify a second full
    LLM call, the proofread is skipped (draft only) with an honest warning; the run never
    breaks.

    S1 (odd/tasks/executor-quality-wave-3.md): when the budget allocation reaches
    EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS, ONE extra style-polish pass runs over
    the already-proofread body (same R-NN signature protection, best-effort: a failed
    pass keeps the previous body + warning).

    S7 (odd/tasks/executor-quality-stabilization.md, T7): the tier decision (skip/basic/
    rich) is DETERMINISTIC — it comes from the section's allocation, not from the raw
    remaining at the moment the section arrives. Allocation =
    EXECUTOR_PROOFREAD_BUDGET_PER_SECTION (default 240.0), capped by the real remaining
    when the deadline is shorter (the clock is the floor, the allocation the ceiling);
    no deadline = the allocation itself (the middle tier of today: 240 < 600 rich). The
    skip stays honest: when the effective budget does not reach the basic threshold the
    draft is kept with the existing warning, whose number is now the BINDING budget
    (min between allocation and remaining), not the raw remaining. One clock read drives
    all three outcomes — the rich tier is no longer re-checked after the proofread
    against a fresher (lower) remaining.

    S2 (odd/tasks/executor-quality-wave-3.md): ``glossary`` is the best-effort
    between-wave glossary extracted from previous waves' completed sections; it is
    injected into the draft prompt alongside the static S4 context (None = static only).

    S3 (odd/tasks/executor-quality-wave-3.md): when EXECUTOR_SECTION_STRUCTURED_OUTPUT
    is on, the draft requests a JSON object and validates {"body": "..."}; the
    validated body flows through this same sanitize/proofread path unchanged.

    S2 (odd/tasks/executor-quality-stabilization.md): ``recipe_hint`` rides the draft
    prompt of this section (the targeted recipe-completeness re-draft pass); the
    re-drafted body flows through this same sanitize/proofread path unchanged.

    S6 (odd/tasks/executor-quality-stabilization.md, T6): the draft is checked against
    the per-type density minimum; when the retries stay thin the section survives with
    its content and the draft warning is merged with this section's other warnings.

    Returns (ok, chapter, payload, warnings): ``warnings`` is the list of this section's
    warnings — density kept-thin (S6), proofread skipped for budget (wave-2 S1),
    proofread failure that kept the draft (T1/S1), or style-polish failure that kept the
    proofread body (wave-3 S1).
    """
    ok, chapter, payload, draft_warning = _draft_with_retry(
        spec, chapter_title, settings, element,
        structured=_structured_output_enabled(settings), glossary=glossary,
        recipe_hint=recipe_hint,
    )
    if not ok:
        return (False, chapter, payload, [])
    cleaned = _sanitize_body(payload)
    # S6: the density exhaustion warning (when present) rides every exit path.
    warnings = [draft_warning] if draft_warning else []
    if not settings.EXECUTOR_PROOFREAD_ENABLED:
        return (True, chapter, cleaned, warnings)
    # S7 (T7): deterministic per-section budget allocation. The tier (skip/basic/rich)
    # is decided by the allocation, not by the raw clock at this moment: allocation =
    # EXECUTOR_PROOFREAD_BUDGET_PER_SECTION, capped by the real remaining when the
    # deadline is shorter (the clock is the floor, the allocation the ceiling); no
    # deadline = the allocation itself. One clock read drives skip and rich alike.
    budget = _proofread_budget_per_section(settings)
    if deadline_at is not None:
        remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
        effective_budget = min(budget, remaining)
    else:
        effective_budget = budget
    if effective_budget < _proofread_min_remaining_seconds(settings):
        # Honest skip (today's mechanism, today's warning text): the number is the
        # binding budget — the raw remaining when the clock is the floor (the run-16
        # case), the allocation when it is the ceiling.
        warning = (
            f"el budget de tiempo restante (~{max(0, int(effective_budget))}s) no alcanza "
            f"para el proofread de la seccion '{chapter_title}'; se conservo el borrador"
        )
        return (True, chapter, cleaned, warnings + [warning])
    body, warning = _proofread_body(chapter_title, cleaned, settings)
    if warning:
        warnings.append(warning)
    # S7: rich tier from the SAME allocation (no second clock read): when the allocation
    # reaches the rich threshold, ONE style-polish pass runs over the proofread body.
    if effective_budget >= _proofread_rich_min_remaining_seconds(settings):
        body, polish_warning = _polish_body(chapter_title, body, settings)
        if polish_warning:
            warnings.append(polish_warning)
    return (True, chapter, body, warnings)


def _element_block_title(element):
    """Block title for a planned format element: '<type>: <topic>' (type alone if no topic)."""
    element_type = " ".join(str(element.get("type") or "").split())
    topic = " ".join(str(element.get("topic") or "").split())
    return f"{element_type}: {topic}" if topic else element_type


def _recipe_count_enforcement_enabled(settings):
    """S2 (odd/tasks/executor-quality-stabilization.md): toggle of the recipe-count
    completeness gate. The getattr default True matches the spec (the flag defaults to
    true) and keeps working while EXECUTOR_ENFORCE_RECIPE_COUNT is still absent from
    settings (the sibling wave adds it to config.py).
    """
    return bool(getattr(settings, "EXECUTOR_ENFORCE_RECIPE_COUNT", True))


def _recipe_header_ids(body):
    """Distinct recipe-header ids in document order ('## R-NN', '### R-NN' headings or
    bold '**R-NN.' recipe headers), via assemble_product._RECIPE_HEADER_ID_RE so the
    gate and the assembler's declared-count validation agree on the same headers."""
    ids = []
    for match in _RECIPE_HEADER_ID_RE.finditer(body or ""):
        ids.append(int(match.group(1) or match.group(2)))
    return list(dict.fromkeys(ids))


def _recipe_completeness_hint(promised):
    """Corrective hint of the ONE targeted re-draft pass (S2,
    odd/tasks/executor-quality-stabilization.md): demands declaring the exact recipe
    count with recipe headers, inside the promised R-01..R-NN range."""
    width = max(2, len(str(promised)))
    return (
        f"Hint correctivo de completitud: el producto promete {promised} recetas y la "
        "redaccion anterior declaro menos headers de receta de los necesarios. Declara "
        "el conteo exacto de las recetas de esta seccion con headers de receta "
        "('## R-NN', '### R-NN' o '**R-NN. Nombre**'), numeradas consecutivas sin "
        f"saltos dentro del rango R-01 hasta R-{promised:0{width}d}."
    )


def _run_recipe_completeness_gate(spec, sections, section_metas, settings,
                                  glossary=None, deadline_at=None):
    """S2 (odd/tasks/executor-quality-stabilization.md): recipe-count completeness gate.

    After the generation waves, when the product promises N recipes
    (promised_recipe_count) and the generated sections declare fewer recipe headers
    than N, ONE targeted re-draft pass runs over the recipe sections — the sections
    that declare recipe headers and should declare more — carrying a corrective hint
    demanding the exact count. The re-drafted sections go through the same
    sanitize/proofread path (via _draft_and_proofread) and respect the running
    glossary. Headers are recounted implicitly by the replacement: there is exactly
    ONE pass, never a loop. Any remaining shortfall degrades honestly downstream —
    assemble_product._validate_content already warns about a declared-vs-promised
    mismatch. A failed re-draft keeps the ORIGINAL section (never fabricates).

    Inert (sections returned untouched, byte-identical path) when the flag is off,
    when nothing is promised (non-recipe products), when the declared count already
    meets the promise, or when no section declares recipe headers.

    Returns (sections, warnings) with the re-draft pass's proofread/polish warnings.
    """
    if not _recipe_count_enforcement_enabled(settings):
        return sections, []
    promised = promised_recipe_count(spec)
    if not promised:
        return sections, []
    header_ids_per_section = [_recipe_header_ids(section.get("body")) for section in sections]
    targets = [index for index, ids in enumerate(header_ids_per_section) if ids]
    declared = sum(len(ids) for ids in header_ids_per_section)
    if declared >= promised:
        return sections, []
    hint = _recipe_completeness_hint(promised)
    warnings = []
    for index in targets:
        kind, payload = section_metas[index]
        title = payload if kind == "section" else _element_block_title(payload)
        ok, chapter, body, section_warnings = _draft_and_proofread(
            spec, title, settings,
            element=payload if kind == "element" else None,
            deadline_at=deadline_at, glossary=glossary, recipe_hint=hint,
        )
        warnings.extend(section_warnings or [])
        if ok:
            # The re-drafted body replaces the previous one through the same sanitize
            # path; a failed re-draft keeps the original section (honest degradation).
            sections[index] = {"title": chapter, "body": _sanitize_body(body)}
    return sections, warnings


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

    S1-S5 (odd/tasks/executor-quality-wave-2.md, T1): the worker may pass ``deadline_at``
    through config.configurable (the same channel as lifecycle_check); when the remaining
    budget cannot justify a second full LLM call, remaining sections skip proofread with
    an honest warning (S1). Draft prompts carry the outline + spec context (S4), drafts
    below the configured minimum are section errors (S3), the body sanitizer covers
    Cyrillic/Greek (S2), and the retry loop is the shared backoff helper (S5).

    S1-S3 (odd/tasks/executor-quality-wave-3.md, T1): proofread budget tiers (rich tier
    adds one best-effort style-polish pass when the deadline margin allows it), sections
    run in waves of EXECUTOR_GLOSSARY_WAVE_SIZE with a best-effort running glossary
    injected between waves, and structured {"body": ...} draft output (toggle
    EXECUTOR_SECTION_STRUCTURED_OUTPUT). All three degrade honestly and never break the
    run; lifecycle_check/_SKIPPED semantics are preserved per item inside every wave.

    S2 (odd/tasks/executor-quality-stabilization.md, T2): after the waves, when the
    product promises N recipes and the generated sections declare fewer recipe headers,
    ONE targeted re-draft pass runs over the recipe sections with a corrective hint
    demanding the exact count (EXECUTOR_ENFORCE_RECIPE_COUNT, default true); any
    remaining shortfall degrades honestly through the assembler's existing warning.
    Never a loop; the inert path is byte-identical to the pre-gate behaviour.

    S6 (odd/tasks/executor-quality-stabilization.md, T6): every section body is checked
    against the per-type density minimum (recipe chapter 3000 / support 1500, getattr
    spec defaults); below it the draft retries with a corrective hint and, when the
    attempts stay thin, the section survives with its content and an honest warning —
    sections are never lost to density. Bodies above the threshold are untouched.

    S1 (odd/tasks/executor-section-retry.md, T1): after the waves, jobs that failed
    (ok == False) get ONE second pass — sequentially in outline order through the same
    _run_job path, after a single EXECUTOR_SECTION_RETRY_COOLDOWN_SECONDS cooldown
    (EXECUTOR_SECTION_RETRY_ENABLED, default true in config.py). A successful retry
    replaces the failed result; a failed retry keeps the original error (final, never
    a loop). The lifecycle check gates the whole pass and each retry: a stop suppresses
    the retry (the job keeps its original error). Inert when nothing failed.
    """
    report_node_progress(config, "content_generator")
    lifecycle_check = None
    deadline_at = None
    if config:
        configurable = config.get("configurable") or {}
        lifecycle_check = configurable.get("lifecycle_check")
        # S1: the execution deadline arrives through the same config channel; absent or
        # unparseable -> no budget signal -> proofread never skipped for budget.
        deadline_at = _parse_deadline_at(configurable.get("deadline_at"))

    spec = state.get("spec") or {}
    outline = spec.get("outline") or []
    format_elements = [
        element for element in (spec.get("format_elements") or [])
        if isinstance(element, dict) and str(element.get("type") or "").strip()
    ]
    settings = get_settings()

    max_workers = max(1, settings.EXECUTOR_CONTENT_CONCURRENCY)

    # Outline sections first, then the planned format elements as blocks; order is
    # preserved and draft + proofreading run concurrently within a wave.
    # S2 (odd/tasks/executor-quality-wave-3.md): jobs run in waves of
    # EXECUTOR_GLOSSARY_WAVE_SIZE — within a wave the pool runs as before (no wall-time
    # loss at concurrency 2); between waves ONE best-effort LLM call extracts key facts
    # from the completed sections' bodies and injects them into the next wave's draft
    # prompts (alongside the static S4 context). A single-wave outline extracts nothing.
    jobs = [("section", title) for title in outline] + [("element", element) for element in format_elements]
    wave_size = max(1, _glossary_wave_size(settings))
    waves = [jobs[i:i + wave_size] for i in range(0, len(jobs), wave_size)]

    # The glossary the next wave's drafts see; refreshed between waves (None = static only).
    glossary_box = {"text": None}

    def _run_job(job):
        kind, payload = job
        title = payload if kind == "section" else _element_block_title(payload)
        # Section boundary (T2/S2): a lifecycle stop means this section is never started.
        # Checked before EACH item of every wave, so a wave never resurrects stopped items.
        if lifecycle_check is not None and lifecycle_check():
            return (_SKIPPED, title, None, [])
        try:
            if kind == "section":
                return _draft_and_proofread(
                    spec, payload, settings, deadline_at=deadline_at,
                    glossary=glossary_box["text"],
                )
            return _draft_and_proofread(
                spec, _element_block_title(payload), settings, element=payload,
                deadline_at=deadline_at, glossary=glossary_box["text"],
            )
        except Exception as exc:
            # Last-resort guard (T1/S1): nothing may escape executor.map; the job is
            # recorded as this section's/element's error instead of killing the graph.
            return (False, title, _error_detail(exc), [])

    results = []
    for wave_index, wave in enumerate(waves):
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            wave_results = list(executor.map(_run_job, wave))
        results.extend(wave_results)
        # S2: between waves, extract the running glossary from this wave's completed
        # sections (best-effort; None keeps the next wave on the static context). No
        # extraction after the last wave.
        if wave_index < len(waves) - 1:
            glossary_box["text"] = _extract_wave_glossary(wave, wave_results)

    # S1 (odd/tasks/executor-section-retry.md): ONE second pass over the jobs that
    # failed after the waves (run 17 lost 2 sections to ServiceUnavailableError).
    # When at least one failed, the flag is on and the lifecycle is not stopped: sleep
    # the cooldown ONCE, then re-run each failed job ONCE, sequentially in outline
    # order, through the same _run_job closure (glossary/sanitization/error handling
    # shared). Before each retry the lifecycle is consulted: a stop suppresses that
    # retry and the job keeps its original error. A successful retry replaces the
    # failed result (the section enters `sections` with its warnings, the error
    # disappears); a failed retry keeps the original error unchanged. Exactly one
    # pass — never a loop. Inert path (no failures / flag off / already stopped):
    # byte-identical to before — no sleep, no extra calls.
    failed_indexes = [
        index for index, result in enumerate(results) if result[0] is False
    ]
    if failed_indexes and _section_retry_enabled(settings) and not _lifecycle_stopped(lifecycle_check):
        time.sleep(_section_retry_cooldown_seconds(settings))
        for index in failed_indexes:
            if _lifecycle_stopped(lifecycle_check):
                # Stop suppresses this retry: the job keeps its original error.
                continue
            retry_result = _run_job(jobs[index])
            if retry_result[0] is not _SKIPPED:
                results[index] = retry_result
            # Advisory P2b (independent verifier): the lifecycle may stop between the
            # pre-check above and _run_job's own boundary check; _run_job then returns
            # _SKIPPED. Keep the ORIGINAL failed result — a lifecycle skip is not a
            # section failure, and the original error must not vanish silently.

    sections = []
    section_metas = []
    errors = []
    # 'warnings' has no state reducer: return the pre-existing warnings (brief
    # inheritance) plus this node's new proofread/polish warnings, never overwrite them.
    warnings = list(state.get("warnings") or [])
    for job, (ok, chapter, payload, section_warnings) in zip(jobs, results):
        kind, job_payload = job
        if ok == _SKIPPED:
            # T2/S2: lifecycle stopped before this section started; not a section error.
            continue
        if ok:
            sections.append({"title": chapter, "body": _sanitize_body(payload)})
            section_metas.append((kind, job_payload))
            for warning in section_warnings or []:
                warnings.append(warning)
        else:
            what = "la seccion" if kind == "section" else "el bloque de formato"
            errors.append(f"no se pudo redactar {what} '{chapter}': {payload}")

    # S2 (odd/tasks/executor-quality-stabilization.md): recipe-count completeness gate —
    # ONE targeted re-draft pass over the recipe sections when the declared recipe
    # headers fall short of the promised count, with a corrective hint demanding the
    # exact count; any remaining shortfall degrades honestly through the assembler's
    # existing _validate_content warning. Inert path: byte-identical to before.
    sections, gate_warnings = _run_recipe_completeness_gate(
        spec, sections, section_metas, settings,
        glossary=glossary_box["text"], deadline_at=deadline_at,
    )
    warnings.extend(gate_warnings)

    return {"sections": sections, "errors": errors, "warnings": warnings}