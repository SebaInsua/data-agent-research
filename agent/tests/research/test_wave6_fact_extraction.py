"""Wave 6 T2 (S1): local-LLM fact extraction over page text.

``extract_facts`` makes one Strata call (OpenAI-compatible, sync httpx) and
returns a validated facts dict ``{price, currency, rating, reviews_count,
sales_count, title, pain_points, claims}`` or ``None`` on ANY failure
(disabled, connection, non-200, timeout, unparseable JSON, schema violation)
— the sacred fallback pattern of ``llm_planner.plan_with_llm``. The LLM path
is exercised through httpx ``MockTransport`` (no network).
"""
import json
import logging

import httpx
import pytest

from app.services.research import fact_extraction


PAGE_TEXT = (
    "Plantilla Canva Repostería. Precio: $12 USD. Rating 4.8 con 132 reviews. "
    "500 ventas. Los vendedores se quejan de no saber diseño y de que Gumroad "
    "no trae tráfico propio."
)


# ---------------------------------------------------------------------------
# Helpers (no network: MockTransport through the module's client factory)
# ---------------------------------------------------------------------------

def _chat_response(content):
    return {"choices": [{"message": {"content": content}}]}


def _valid_facts():
    return {
        "price": 12.0,
        "currency": "USD",
        "rating": 4.8,
        "reviews_count": 132,
        "sales_count": 500,
        "title": "Plantilla Canva Repostería",
        "pain_points": ["no sé diseño", "Gumroad no trae tráfico"],
        "claims": ["apto para principiantes"],
    }


def _valid_content():
    return json.dumps(_valid_facts())


def _mock_llm(monkeypatch, handler, spy=None):
    """Inject a MockTransport-backed client through the module factory."""
    def factory(timeout):
        if spy is not None:
            spy.append(timeout)
        return httpx.Client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(fact_extraction, "_make_client", factory)


def _json_handler(content):
    def handler(request):
        return httpx.Response(200, json=_chat_response(content))
    return handler


def _capture_handler(sink, content):
    def handler(request):
        sink["request"] = request
        sink["payload"] = json.loads(request.content)
        return httpx.Response(200, json=_chat_response(content))
    return handler


def _enable(monkeypatch):
    monkeypatch.setenv("RESEARCH_FACT_EXTRACTION", "on")


# ---------------------------------------------------------------------------
# 1. Valid response -> validated facts dict
# ---------------------------------------------------------------------------

def test_valid_response_returns_all_fact_keys(monkeypatch):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(_valid_content()))

    facts = fact_extraction.extract_facts(PAGE_TEXT, market="plantillas digitales")

    assert set(facts.keys()) == {
        "price", "currency", "rating", "reviews_count", "sales_count",
        "title", "pain_points", "claims",
    }
    assert facts["price"] == 12.0
    assert facts["currency"] == "USD"
    assert facts["rating"] == 4.8
    assert facts["reviews_count"] == 132
    assert facts["sales_count"] == 500
    assert facts["title"] == "Plantilla Canva Repostería"
    assert facts["pain_points"] == ["no sé diseño", "Gumroad no trae tráfico"]
    assert facts["claims"] == ["apto para principiantes"]


def test_integer_numbers_are_normalized_to_float(monkeypatch):
    data = _valid_facts()
    data["price"] = 12
    data["rating"] = 5
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(json.dumps(data)))

    facts = fact_extraction.extract_facts(PAGE_TEXT)

    assert facts["price"] == 12.0
    assert isinstance(facts["price"], float)
    assert facts["rating"] == 5.0
    assert isinstance(facts["rating"], float)


def test_missing_optional_keys_become_none(monkeypatch):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(json.dumps({"price": 9.99})))

    facts = fact_extraction.extract_facts(PAGE_TEXT)

    assert facts["price"] == 9.99
    for key in ("currency", "rating", "reviews_count", "sales_count",
                "title", "pain_points", "claims"):
        assert facts[key] is None


def test_unknown_keys_are_ignored(monkeypatch):
    data = _valid_facts()
    data["notes"] = "extra junk from the model"
    data["source_url"] = "https://example.com"
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(json.dumps(data)))

    facts = fact_extraction.extract_facts(PAGE_TEXT)

    assert facts is not None
    assert "notes" not in facts
    assert "source_url" not in facts


def test_markdown_fenced_json_is_accepted(monkeypatch):
    fenced = "```json\n" + _valid_content() + "\n```"
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(fenced))

    facts = fact_extraction.extract_facts(PAGE_TEXT)

    assert facts is not None
    assert facts["price"] == 12.0


# ---------------------------------------------------------------------------
# 2. Flag opt-in: default off -> None without any HTTP call
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("flag", ["off", "0", "OFF", "Off", "", "no"])
def test_disabled_flag_makes_no_http_call(monkeypatch, flag):
    spy = []
    _mock_llm(monkeypatch, _json_handler(_valid_content()), spy=spy)
    monkeypatch.setenv("RESEARCH_FACT_EXTRACTION", flag)

    assert fact_extraction.extract_facts(PAGE_TEXT) is None
    assert spy == [], "no HTTP call may be made when the flag is disabled"


def test_unset_flag_stays_off_with_no_http_call(monkeypatch):
    monkeypatch.delenv("RESEARCH_FACT_EXTRACTION", raising=False)
    spy = []
    _mock_llm(monkeypatch, _json_handler(_valid_content()), spy=spy)

    assert fact_extraction.extract_facts(PAGE_TEXT) is None
    assert spy == []


@pytest.mark.parametrize("flag", ["1", "true", "yes", "on", "ON"])
def test_enabled_flag_values_use_the_llm_path(monkeypatch, flag):
    spy = []
    _mock_llm(monkeypatch, _json_handler(_valid_content()), spy=spy)
    monkeypatch.setenv("RESEARCH_FACT_EXTRACTION", flag)

    facts = fact_extraction.extract_facts(PAGE_TEXT)

    assert isinstance(facts, dict)
    assert spy == [fact_extraction.DEFAULT_TIMEOUT_SECONDS]


def test_empty_page_text_makes_no_http_call(monkeypatch):
    spy = []
    _mock_llm(monkeypatch, _json_handler(_valid_content()), spy=spy)
    _enable(monkeypatch)

    assert fact_extraction.extract_facts("") is None
    assert fact_extraction.extract_facts("   ") is None
    assert spy == []


# ---------------------------------------------------------------------------
# 3. Sacred fallback: HTTP/JSON/timeout failures -> None + WARNING, never raise
# ---------------------------------------------------------------------------

def test_connection_error_returns_none_and_warns(monkeypatch, caplog):
    def handler(request):
        raise httpx.ConnectError("connection refused")

    _enable(monkeypatch)
    _mock_llm(monkeypatch, handler)
    with caplog.at_level(logging.WARNING, logger="app.services.research.fact_extraction"):
        result = fact_extraction.extract_facts(PAGE_TEXT)

    assert result is None
    assert any(record.levelno == logging.WARNING for record in caplog.records)


def test_timeout_returns_none_and_warns(monkeypatch, caplog):
    def handler(request):
        raise httpx.ReadTimeout("timed out")

    _enable(monkeypatch)
    _mock_llm(monkeypatch, handler)
    with caplog.at_level(logging.WARNING, logger="app.services.research.fact_extraction"):
        result = fact_extraction.extract_facts(PAGE_TEXT)

    assert result is None
    assert any(record.levelno == logging.WARNING for record in caplog.records)


def test_http_500_returns_none_and_warns(monkeypatch, caplog):
    def handler(request):
        return httpx.Response(500, json={"error": "boom"})

    _enable(monkeypatch)
    _mock_llm(monkeypatch, handler)
    with caplog.at_level(logging.WARNING, logger="app.services.research.fact_extraction"):
        result = fact_extraction.extract_facts(PAGE_TEXT)

    assert result is None
    assert any("HTTP 500" in record.getMessage() for record in caplog.records)


def test_malformed_response_body_returns_none(monkeypatch):
    def handler(request):
        return httpx.Response(200, json={"foo": "bar"})  # no choices/message

    _enable(monkeypatch)
    _mock_llm(monkeypatch, handler)

    assert fact_extraction.extract_facts(PAGE_TEXT) is None


def test_garbage_content_returns_none(monkeypatch):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler("Lo siento, no puedo ayudar con eso."))

    assert fact_extraction.extract_facts(PAGE_TEXT) is None


def test_non_dict_json_returns_none(monkeypatch):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(json.dumps([1, 2, 3])))

    assert fact_extraction.extract_facts(PAGE_TEXT) is None


# ---------------------------------------------------------------------------
# 4. Strict validation: types / ranges / caps -> None
# ---------------------------------------------------------------------------

def _facts_from(mutate):
    data = _valid_facts()
    mutate(data)
    return json.dumps(data)


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(price=-1.0),
    lambda d: d.update(price="12"),
    lambda d: d.update(price=True),
    lambda d: d.update(rating=6.5),
    lambda d: d.update(rating=-0.5),
    lambda d: d.update(rating="4.8"),
    lambda d: d.update(reviews_count=-5),
    lambda d: d.update(reviews_count=1.5),
    lambda d: d.update(reviews_count="132"),
    lambda d: d.update(sales_count=-1),
    lambda d: d.update(sales_count=True),
    lambda d: d.update(currency="US Dollar!"),
    lambda d: d.update(currency=123),
    lambda d: d.update(title="x" * 201),
    lambda d: d.update(pain_points="no es lista"),
    lambda d: d.update(claims={"a": 1}),
    lambda d: d.update(pain_points=["item" * 101]),  # > 300 chars
    lambda d: d.update(claims=["c"] * 11),           # > 10 items
])
def test_schema_violations_return_none(monkeypatch, mutate):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(_facts_from(mutate)))

    assert fact_extraction.extract_facts(PAGE_TEXT) is None


def test_at_caps_values_are_accepted(monkeypatch):
    data = _valid_facts()
    data["currency"] = "ARSS"[:5]
    data["title"] = "t" * 200
    data["rating"] = 5.0
    data["price"] = 0.0
    data["pain_points"] = ["p" * 300] * 10
    data["claims"] = []
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(json.dumps(data)))

    facts = fact_extraction.extract_facts(PAGE_TEXT)

    assert facts is not None
    assert facts["price"] == 0.0
    assert facts["rating"] == 5.0
    assert len(facts["pain_points"]) == 10
    assert facts["claims"] == []


def test_non_string_list_items_are_dropped(monkeypatch):
    data = _valid_facts()
    data["pain_points"] = ["real pain", 5, None, {"k": 1}, "otro pain"]
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(json.dumps(data)))

    facts = fact_extraction.extract_facts(PAGE_TEXT)

    assert facts["pain_points"] == ["real pain", "otro pain"]


# ---------------------------------------------------------------------------
# 5. Prompt content: field spec, market context, input cap
# ---------------------------------------------------------------------------

def test_prompt_specifies_fields_and_rules(monkeypatch):
    sink = {}
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _capture_handler(sink, _valid_content()))

    fact_extraction.extract_facts(PAGE_TEXT)

    text = " ".join(message["content"] for message in sink["payload"]["messages"])
    for key in ("price", "currency", "rating", "reviews_count",
                "sales_count", "title", "pain_points", "claims"):
        assert key in text
    assert "JSON" in text
    assert "$12 USD" in text  # page text is included
    assert "between 0 and 5" in text  # rating range stated


def test_market_context_included_when_given(monkeypatch):
    sink = {}
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _capture_handler(sink, _valid_content()))

    fact_extraction.extract_facts(PAGE_TEXT, market="plantillas digitales")

    text = " ".join(message["content"] for message in sink["payload"]["messages"])
    assert "plantillas digitales" in text


def test_market_context_absent_when_not_given(monkeypatch):
    sink = {}
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _capture_handler(sink, _valid_content()))

    fact_extraction.extract_facts(PAGE_TEXT)

    text = " ".join(message["content"] for message in sink["payload"]["messages"])
    assert "Market context" not in text


def test_input_is_capped_to_8000_chars(monkeypatch):
    sink = {}
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _capture_handler(sink, _valid_content()))

    long_text = "A" * 8000 + "SENTINEL_TAIL" + "B" * 1000
    fact_extraction.extract_facts(long_text)

    text = " ".join(message["content"] for message in sink["payload"]["messages"])
    assert "SENTINEL_TAIL" not in text, "input beyond the cap must be truncated"
    assert "A" * 100 in text


# ---------------------------------------------------------------------------
# 6. Env overrides read at call time (same convention as llm_planner)
# ---------------------------------------------------------------------------

def test_env_overrides_and_timeout_are_read_at_call_time(monkeypatch):
    spy = []
    sink = {}
    _mock_llm(monkeypatch, _capture_handler(sink, _valid_content()), spy=spy)
    monkeypatch.setenv("RESEARCH_FACT_EXTRACTION", "on")
    monkeypatch.setenv(
        "RESEARCH_FACT_LLM_URL", "http://strata.test:9999/v1/chat/completions"
    )
    monkeypatch.setenv("RESEARCH_FACT_LLM_MODEL", "some-model")
    monkeypatch.setenv("RESEARCH_FACT_LLM_TIMEOUT", "5")

    fact_extraction.extract_facts(PAGE_TEXT)

    assert str(sink["request"].url) == "http://strata.test:9999/v1/chat/completions"
    assert sink["payload"]["model"] == "some-model"
    assert spy == [5.0]


def test_defaults_match_the_contract(monkeypatch):
    monkeypatch.delenv("RESEARCH_FACT_LLM_URL", raising=False)
    monkeypatch.delenv("RESEARCH_FACT_LLM_MODEL", raising=False)
    monkeypatch.delenv("RESEARCH_FACT_LLM_TIMEOUT", raising=False)

    url, model, timeout = fact_extraction._read_config()

    assert url == "http://localhost:8080/v1/chat/completions"
    assert model == "qwen4-35b-a3b-custom-qwen4-35b-a3b-uncensored-q4-k-m"
    assert timeout == 120.0