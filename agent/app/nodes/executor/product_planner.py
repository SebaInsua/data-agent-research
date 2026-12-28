import json
import re

from langchain_core.runnables import RunnableConfig

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.graph.executor.state import ExecutorState, report_node_progress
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


# --- Purpose-aware formatting (odd/tasks/purpose-aware-product-formatting.md, S1/S2) ---
# purpose: explicit brief field wins, else inferred from brief/research text. The fixed
# guide maps purpose -> candidate format elements; the planner LLM may add/remove them
# per product within its existing outline call (no extra LLM call).
PURPOSES = ("teach", "consult", "practice", "inspire", "other")

PURPOSE_ELEMENTS = {
    "teach": ["ejercicios", "ejemplos practicos", "pasos guiados"],
    "consult": ["tablas de referencia", "checklists", "glosario"],
    "practice": ["ejercicios de practica", "checklists"],
    "inspire": ["ejemplos", "secciones de inspiracion"],
    "other": [],
}

# Keyword hints for deterministic inference (accent-free lowercase matching).
PURPOSE_HINTS = {
    "teach": ("ensenar", "curso", "aprender", "tutorial", "leccion", "lecciones"),
    "consult": ("consultar", "consulta", "referencia"),
    "practice": ("practicar", "practica", "ejercicio", "rutina", "entrenamiento"),
    "inspire": ("inspirar", "inspiracion", "motivacion", "motivar"),
}


def _derive_purpose(brief):
    """purpose: explicit brief value (enum) wins, else inferred from brief text (S1)."""
    explicit = _normalize_for_matching(brief.get("purpose") or "").strip()
    if explicit in PURPOSES:
        return explicit
    concept = brief.get("concept") or {}
    mvp = brief.get("mvp_scope") or {}
    haystack = _normalize_for_matching(" ".join(str(field or "") for field in (
        brief.get("objective"),
        brief.get("audience"),
        concept.get("title_stem"),
        concept.get("niche"),
        concept.get("product_type"),
        mvp.get("first_version"),
    )))
    for purpose in ("teach", "consult", "practice", "inspire"):
        if any(hint in haystack for hint in PURPOSE_HINTS[purpose]):
            return purpose
    return "other"


def _guide_elements(purpose):
    """Deterministic fallback: the fixed purpose -> format-elements guide (S1)."""
    return [{"type": element_type, "topic": ""} for element_type in PURPOSE_ELEMENTS.get(purpose, [])]


def _sanitize_format_elements(raw):
    """Keep only usable {type, topic} entries from the model payload; drop junk.

    E2E finding (job 3c73675c): uncapped, the model proposed 11 elements and the
    content phase ran 17 drafts (~34 min at concurrency 2), blowing the job
    deadline. The cap keeps the workload inside the time budget (order preserved,
    junk dropped before capping).
    """
    if not isinstance(raw, list):
        return []
    max_elements = max(1, get_settings().EXECUTOR_MAX_FORMAT_ELEMENTS)
    elements = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        element_type = " ".join(str(item.get("type") or "").split())
        if not element_type:
            continue
        topic = " ".join(str(item.get("topic") or "").split())
        elements.append({"type": element_type, "topic": topic})
    return elements[:max_elements]


def _derive_spec(brief):
    """Deterministic spec base derived from the brief (no model needed)."""
    concept = brief.get("concept") or {}
    mvp = brief.get("mvp_scope") or {}
    return {
        "title": concept.get("title_stem") or "",
        "product_type": _derive_product_type(concept, mvp),
        "purpose": _derive_purpose(brief),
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


def _sanitize_outline(raw, max_sections):
    """Structural validation (S9, odd/tasks/executor-quality-wave-2.md): the
    outline must be a list of strings. Malformed entries (numbers, objects,
    null) are dropped instead of coerced through str(), and titles that sanitize
    to empty are dropped too. Returns [] when nothing usable remains so the
    caller falls back to the deterministic brief-derived outline."""
    if not isinstance(raw, list):
        return []
    titles = [_sanitize_title(item) for item in raw if isinstance(item, str)]
    return [title for title in titles if title][:max_sections]


# --- Outline contract (S5, odd/tasks/executor-quality-stabilization.md) ---
# The outline used to depend on each run's luck: run 15 proposed a thematic outline
# with Portada (25/25 recipes, best product) and run 16 proposed «Recetas 1-4/5-8/...»
# ranges without Portada (23/25). Nothing validated it. The S1 prompt hint is the
# first line of defense; these invariants are the net. Titles are free text, so the
# parsing is best-effort ("parse with what there is"): an outline that declares no
# parseable counts simply skips the count invariants.

# Cover/presentation section presence (invariant 3): a title matching any of these
# (accent-free, numbering stripped) is a presentation section.
_COVER_HINTS = ("portada", "cover", "presentacion")
# A chapter reads as a recipe chapter when its title carries these keywords and is
# not a support section that merely mentions recipes.
_RECIPE_CHAPTER_KEYWORDS = ("recetas", "recipes")
_RECIPE_SUPPORT_HINTS = (
    "como usar", "lista de compras", "lista de la compra", "precio", "lanzamiento",
    "introduccion", "presentacion", "portada", "conclusion", "bienvenida", "aviso",
)
# Declared ranges («Recetas 5-8») and counts («25 recetas») inside chapter titles.
_TITLE_RANGE_RE = re.compile(r"\b(\d{1,3})\s*[-–—]\s*(\d{1,3})\b")
_TITLE_COUNT_RE = re.compile(r"\b(\d{1,3})\s*(?:recetas?|recipes?)\b")


def _title_declared_recipe_count(title):
    """Best-effort parse of a recipe count declared in a chapter title.

    «Recetas 5-8» -> 4 (inclusive range), «25 recetas» -> 25; None when the title
    declares nothing parseable (thematic titles like «Cap. 2 Desayunos»).
    """
    normalized = _normalize_for_matching(title)
    range_match = _TITLE_RANGE_RE.search(normalized)
    if range_match:
        low, high = int(range_match.group(1)), int(range_match.group(2))
        return high - low + 1 if low <= high else None
    count_match = _TITLE_COUNT_RE.search(normalized)
    return int(count_match.group(1)) if count_match else None


def _is_recipe_chapter(title):
    """Whether the title reads as a recipe chapter (not a support section)."""
    normalized = _normalize_for_matching(_strip_numbering(title))
    if not any(keyword in normalized for keyword in _RECIPE_CHAPTER_KEYWORDS):
        return False
    return not any(hint in normalized for hint in _RECIPE_SUPPORT_HINTS)


def _has_presentation_section(outline):
    """Whether the outline contains a Portada/presentation section."""
    for title in outline:
        normalized = _normalize_for_matching(_strip_numbering(title))
        if any(hint in normalized for hint in _COVER_HINTS):
            return True
    return False


def _outline_contract_violations(outline, promised, max_sections):
    """Validate an LLM-proposed outline against the product's invariants (S5).

    Returns a list of violation descriptions (empty = contract satisfied):
    1. recipe chapters of 3-4 recipes when the product promises N
       (25 -> 7-8 recipe chapters);
    2. the declared recipe sum equals N, when the outline declares ranges/counts;
    3. a Portada/presentation section when the media plan asks for section images
       — _build_media_plan marks every non-skip section needed=True, so a plan with
       needed entries requires a cover/presentation section (run 15 had one and was
       the best product; run 16 lacked it and regressed);
    4. the section cap — EXECUTOR_MAX_OUTLINE_SECTIONS is reused (sanitization
       already truncates, so this is a contract backstop, never a new limit).
    Titles are free text, so the count invariants only apply to what parses; a
    product without a promised count applies only invariants 3 and 4.
    """
    violations = []
    if len(outline) > max_sections:
        violations.append(f"el outline excede el cap de {max_sections} capitulos")
    recipe_titles = [title for title in outline if _is_recipe_chapter(title)]
    declared_counts = [
        count
        for count in (_title_declared_recipe_count(title) for title in recipe_titles)
        if count
    ]
    if promised:
        oversized = [
            title for title in recipe_titles
            if (count := _title_declared_recipe_count(title)) and not 3 <= count <= 4
        ]
        if oversized:
            violations.append(
                "los capitulos de recetas deben declarar de 3 a 4 recetas cada uno: "
                + ", ".join(oversized)
            )
        if recipe_titles and promised >= 3:
            low = -(-promised // 4)
            high = promised // 3
            if not low <= len(recipe_titles) <= high:
                violations.append(
                    f"las {promised} recetas prometidas exigen de {low} a {high} capitulos "
                    f"de recetas de 3 a 4; el outline tiene {len(recipe_titles)}"
                )
        if declared_counts and sum(declared_counts) != promised:
            violations.append(
                f"los capitulos de recetas declaran {sum(declared_counts)} recetas en total; "
                f"el brief promete {promised}"
            )
    if (
        get_settings().EXECUTOR_MEDIA_PLAN_ENABLED
        and any(_section_needs_image(title) for title in outline)
        and not _has_presentation_section(outline)
    ):
        violations.append(
            "el plan de media pide imagenes para las secciones del producto: "
            "el outline debe incluir una seccion de Portada/presentacion"
        )
    return violations


def _outline_contract_hint(violations, promised, max_sections):
    """Corrective hint for the ONE re-proposal: it states the violated invariants.

    Same pattern as e2e-hardening S2 (corrective hint rides the retry prompt;
    proven in run 15): the model needs to be told what failed explicitly.
    """
    parts = [
        "El outline anterior no cumple el contrato de este producto; "
        "corregi obligatoriamente esas violaciones:",
    ]
    parts.extend(f"- {violation}" for violation in violations)
    if promised:
        low = -(-promised // 4)
        high = promised // 3
        parts.append(
            f"Distribui las {promised} recetas en de {low} a {high} capitulos de "
            "recetas de 3 a 4 recetas, declarando rangos explicitos en los titulos "
            "(ej. 'Recetas 1-4', 'Recetas 5-8') que sumen exactamente "
            f"{promised} recetas."
        )
    parts.append(f"El outline no puede exceder {max_sections} capitulos en total.")
    return " ".join(parts)


def _repropose_outline(prompt, hint, promised, max_sections):
    """S5: the ONE corrective re-proposal — the hint states the violated invariants.

    Returns (outline, violations), or (None, None) when the model is unavailable
    or the payload is unusable, so the caller keeps the original proposal.
    """
    try:
        raw = call_executor_model(
            [{"role": "user", "content": prompt + " " + hint}],
            response_format={"type": "json_object"},
        )
        data = json.loads(raw)
        if isinstance(data, dict):
            outline = _sanitize_outline(data.get("outline"), max_sections)
            if outline:
                return outline, _outline_contract_violations(outline, promised, max_sections)
    except (ServiceUnavailableError, json.JSONDecodeError, TypeError, ValueError):
        pass
    return None, None


def _propose_outline(brief, purpose):
    """Ask the model for an outline and the format elements for the product's purpose.

    The LLM has discretion to add/remove elements per product within this same call
    (no extra LLM call). Degrades honestly: brief-derived outline plus the fixed
    purpose guide when the model is unavailable or the payload is unusable (S1).
    S9 (odd/tasks/executor-quality-wave-2.md): the payload is validated
    structurally — a non-object JSON response is a schema violation that falls
    back to the derived outline, and non-string outline entries are dropped.
    S5 (odd/tasks/executor-quality-stabilization.md): the proposed outline is
    validated against the product contract; on violation ONE corrective re-proposal
    rides a hint stating the violated invariants. When the re-proposal also
    violates, the proposal with fewer violations wins (tie goes to the original)
    and a warning surfaces — never a loop. The derived fallback is not a proposal
    to contract-check. Returns (outline, source, format_elements, warnings); the
    untouched path returns [] warnings so callers keep their previous shape.
    """
    max_sections = max(1, get_settings().EXECUTOR_MAX_OUTLINE_SECTIONS)
    guide_types = PURPOSE_ELEMENTS.get(purpose, [])
    prompt = (
        f"Propone un outline de como maximo {max_sections} capitulos para este producto digital. "
        f"La finalidad del producto es '{purpose}'. "
        # S1 (odd/tasks/executor-e2e-hardening.md): E2E run 13 showed a recipe-book
        # outline collapsing into 4 book-level sections with all 25 recipes in one
        # (a 10k+ token draft blowing the output cap). The cap above is not a target:
        # distribute a promised recipe/unit count into small recipe chapters.
        "Si el producto promete una cantidad de recetas o unidades (por ejemplo "
        "'25 recetas'), distribui el contenido principal en capitulos de recetas de "
        "aproximadamente 3 a 4 recetas cada uno (25 recetas -> unos 7 u 8 capitulos "
        "de recetas), ademas de las secciones de apoyo (intro, lista de compras, "
        "como usar, precio); cada capitulo debe poder generarse en una sola "
        "respuesta JSON. "
        f"Guia de elementos de formato candidatos para esa finalidad: "
        f"{json.dumps(guide_types, ensure_ascii=False)}. "
        f"Propone como maximo {max(1, get_settings().EXECUTOR_MAX_FORMAT_ELEMENTS)} "
        "elementos de formato, priorizando los que mas sumen al producto. "
        "Puedes agregar o quitar elementos segun el producto; cada elemento indica su "
        "tipo y un topic breve. "
        'Responde SOLO con JSON: {"outline": ["titulo", ...], ' 
        '"format_elements": [{"type": "...", "topic": "..."}]}. ' 
        f"Basic: {json.dumps(brief, ensure_ascii=False)}"
    )
    try:
        raw = call_executor_model(
            [{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        data = json.loads(raw)
        if isinstance(data, dict):
            outline = _sanitize_outline(data.get("outline"), max_sections)
            if outline:
                elements = _sanitize_format_elements(data.get("format_elements"))
                if not elements:
                    elements = _guide_elements(purpose)
                promised = promised_recipe_count({
                    "first_version": (brief.get("mvp_scope") or {}).get("first_version"),
                })
                violations = _outline_contract_violations(outline, promised, max_sections)
                warnings = []
                if violations:
                    hint = _outline_contract_hint(violations, promised, max_sections)
                    retry_outline, retry_violations = _repropose_outline(
                        prompt, hint, promised, max_sections
                    )
                    if retry_outline is not None and len(retry_violations) < len(violations):
                        outline = retry_outline
                        violations = retry_violations
                    if violations:
                        warnings.append(
                            "el outline no cumple el contrato del producto tras una "
                            "re-propuesta: " + "; ".join(violations)
                        )
                return outline, "llm", elements, warnings
    except (ServiceUnavailableError, json.JSONDecodeError, TypeError, ValueError):
        pass
    return (
        [_sanitize_title(item) for item in _fallback_outline(brief)][:max_sections],
        "derived",
        _guide_elements(purpose),
        [],
    )


# --- Media plan + bonus plan (S1/T1, odd/tasks/product-visual-media.md) ---
# Bonus derivation stays deterministic. Image queries are LLM-generated per section
# (T10/S1/S6) with a deterministic fallback when the model is unavailable, so a valid
# plan is always produced (even for the derived outline fallback); the backend treats
# absent fields as "no images, no bonuses".

_ACCENT_FREE = str.maketrans({"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ü": "u", "ñ": "n"})

_MEDIA_QUERY_MIN_WORDS = 3
_MEDIA_QUERY_MAX_WORDS = 6
# Cap para las queries que entrega el modelo: evita queries kilomtricas que
# degradan los resultados de Pexels/Pixabay (T10).
_LLM_QUERY_MAX_WORDS = 8
_QUERY_STOPWORDS = frozenset({
    "de", "del", "la", "los", "las", "el", "y", "o", "en", "con", "para", "por", "al",
    "un", "una", "the", "of", "and", "for", "to", "in", "with", "on", "your", "my",
})

# T10: la decision de "necesita imagen" se relajo — TODA seccion recibe imagen
# salvo las obviamente no visuales (guard: _MEDIA_SKIP_HINTS). Los hints de
# necesidad explicita (receta/ejercicio/...) ya no filtran: antes marcaban
# apenas ~1 de 10 capitulos (job d3630258) -> un solo imagen en todo el PDF.
_MEDIA_SKIP_HINTS = (
    "introduccion", "intro", "bienvenida", "welcome", "presentacion",
    "conclusion", "despedida", "closing", "final",
    "legal", "aviso", "privacidad", "terminos", "descargo", "disclaimer",
    "indice", "precio", "lanzamiento",
)

# Bonus types v1: weekly_planner + checklist (recipe_card deferred); only those
# keys may appear in bonus_plan. Mapping is deterministic by product_type/title.
_COOKING_HINTS = ("cooking", "cook", "recipes", "recipe", "cocina", "cocinar", "recetario", "receta")
# Spanish/running terms matter: titles like «Nutrición para corredores» normalize to
# accent-free lowercase, so hints must be written that way (L8, post-QA fix).
_FITNESS_HINTS = (
    "fitness", "workout", "ejercicio", "entrenamiento", "gym", "gimnasio",
    "correr", "corredor", "running", "maraton", "nutricion", "deporte", "atleta",
)

# "Capitulo 3: X", "Paso 1 - X", "3. X", "Seccion 2) X": leading numbering/markers.
_SECTION_NUMBER_RE = re.compile(
    r"^(?:cap(?:itulos|itulo)?|chapter|seccion|section|parte|part|paso|step|modulo|"
    r"module|unidad|unit|leccion|lesson)?\s*\d+\s*[.):\-]?\s*",
    re.IGNORECASE,
)


def _normalize_for_matching(text):
    """Lowercase + accent-free form used for keyword matching."""
    return str(text or "").lower().translate(_ACCENT_FREE)


def _strip_numbering(title):
    """Drop markdown markers and leading section numbering ("Capitulo 3:", "3.", ...)."""
    cleaned = str(title or "").strip().lstrip("#*-•· ")
    return _SECTION_NUMBER_RE.sub("", cleaned, count=1).strip().rstrip(":")


def _query_words(text):
    """Deterministic search-query tokens: lowercase, accent-free, alphanumeric only."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", _normalize_for_matching(text))
    return [word for word in cleaned.split() if word not in _QUERY_STOPWORDS]


def _section_needs_image(title):
    """Whether a stock image adds value for this section title.

    Relaxed (T10/S6): every section gets an image unless the title matches an
    obviously non-visual skip hint (intro/conclusion/legal/pricing).
    """
    normalized = _normalize_for_matching(_strip_numbering(title))
    return not any(hint in normalized for hint in _MEDIA_SKIP_HINTS)


def _build_image_query(title, spec):
    """Deterministic 3-6 word fallback search query: title words + niche + product-type
    keywords. Used when the model does not provide a query for the section (T10).
    Derived without any LLM call; padded deterministically so even a near-empty brief
    yields a usable query, and capped at 6 words.
    """
    words = []
    for source in (_strip_numbering(title), spec.get("niche"), spec.get("product_type")):
        for word in _query_words(source):
            if word not in words:
                words.append(word)
    for filler in ("digital", "product", "image"):
        if len(words) >= _MEDIA_QUERY_MIN_WORDS:
            break
        if filler not in words:
            words.append(filler)
    return " ".join(words[:_MEDIA_QUERY_MAX_WORDS])


def _sanitize_image_query(query):
    """Cap whitespace-collapsed model-provided search query at the word limit.

    Returns "" when nothing usable remains, so the caller falls back to the
    deterministic builder.
    """
    words = " ".join(str(query or "").split()).split()
    return " ".join(words[:_LLM_QUERY_MAX_WORDS])


def _sanitize_queries(raw):
    """Structural validation (S9, odd/tasks/executor-quality-wave-2.md): the
    queries payload must be an object whose values are non-empty strings.
    Malformed values are dropped so the section falls back to the deterministic
    query builder instead of coercing junk (e.g. 42 -> "42") into a query."""
    if not isinstance(raw, dict):
        return {}
    return {
        title: query
        for title, query in raw.items()
        if isinstance(title, str) and isinstance(query, str) and query.strip()
    }


def _propose_image_queries(spec, outline):
    """Ask the model for one relevant stock-image search query per section.

    Returns {section_title: query}; None when the model is unavailable or the
    payload is unusable, so the caller falls back to the deterministic query
    builder (T10/S1/S6 — replaces title-word concatenation). S9: the payload is
    validated structurally; a non-object response or malformed values drop to
    the deterministic builder.
    """
    context = {
        "title": spec.get("title"),
        "niche": spec.get("niche"),
        "product_type": spec.get("product_type"),
    }
    prompt = (
        "Para cada seccion del outline, propose una query de busqueda breve "
        "(2 a 6 palabras) para una foto de stock relevante a ESA seccion "
        "(bancos Pexels/Pixabay). La query debe describir que se ve en la foto, "
        "no el titulo del capitulo. "
        'Responde SOLO con JSON: {"queries": {"<titulo exacto de la seccion>": "<query>"}}. ' 
        f"Producto: {json.dumps(context, ensure_ascii=False)}. "
        f"Secciones: {json.dumps(outline, ensure_ascii=False)}"
    )
    try:
        raw = call_executor_model(
            [{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        data = json.loads(raw)
        queries = _sanitize_queries(data.get("queries")) if isinstance(data, dict) else {}
        if queries:
            return queries
    except (ServiceUnavailableError, json.JSONDecodeError, TypeError, ValueError):
        pass
    return None


def _build_media_plan(spec, outline):
    """One entry per outline section: {section, image_query, needed}.

    image_query: the LLM-generated query for the section when available,
    otherwise the deterministic title/niche derivation (T10 fallback).
    """
    llm_queries = _propose_image_queries(spec, outline) or {}
    plan = []
    for title in outline:
        query = _sanitize_image_query(llm_queries.get(title))
        if not query:
            query = _build_image_query(title, spec)
        plan.append({
            "section": title,
            "image_query": query,
            "needed": _section_needs_image(title),
        })
    return plan


def _derive_bonus_plan(spec):
    """Deterministic bonus types from product_type/title keywords (S1/T1)."""
    haystack = _normalize_for_matching(" ".join([
        str(spec.get("product_type") or ""),
        str(spec.get("title") or ""),
    ]))
    if any(hint in haystack for hint in _COOKING_HINTS):
        return ["weekly_planner", "checklist"]
    if any(hint in haystack for hint in _FITNESS_HINTS):
        return ["weekly_planner", "checklist"]
    return ["checklist"]


def product_planner(state: ExecutorState, config: RunnableConfig | None = None) -> dict:
    """Build the product spec from the brief, enriching the outline with the model.

    S3 (odd/tasks/executor-high-impact.md): records itself as current_node at start
    via the injected progress_reporter (best-effort; never interrupts the run).
    """
    report_node_progress(config, "product_planner")
    brief = state.get("brief") or {}
    spec = _derive_spec(brief)
    outline, source, format_elements, warnings = _propose_outline(brief, spec["purpose"])
    spec["outline"] = outline
    spec["outline_source"] = source
    spec["format_elements"] = format_elements
    if get_settings().EXECUTOR_MEDIA_PLAN_ENABLED:
        spec["media_plan"] = _build_media_plan(spec, outline)
        spec["bonus_plan"] = _derive_bonus_plan(spec)
    else:
        spec["media_plan"] = []
        spec["bonus_plan"] = []
    result = {"spec": spec}
    # S5: 'warnings' has no state reducer — inherit the pre-existing state warnings
    # (brief_loader's brief warnings) and append this node's contract warnings,
    # never overwrite them (same pattern as content_generator). Absent on the
    # untouched path so the result stays byte-identical for every valid outline
    # (product_planner runs on every job).
    merged_warnings = list(state.get("warnings") or []) + warnings
    if merged_warnings:
        result["warnings"] = merged_warnings
    return result