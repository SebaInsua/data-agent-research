"""Local-LLM fact extraction over page text (research-wave-6 T2 / S1).

One Strata call (OpenAI-compatible, sync httpx) turns a page's clean text
into structured facts: ``{price, currency, rating, reviews_count,
sales_count, title, pain_points[], claims[]}``. This is what moves research
evidence from "links + snippets" to "extracted facts".

The sacred fallback pattern mirrors ``llm_planner.plan_with_llm``:
``extract_facts`` returns ``None`` on ANY failure (disabled, empty input,
connection error, non-200, timeout, unparseable JSON, schema violation) and
never raises — every failure is logged as WARNING and degrades.

Env config (read at call time, not import time — same convention as
``llm_planner``):
- ``RESEARCH_FACT_EXTRACTION``: opt-in. ``"1"``/``"true"``/``"yes"``/``"on"``
  enable the LLM call; unset, ``"off"``, ``"0"`` or any other value keeps the
  suite hermetic (``extract_facts`` returns ``None`` without calling).
- ``RESEARCH_FACT_LLM_URL``: default ``http://localhost:8080/v1/chat/completions``.
- ``RESEARCH_FACT_LLM_MODEL``: default ``qwen4-35b-a3b-custom-qwen4-35b-a3b-uncensored-q4-k-m``.
- ``RESEARCH_FACT_LLM_TIMEOUT``: seconds, default 60.

Validation is strict → ``None`` on any violation: top-level dict; ``price``
int/float ≥ 0 (bool rejected, normalized to float) or None; ``currency`` str
≤ 5 chars or None; ``rating`` int/float 0–5 or None; ``reviews_count`` /
``sales_count`` int ≥ 0 or None; ``title`` str ≤ 200 chars or None;
``pain_points`` / ``claims`` lists of ≤ 10 strings each ≤ 300 chars. The only
documented leniency: non-str items inside those lists are dropped. Unknown
keys are ignored; missing keys become ``None``.
"""
import logging
import math
import os

import httpx

from app.services.research.llm_planner import _parse_json

_LOGGER = logging.getLogger(__name__)

DEFAULT_URL = "http://localhost:8080/v1/chat/completions"
DEFAULT_MODEL = "qwen4-35b-a3b-custom-qwen4-35b-a3b-uncensored-q4-k-m"
DEFAULT_TIMEOUT_SECONDS = 120.0
# Opt-in flag (same documented convention as llm_planner / search_provider).
_ENABLED_VALUES = ("1", "true", "yes", "on")

# Input cap: only the first ~8000 chars of the page text reach the model.
INPUT_CHAR_CAP = 8000

# Validation bounds.
FACT_KEYS = (
    "price", "currency", "rating", "reviews_count",
    "sales_count", "title", "pain_points", "claims",
)
MAX_CURRENCY_LENGTH = 5
MAX_TITLE_LENGTH = 200
MAX_LIST_ITEMS = 10
MAX_ITEM_LENGTH = 300


def _fact_enabled() -> bool:
    """RESEARCH_FACT_EXTRACTION opt-in: enabled only for "1"/"true"/"yes"/"on".
    Read at call time so tests and runtime toggles never depend on import
    order."""
    value = os.getenv("RESEARCH_FACT_EXTRACTION", "").strip().lower()
    return value in _ENABLED_VALUES


def _read_config() -> tuple[str, str, float]:
    url = os.getenv("RESEARCH_FACT_LLM_URL", DEFAULT_URL).strip() or DEFAULT_URL
    model = os.getenv("RESEARCH_FACT_LLM_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    try:
        timeout = float(os.getenv("RESEARCH_FACT_LLM_TIMEOUT", DEFAULT_TIMEOUT_SECONDS))
    except ValueError:
        timeout = DEFAULT_TIMEOUT_SECONDS
    if timeout <= 0:
        timeout = DEFAULT_TIMEOUT_SECONDS
    return url, model, timeout


def _make_client(timeout: float) -> httpx.Client:
    """Client factory indirection so tests can inject a MockTransport client
    (identical pattern to llm_planner._make_client)."""
    return httpx.Client(timeout=timeout)


def _validate_number(value, minimum=None, maximum=None):
    """int/float within [minimum, maximum]; bool and non-numbers rejected.
    Returns (ok, float_value)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False, None
    number = float(value)
    if not math.isfinite(number):
        return False, None
    if minimum is not None and number < minimum:
        return False, None
    if maximum is not None and number > maximum:
        return False, None
    return True, number


def _validate_int(value):
    """int ≥ 0; bool rejected. Returns (ok, int_value)."""
    if isinstance(value, bool) or not isinstance(value, int):
        return False, None
    if value < 0:
        return False, None
    return True, value


def _validate_optional_str(value, max_length):
    """None or str ≤ max_length. Returns (ok, value)."""
    if value is None:
        return True, None
    if not isinstance(value, str) or len(value) > max_length:
        return False, None
    return True, value


def _validate_str_list(value):
    """None → (True, None); list → (True, cleaned) after DROPPING non-str
    items (the only documented leniency). Violations: not a list, more than
    MAX_LIST_ITEMS items, or an item longer than MAX_ITEM_LENGTH.
    Returns (ok, value)."""
    if value is None:
        return True, None
    if not isinstance(value, list):
        return False, None
    if len(value) > MAX_LIST_ITEMS:
        return False, None
    cleaned = []
    for item in value:
        if not isinstance(item, str):
            continue  # drop non-str items
        if len(item) > MAX_ITEM_LENGTH:
            return False, None  # strict cap on item length
        cleaned.append(item)
    return True, cleaned


def _validate_facts(data) -> dict | None:
    """Strict validation of the model output. Returns the facts dict with all
    FACT_KEYS (missing/absent → None), or None on any violation. Unknown keys
    are ignored."""
    if not isinstance(data, dict):
        return None

    result = {key: None for key in FACT_KEYS}

    price = data.get("price")
    if price is not None:
        ok, price = _validate_number(price, minimum=0.0)
        if not ok:
            return None
        result["price"] = price

    ok, currency = _validate_optional_str(data.get("currency"), MAX_CURRENCY_LENGTH)
    if not ok:
        return None
    result["currency"] = currency

    rating = data.get("rating")
    if rating is not None:
        ok, rating = _validate_number(rating, minimum=0.0, maximum=5.0)
        if not ok:
            return None
        result["rating"] = rating

    for key in ("reviews_count", "sales_count"):
        value = data.get(key)
        if value is not None:
            ok, value = _validate_int(value)
            if not ok:
                return None
        result[key] = value

    ok, title = _validate_optional_str(data.get("title"), MAX_TITLE_LENGTH)
    if not ok:
        return None
    result["title"] = title

    for key in ("pain_points", "claims"):
        ok, value = _validate_str_list(data.get(key))
        if not ok:
            return None
        result[key] = value

    return result


def _build_messages(page_text: str, market: str | None) -> list[dict]:
    """Prompt for one call: extractor role, JSON-only output, field spec with
    types and ranges, optional market context, input capped to INPUT_CHAR_CAP."""
    system = (
        "You are a precise fact-extraction engine for a digital-products "
        "market research agent. Answer with a single JSON object only: no "
        "prose, no explanations, no markdown fences."
    )

    context_lines = []
    market = (market or "").strip()
    if market:
        context_lines.append(f"Market context: {market}")
    header = "\n".join(context_lines)

    user = (
        "Extract structured facts from the page text below. Use null for any "
        "field the page does not state; never invent values.\n\n"
        "Return a JSON object with exactly these keys:\n"
        '- "price": number >= 0 or null — the product price.\n'
        '- "currency": string, at most 5 characters (e.g. "USD", "ARS") or null.\n'
        '- "rating": number between 0 and 5 or null.\n'
        '- "reviews_count": integer >= 0 or null.\n'
        '- "sales_count": integer >= 0 or null.\n'
        '- "title": string, at most 200 characters, or null — the page/product title.\n'
        '- "pain_points": list of at most 10 strings, each at most 300 '
        "characters, or null — complaints or struggles the audience expresses.\n"
        '- "claims": list of at most 10 strings, each at most 300 characters, '
        "or null — promises or marketing claims the page makes.\n\n"
        "Rules:\n"
        "- JSON only; no prose, no markdown fences.\n"
        "- Every value must come from the page text; use null when absent.\n"
    )
    if header:
        user = header + "\n\n" + user

    user += "\nPage text:\n" + page_text[:INPUT_CHAR_CAP]
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def extract_facts(page_text: str, market: str | None = None) -> dict | None:
    """Validated facts for ``page_text``, or ``None`` on ANY failure.

    Never raises: disabled, empty input, connection error, non-200, timeout,
    unparseable JSON and schema violations all log and return ``None`` so the
    caller keeps working without facts. The returned dict always has the keys
    ``price``, ``currency``, ``rating``, ``reviews_count``, ``sales_count``,
    ``title``, ``pain_points``, ``claims`` (missing → ``None``).
    """
    if not _fact_enabled():
        _LOGGER.debug(
            "fact extraction disabled (RESEARCH_FACT_EXTRACTION) -> no facts"
        )
        return None
    if not isinstance(page_text, str) or not page_text.strip():
        _LOGGER.debug("fact extraction: empty page text -> no facts")
        return None
    try:
        url, model, timeout = _read_config()
        payload = {
            "model": model,
            "messages": _build_messages(page_text, market),
            "temperature": 0.0,
        }
        with _make_client(timeout) as client:
            response = client.post(url, json=payload)
        if response.status_code != 200:
            _LOGGER.warning(
                "fact extraction: HTTP %s -> no facts", response.status_code
            )
            return None
        content = response.json()["choices"][0]["message"]["content"]
        data = _parse_json(content)
        if data is None:
            _LOGGER.warning(
                "fact extraction: unparseable JSON -> no facts"
            )
            return None
        facts = _validate_facts(data)
        if facts is None:
            _LOGGER.warning(
                "fact extraction: schema violation -> no facts"
            )
            return None
        _LOGGER.info("fact extraction: accepted facts")
        return facts
    except Exception as exc:  # sacred fallback: never leak a raise into the caller
        _LOGGER.warning(
            "fact extraction: %s: %s -> no facts",
            type(exc).__name__, exc,
        )
        return None