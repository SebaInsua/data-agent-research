"""LLM research planner (research-wave-5 T1, D12/S1).

The deterministic planner (app.nodes.research.planner) retired its LLM path in
dic-2026 because the remote Ollama call blocked up to 120s and raised
ServiceUnavailableError. Strata now serves a local OpenAI-compatible model at
`:8080`, so the LLM planner is re-introduced here — with strict output
validation and deterministic fallback: ``plan_with_llm`` returns ``None`` on
ANY failure (disabled, connection error, non-200, timeout, unparseable JSON,
schema violation) so ``build_research_plan`` can run its unchanged
deterministic path. The fallback is sacred: nothing in this module raises into
the planner; every failure is logged and degrades.

Env config (read at call time, not import time):
- ``RESEARCH_PLANNER_LLM``: opt-in. ``"1"``/``"true"``/``"yes"``/``"on"`` enable
  the LLM path; unset, ``"off"``, ``"0"`` or any other value stays deterministic.
  Opt-in mirrors the repo convention for experimental providers
  (``search_provider._env_flag``: RESEARCH_USE_TAVILY/EXA) and keeps the test
  suite hermetic with or without Strata running.
- ``RESEARCH_PLANNER_LLM_URL``: default ``http://localhost:8080/v1/chat/completions``.
- ``RESEARCH_PLANNER_LLM_MODEL``: default ``qwen4-35b-a3b-custom-qwen4-35b-a3b-uncensored-q4-k-m``.
- ``RESEARCH_PLANNER_LLM_TIMEOUT``: seconds, default 90.
"""
import json
import logging
import os

import httpx

_LOGGER = logging.getLogger(__name__)

DEFAULT_URL = "http://localhost:8080/v1/chat/completions"
DEFAULT_MODEL = "qwen4-35b-a3b-custom-qwen4-35b-a3b-uncensored-q4-k-m"
DEFAULT_TIMEOUT_SECONDS = 90.0
# Opt-in flag (research-wave-5, documented choice): the planner stays on the
# deterministic path unless the flag is explicitly enabled, so the suite never
# reaches Strata unless a test opts in. "off"/"0" and unset stay deterministic.
_ENABLED_VALUES = ("1", "true", "yes", "on")

# Validation bounds. Caps mirror the baseline/allowance spirit of
# tests/research/test_research_planner.py (BASELINE_COUNTS + allowances):
# demand 5+4=9, competitors 5+2=7, problems 10+2=12; floor >= 3 per area.
MAX_QUERY_LENGTH = 200
MIN_AREA_QUERIES = 3
MARKET_VALIDATION_AREAS = ("demand", "competitors", "problems")
NICHE_AREAS = ("demand", "competition", "commercial")
AREA_COUNT_CAPS = {
    "demand": 9,
    "competitors": 7,
    "problems": 12,
    "competition": 12,
    "commercial": 12,
}
# The LLM must not invent its own task shape.
TASK_KEYS = {"area", "queries"}
# Catalog entries keep the exact keys of _build_niche_catalog entries.
CATALOG_ENTRY_KEYS = {"niche", "suggested_product"}
CATALOG_MIN_ENTRIES = 2
CATALOG_MAX_ENTRIES = 8

# wave-2 lesson (research-wave-2 T4): twitter/instagram/facebook/x.com tokens
# attract social and podcast noise instead of indexable evidence. The prompt
# forbids them; the deterministic planner already strips them.
_SOCIAL_TOKEN_RULE = (
    "Do NOT include social-domain tokens (twitter, instagram, facebook, "
    "x.com): they attract social and podcast noise instead of indexable evidence."
)


def _llm_enabled() -> bool:
    """RESEARCH_PLANNER_LLM opt-in: enabled only for "1"/"true"/"yes"/"on".
    Read at call time so tests and runtime toggles never depend on import
    order."""
    value = os.getenv("RESEARCH_PLANNER_LLM", "").strip().lower()
    return value in _ENABLED_VALUES


def _read_config() -> tuple[str, str, float]:
    url = os.getenv("RESEARCH_PLANNER_LLM_URL", DEFAULT_URL).strip() or DEFAULT_URL
    model = os.getenv("RESEARCH_PLANNER_LLM_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    try:
        timeout = float(os.getenv("RESEARCH_PLANNER_LLM_TIMEOUT", DEFAULT_TIMEOUT_SECONDS))
    except ValueError:
        timeout = DEFAULT_TIMEOUT_SECONDS
    if timeout <= 0:
        timeout = DEFAULT_TIMEOUT_SECONDS
    return url, model, timeout


def _make_client(timeout: float) -> httpx.Client:
    """Client factory indirection so tests can inject a MockTransport client."""
    return httpx.Client(timeout=timeout)


def _language_name(language: str) -> str:
    if language.startswith("es"):
        return "Spanish"
    if language.startswith("en"):
        return "English"
    return language


def _build_messages(state: dict, research_type: str) -> list[dict]:
    """Prompt for one call: market/segment/objective/geography/language aware,
    niche_discovery adds the deterministic catalog as a PRIOR."""
    market = (state.get("market") or "").strip()
    segment = (state.get("target_segment") or "").strip()
    objective = (state.get("objective") or "").strip()
    geography = (state.get("geography") or "").strip() or "Argentina"
    language = (state.get("language") or "").strip() or "es"
    language_name = _language_name(language)

    system = (
        "You are a precise research planner for a digital-products market "
        "research agent. Answer with a single JSON object only: no prose, no "
        "explanations, no markdown fences."
    )

    context_lines = [
        f"Market: {market}",
        f"Target segment: {segment}" if segment else "Target segment: general audience",
    ]
    if objective:
        context_lines.append(f"Objective: {objective}")
    context_lines.append(f"Geography: {geography}")
    context_lines.append(f"Language: {language}")
    header = "\n".join(context_lines)

    if research_type == "niche_discovery":
        # Lazy import: planner.py imports this module, so the catalog helper
        # is resolved at call time to avoid an import cycle.
        from app.nodes.research.planner import _build_niche_catalog

        prior = _build_niche_catalog(market, state.get("target_segment"))
        prior_lines = []
        for entry in prior:
            prior_lines.append(
                '- {"niche": "' + entry["niche"] + '", '
                '"suggested_product": "' + entry["suggested_product"] + '"}'
            )
        user = (
            f"{header}\n\n"
            "A deterministic candidate catalog is provided as a PRIOR. Improve "
            "or extend these niches; keep at most 8 entries, each with exactly "
            "the same keys (\"niche\", \"suggested_product\"), anchored to the "
            "market and segment above.\n\n"
            "Prior catalog:\n" + "\n".join(prior_lines) + "\n\n"
            "Return a JSON object with exactly this shape:\n"
            '{"niche_catalog": [{"niche": "...", "suggested_product": "..."}], '
            '"tasks": [{"area": "demand", "queries": ["..."]}, '
            '{"area": "competition", "queries": ["..."]}, '
            '{"area": "commercial", "queries": ["..."]}]}\n\n'
            "Rules:\n"
            '- "niche_catalog": 2-8 entries, keys exactly "niche" and '
            '"suggested_product".\n'
            '- area "demand": 3-7 queries about demand and search trends for '
            "the niches.\n"
            '- area "competition": 3-7 queries about saturation and number of '
            "sellers.\n"
            '- area "commercial": 3-7 queries about sales and price evidence '
            "on marketplaces (e.g. Gumroad).\n"
            f"- Write the queries in {language_name} ({language}).\n"
            "- Each query must be at most 200 characters.\n"
            f"- {_SOCIAL_TOKEN_RULE}\n"
            "- Queries must be concrete and anchored to the niches; no generic "
            "filler."
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    user = (
        f"{header}\n\n"
        "Create search-engine queries for three research areas of this market.\n\n"
        "Return a JSON object with exactly this shape:\n"
        '{"tasks": [{"area": "demand", "queries": ["..."]}, '
        '{"area": "competitors", "queries": ["..."]}, '
        '{"area": "problems", "queries": ["..."]}]}\n\n'
        "Rules:\n"
        '- area "demand": 5-7 queries about demand, search trends and buyers.\n'
        '- area "competitors": 5-7 queries about competing platforms, products '
        "and prices.\n"
        '- area "problems": 8-10 queries phrased as real pain points '
        "(complaints or struggles the audience actually types).\n"
        f"- Write the queries in {language_name} ({language}).\n"
        "- Each query must be at most 200 characters.\n"
        f"- {_SOCIAL_TOKEN_RULE}\n"
        "- Queries must be concrete and anchored to the market above; no "
        "generic filler."
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _parse_json(content) -> object | None:
    """Strict-ish JSON parse: plain object only, with a lenient strip of a
    surrounding markdown code fence (local models often wrap output)."""
    if not isinstance(content, str):
        return None
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.startswith("json"):
            text = text[4:].strip()
    try:
        return json.loads(text)
    except ValueError:
        return None


def _validate_queries(area: str, queries) -> bool:
    if not isinstance(queries, list):
        return False
    cap = AREA_COUNT_CAPS.get(area)
    if cap is None:
        return False
    if not MIN_AREA_QUERIES <= len(queries) <= cap:
        return False
    for query in queries:
        if not isinstance(query, str) or not query.strip():
            return False
        if len(query) > MAX_QUERY_LENGTH:
            return False
    return True


def _validate_catalog(catalog) -> bool:
    if not isinstance(catalog, list):
        return False
    if not CATALOG_MIN_ENTRIES <= len(catalog) <= CATALOG_MAX_ENTRIES:
        return False
    for entry in catalog:
        if not isinstance(entry, dict):
            return False
        if set(entry.keys()) != CATALOG_ENTRY_KEYS:
            return False
        for value in entry.values():
            if not isinstance(value, str) or not value.strip():
                return False
    return True


def _scope_niche_queries(queries, entry, area):
    """Weave the catalog niche — and its suggested product in the commercial
    area — into every LLM query (research-pipeline-strategies S2.1).

    The audited LLM path shared the SAME area queries across every catalog
    entry, so attribution by query repr was ambiguous. Scoping per niche
    keeps the LLM's phrasing as the query prefix (order preserved) and makes
    each niche's task list distinct.
    """
    niche = entry["niche"].strip()
    product = (entry.get("suggested_product") or "").strip()
    scoped = []
    for query in queries:
        text = f'{str(query).strip()} "{niche}"'
        if area == "commercial" and product:
            text = f'{text} "{product}"'
        scoped.append(text)
    return scoped


def _validate_plan(data, research_type: str) -> dict | None:
    """Strict validation of the model output. Returns the plan dict in the
    shape ``build_research_plan`` produces, or None on any violation."""
    if not isinstance(data, dict):
        return None
    tasks = data.get("tasks")
    if not isinstance(tasks, list):
        return None

    required = (
        MARKET_VALIDATION_AREAS
        if research_type == "market_validation"
        else NICHE_AREAS
    )
    by_area = {}
    for task in tasks:
        if not isinstance(task, dict) or set(task.keys()) != TASK_KEYS:
            return None  # junk/missing keys in a task
        area = task["area"]
        if area not in required or area in by_area:
            return None  # unknown or duplicated area
        if not _validate_queries(area, task["queries"]):
            return None
        by_area[area] = task
    if set(by_area.keys()) != set(required):
        return None  # missing required area

    if research_type == "niche_discovery":
        catalog = data.get("niche_catalog")
        if not _validate_catalog(catalog):
            return None
        plan_tasks = []
        # Same shape as the deterministic niche plan: one task per
        # (catalog entry x area), so per-niche attribution (S2.1/S3) and the
        # report's niche ranking keep working. Queries are scoped per niche
        # (S2.1): shared area queries made attribution ambiguous.
        for entry in catalog:
            for area in NICHE_AREAS:
                plan_tasks.append({
                    "area": area,
                    "niche": entry["niche"],
                    "queries": _scope_niche_queries(
                        by_area[area]["queries"], entry, area
                    ),
                })
        return {
            "research_plan": plan_tasks,
            "status": "researching",
            "niche_catalog": catalog,
        }

    plan_tasks = [
        {"area": area, "queries": list(by_area[area]["queries"])}
        for area in required
    ]
    return {"research_plan": plan_tasks, "status": "researching"}


def plan_with_llm(state: dict) -> dict | None:
    """Validated LLM research plan for ``state``, or ``None`` on ANY failure.

    Never raises: disabled, connection error, non-200, timeout, unparseable
    JSON and schema violations all log and return ``None`` so the caller can
    fall back to the deterministic planner. The returned dict has the shape
    ``build_research_plan`` produces (``research_plan`` tasks plus ``status``,
    and ``niche_catalog`` for niche_discovery).
    """
    if not _llm_enabled():
        _LOGGER.debug(
            "llm planner disabled (RESEARCH_PLANNER_LLM) -> deterministic"
        )
        return None
    try:
        url, model, timeout = _read_config()
        research_type = state.get("research_type") or "market_validation"
        if research_type not in ("market_validation", "niche_discovery"):
            _LOGGER.warning(
                "llm planner: unsupported research_type %r -> deterministic fallback",
                research_type,
            )
            return None
        payload = {
            "model": model,
            "messages": _build_messages(state, research_type),
            "temperature": 0.2,
        }
        with _make_client(timeout) as client:
            response = client.post(url, json=payload)
        if response.status_code != 200:
            _LOGGER.warning(
                "llm planner: HTTP %s -> deterministic fallback",
                response.status_code,
            )
            return None
        content = response.json()["choices"][0]["message"]["content"]
        data = _parse_json(content)
        if data is None:
            _LOGGER.warning(
                "llm planner: unparseable JSON -> deterministic fallback"
            )
            return None
        plan = _validate_plan(data, research_type)
        if plan is None:
            _LOGGER.warning(
                "llm planner: schema violation (%s) -> deterministic fallback",
                research_type,
            )
            return None
        _LOGGER.info("llm planner: accepted %s plan", research_type)
        return plan
    except Exception as exc:  # sacred fallback: never leak a raise into the planner
        _LOGGER.warning(
            "llm planner: %s: %s -> deterministic fallback",
            type(exc).__name__,
            exc,
        )
        return None