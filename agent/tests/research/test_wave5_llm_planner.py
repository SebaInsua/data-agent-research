"""Wave 5 T1/T2 (D12/S1): LLM research planner with strict output validation
and deterministic fallback on ANY failure.

The LLM path is exercised through httpx ``MockTransport`` (no network). The
fallback is sacred: no LLM failure (disabled, connection error, non-200,
timeout, unparseable JSON, schema violation) may raise out of
``build_research_plan`` or skip the variation/demand-signal appending.
"""
import json
import logging

import httpx
import pytest

from app.nodes.research.planner import build_research_plan
from app.services.research import llm_planner


BASE_STATE = {
    "market": "plantillas digitales",
    "target_segment": "repostería casera",
    "objective": "Encontrar problemas que puedan resolverse con plantillas",
    "geography": "Argentina",
    "language": "es",
}

NICHE_STATE = {**BASE_STATE, "research_type": "niche_discovery"}


# ---------------------------------------------------------------------------
# Helpers (no network: MockTransport through the module's client factory)
# ---------------------------------------------------------------------------

def _chat_response(content):
    return {"choices": [{"message": {"content": content}}]}


def _valid_market_data():
    return {
        "tasks": [
            {"area": "demand",
             "queries": [f"demanda plantillas digitales tendencia {i} Argentina" for i in range(5)]},
            {"area": "competitors",
             "queries": [f"competencia plantillas digitales precios {i}" for i in range(5)]},
            {"area": "problems",
             "queries": [f"problema vendedores digitales dificultad {i}" for i in range(8)]},
        ]
    }


def _valid_market_content():
    return json.dumps(_valid_market_data())


NICHE_CATALOG = [
    {"niche": "recetas semanales para cocineros caseros",
     "suggested_product": "Ebook de menús semanales"},
    {"niche": "checklists de producción para panaderos artesanales",
     "suggested_product": "Pack de checklists de producción"},
    {"niche": "control de costos para repostería casera",
     "suggested_product": "Planilla de costos y precios"},
]


def _valid_niche_data():
    return {
        "niche_catalog": NICHE_CATALOG,
        "tasks": [
            {"area": "demand",
             "queries": ["demanda recetas caseras tendencias Argentina",
                         "Google Trends menús semanales interés",
                         "buyers recipes homemade demand trends"]},
            {"area": "competition",
             "queries": ["competencia recetas caseras saturación vendedores",
                         "más vendidos best sellers marketplaces recetas",
                         "sellers count homemade recipes competition"]},
            {"area": "commercial",
             "queries": ["site:gumroad.com recetas caseras precio ventas",
                         "ebook menús semanales precio ventas",
                         "plantilla costos repostería precio ventas"]},
        ],
    }


def _valid_niche_content():
    return json.dumps(_valid_niche_data())


def _mock_llm(monkeypatch, handler, spy=None):
    """Inject a MockTransport-backed client through the module factory."""
    def factory(timeout):
        if spy is not None:
            spy.append(timeout)
        return httpx.Client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(llm_planner, "_make_client", factory)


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
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "on")


def _deterministic_reference(monkeypatch, state):
    """The deterministic plan, with the LLM path disabled."""
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "off")
    return build_research_plan(dict(state))


def _assert_fallback(monkeypatch, handler, state=None):
    """LLM path fails -> build_research_plan equals the deterministic plan."""
    state = state or BASE_STATE
    _enable(monkeypatch)
    _mock_llm(monkeypatch, handler)
    got = build_research_plan(dict(state))
    expected = _deterministic_reference(monkeypatch, state)
    assert got == expected


def _fallback_from_content(monkeypatch, content, state=None):
    _assert_fallback(monkeypatch, _json_handler(content), state=state)


def _mutated_market_content(mutate):
    data = _valid_market_data()
    mutate(data)
    return json.dumps(data)


# ---------------------------------------------------------------------------
# 1. Valid response -> LLM plan used, variations/demand signals still applied
# ---------------------------------------------------------------------------

def test_valid_llm_response_is_plan_base_with_variations_appended(monkeypatch):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(_valid_market_content()))

    result = build_research_plan(dict(BASE_STATE))
    plan = {task["area"]: task["queries"] for task in result["research_plan"]}

    assert [task["area"] for task in result["research_plan"]] == [
        "demand", "competitors", "problems"
    ]
    assert result["status"] == "researching"
    assert "niche_catalog" not in result

    # LLM queries keep their exact text and order; additions are appended.
    demand = plan["demand"]
    assert demand[:5] == _valid_market_data()["tasks"][0]["queries"]
    # variations (+2) then demand-signal queries (+2) apply identically.
    assert len(demand) == 5 + 2 + 2
    assert any("demand trends" in q for q in demand)
    assert '"plantillas digitales" más vendidos best sellers Argentina' in demand

    assert len(plan["competitors"]) == 5 + 2
    assert any("site:gumroad.com" in q and "comparison" not in q for q in plan["competitors"][5:])
    assert len(plan["problems"]) == 8 + 2
    assert any("entrepreneur problems" in q for q in plan["problems"][8:])


def test_valid_llm_response_is_used_not_deterministic(monkeypatch):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(_valid_market_content()))
    result = build_research_plan(dict(BASE_STATE))
    expected_deterministic = _deterministic_reference(monkeypatch, BASE_STATE)
    assert result != expected_deterministic


# ---------------------------------------------------------------------------
# 2-3. Transport/parse failures -> deterministic fallback
# ---------------------------------------------------------------------------

def test_garbage_body_falls_back_to_deterministic_plan(monkeypatch):
    _fallback_from_content(
        monkeypatch, "Sorry, I cannot help with that request.")


def test_http_500_falls_back_to_deterministic_plan(monkeypatch):
    def handler(request):
        return httpx.Response(500, json={"error": "boom"})
    _assert_fallback(monkeypatch, handler)


def test_http_404_falls_back_to_deterministic_plan(monkeypatch):
    def handler(request):
        return httpx.Response(404, json={"error": "not found"})
    _assert_fallback(monkeypatch, handler)


def test_timeout_falls_back_to_deterministic_plan(monkeypatch):
    def handler(request):
        raise httpx.ReadTimeout("timed out")
    _assert_fallback(monkeypatch, handler)


def test_connection_error_falls_back_to_deterministic_plan(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("connection refused")
    _assert_fallback(monkeypatch, handler)


def test_malformed_response_body_falls_back_to_deterministic_plan(monkeypatch):
    def handler(request):
        return httpx.Response(200, json={"foo": "bar"})  # no choices/message
    _assert_fallback(monkeypatch, handler)


def test_fenced_json_content_is_parsed_and_used(monkeypatch):
    _enable(monkeypatch)
    fenced = "```json\n" + _valid_market_content() + "\n```"
    _mock_llm(monkeypatch, _json_handler(fenced))
    result = build_research_plan(dict(BASE_STATE))
    demand = next(t for t in result["research_plan"] if t["area"] == "demand")
    assert demand["queries"][0] == _valid_market_data()["tasks"][0]["queries"][0]


# ---------------------------------------------------------------------------
# 4. Disabled flag -> no HTTP call, deterministic plan
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("flag", ["off", "0", "OFF", "Off", ""])
def test_disabled_flag_makes_no_http_call_and_uses_deterministic(monkeypatch, flag):
    spy = []
    _mock_llm(monkeypatch, _json_handler(_valid_market_content()), spy=spy)
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", flag)

    assert llm_planner.plan_with_llm(dict(BASE_STATE)) is None
    assert spy == [], "no HTTP call may be made when the flag is disabled"

    expected = build_research_plan(dict(BASE_STATE))
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "off")
    assert build_research_plan(dict(BASE_STATE)) == expected


def test_unset_flag_stays_deterministic_with_no_http_call(monkeypatch):
    # Documented choice: the flag is opt-in, so an unset environment never
    # reaches Strata — the suite stays green with or without Strata running.
    monkeypatch.delenv("RESEARCH_PLANNER_LLM", raising=False)
    spy = []
    _mock_llm(monkeypatch, _json_handler(_valid_market_content()), spy=spy)
    assert llm_planner.plan_with_llm(dict(BASE_STATE)) is None
    assert spy == []


@pytest.mark.parametrize("flag", ["1", "true", "yes", "on", "ON"])
def test_enabled_flag_values_use_the_llm_path(monkeypatch, flag):
    spy = []
    _mock_llm(monkeypatch, _json_handler(_valid_market_content()), spy=spy)
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", flag)
    result = llm_planner.plan_with_llm(dict(BASE_STATE))
    assert isinstance(result, dict)
    assert result["status"] == "researching"
    assert spy == [llm_planner.DEFAULT_TIMEOUT_SECONDS]


# ---------------------------------------------------------------------------
# 5. Schema violations -> deterministic fallback (market_validation)
# ---------------------------------------------------------------------------

def test_query_longer_than_200_chars_falls_back(monkeypatch):
    def mutate(data):
        data["tasks"][0]["queries"][0] = "x" * 201
    _fallback_from_content(monkeypatch, _mutated_market_content(mutate))


def test_empty_query_list_falls_back(monkeypatch):
    def mutate(data):
        data["tasks"][0]["queries"] = []
    _fallback_from_content(monkeypatch, _mutated_market_content(mutate))


def test_empty_query_string_falls_back(monkeypatch):
    def mutate(data):
        data["tasks"][1]["queries"][2] = "   "
    _fallback_from_content(monkeypatch, _mutated_market_content(mutate))


def test_unknown_area_falls_back(monkeypatch):
    def mutate(data):
        data["tasks"].append({"area": "trends", "queries": ["algo", "más", "queries"]})
    _fallback_from_content(monkeypatch, _mutated_market_content(mutate))


def test_missing_required_area_falls_back(monkeypatch):
    def mutate(data):
        data["tasks"] = [t for t in data["tasks"] if t["area"] != "problems"]
    _fallback_from_content(monkeypatch, _mutated_market_content(mutate))


def test_demand_count_above_cap_falls_back(monkeypatch):
    # demand cap = baseline 5 + allowance 4 = 9.
    def mutate(data):
        data["tasks"][0]["queries"] = [f"demanda extra {i}" for i in range(10)]
    _fallback_from_content(monkeypatch, _mutated_market_content(mutate))


def test_problems_count_above_cap_falls_back(monkeypatch):
    # problems cap = baseline 10 + allowance 2 = 12.
    def mutate(data):
        data["tasks"][2]["queries"] = [f"problema extra {i}" for i in range(13)]
    _fallback_from_content(monkeypatch, _mutated_market_content(mutate))


def test_demand_count_below_floor_falls_back(monkeypatch):
    # floor: at least 3 queries per area.
    def mutate(data):
        data["tasks"][0]["queries"] = ["demanda uno", "demanda dos"]
    _fallback_from_content(monkeypatch, _mutated_market_content(mutate))


def test_junk_key_in_task_falls_back(monkeypatch):
    def mutate(data):
        data["tasks"][0]["notes"] = "extra junk"
    _fallback_from_content(monkeypatch, _mutated_market_content(mutate))


def test_non_object_json_falls_back(monkeypatch):
    _fallback_from_content(monkeypatch, json.dumps([1, 2, 3]))


def test_missing_tasks_key_falls_back(monkeypatch):
    _fallback_from_content(monkeypatch, json.dumps({"areas": {}}))


# ---------------------------------------------------------------------------
# 5b. niche_discovery: catalog validation + task expansion
# ---------------------------------------------------------------------------

def test_valid_niche_llm_response_expands_catalog_tasks(monkeypatch):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(_valid_niche_content()))

    result = build_research_plan(dict(NICHE_STATE))
    plan = result["research_plan"]

    assert result["status"] == "researching"
    assert result["niche_catalog"] == NICHE_CATALOG
    # Same shape as the deterministic niche plan: one task per
    # (catalog entry x area), keys exactly area/niche/queries.
    assert len(plan) == len(NICHE_CATALOG) * 3
    for index, entry in enumerate(NICHE_CATALOG):
        group = plan[index * 3:(index + 1) * 3]
        assert [task["area"] for task in group] == ["demand", "competition", "commercial"]
        for task in group:
            assert set(task.keys()) == {"area", "niche", "queries"}
            assert task["niche"] == entry["niche"]
        # LLM area queries come first in order, scoped per niche
        # (research-pipeline-strategies S2.1): each keeps its original text as
        # a prefix and weaves in the catalog niche; commercial queries also
        # weave the suggested product. Demand gets variations (+2) and
        # demand-signal queries (+2) like every plan.
        original = _valid_niche_data()["tasks"]
        for offset, area in enumerate(("demand", "competition", "commercial")):
            for idx, query in enumerate(group[offset]["queries"][:3]):
                assert query.startswith(original[offset]["queries"][idx])
                assert entry["niche"] in query
            if area == "commercial":
                for idx, query in enumerate(group[2]["queries"][:3]):
                    assert entry["suggested_product"] in query
        assert len(group[0]["queries"]) == 3 + 2 + 2
        assert len(group[1]["queries"]) == 3
        assert len(group[2]["queries"]) == 3


def test_niche_catalog_entry_with_wrong_keys_falls_back(monkeypatch):
    data = _valid_niche_data()
    data["niche_catalog"][0] = {"niche": "x", "product": "y"}  # wrong key set
    _fallback_from_content(monkeypatch, json.dumps(data), state=NICHE_STATE)


def test_niche_catalog_entry_with_extra_key_falls_back(monkeypatch):
    data = _valid_niche_data()
    data["niche_catalog"][0]["source"] = "llm"
    _fallback_from_content(monkeypatch, json.dumps(data), state=NICHE_STATE)


def test_niche_catalog_with_more_than_eight_entries_falls_back(monkeypatch):
    data = _valid_niche_data()
    data["niche_catalog"] = [
        {"niche": f"nicho {i}", "suggested_product": f"producto {i}"} for i in range(9)
    ]
    _fallback_from_content(monkeypatch, json.dumps(data), state=NICHE_STATE)


def test_niche_catalog_with_one_entry_falls_back(monkeypatch):
    data = _valid_niche_data()
    data["niche_catalog"] = data["niche_catalog"][:1]
    _fallback_from_content(monkeypatch, json.dumps(data), state=NICHE_STATE)


def test_niche_catalog_with_empty_string_values_falls_back(monkeypatch):
    data = _valid_niche_data()
    data["niche_catalog"][1]["suggested_product"] = ""
    _fallback_from_content(monkeypatch, json.dumps(data), state=NICHE_STATE)


def test_niche_unknown_area_falls_back(monkeypatch):
    data = _valid_niche_data()
    data["tasks"][2]["area"] = "sales"  # not in demand/competition/commercial
    _fallback_from_content(monkeypatch, json.dumps(data), state=NICHE_STATE)


# ---------------------------------------------------------------------------
# 6. Prompt content (market/segment/objective, catalog prior, no social tokens)
# ---------------------------------------------------------------------------

def test_prompt_contains_market_segment_objective_and_constraints(monkeypatch):
    sink = {}
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _capture_handler(sink, _valid_market_content()))
    build_research_plan(dict(BASE_STATE))

    text = " ".join(
        message["content"] for message in sink["payload"]["messages"]
    )
    assert "plantillas digitales" in text
    assert "repostería casera" in text
    assert "Encontrar problemas" in text  # objective when present
    assert "Argentina" in text
    assert "Spanish" in text  # language-aware instruction
    # wave-2 lesson: social-domain tokens must be forbidden, not asked for.
    assert "Do NOT include social-domain tokens" in text
    for token in ("twitter", "instagram", "facebook", "x.com"):
        assert token in text.lower()
    assert "200" in text  # query length cap stated
    # per-area counts stated in the prompt
    assert "5-7" in text and "8-10" in text


def test_objective_absent_prompt_still_valid(monkeypatch):
    sink = {}
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _capture_handler(sink, _valid_market_content()))
    state = {k: v for k, v in BASE_STATE.items() if k != "objective"}
    build_research_plan(dict(state))
    text = " ".join(
        message["content"] for message in sink["payload"]["messages"]
    )
    assert "plantillas digitales" in text
    assert "Objective" not in text


def test_niche_prompt_includes_deterministic_catalog_prior(monkeypatch):
    from app.nodes.research.planner import _build_niche_catalog

    sink = {}
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _capture_handler(sink, _valid_niche_content()))
    build_research_plan(dict(NICHE_STATE))

    text = " ".join(
        message["content"] for message in sink["payload"]["messages"]
    )
    prior = _build_niche_catalog(BASE_STATE["market"], BASE_STATE["target_segment"])
    for entry in prior:
        assert entry["niche"] in text
    # prior semantics: improve/extend, cap 8, same keys.
    assert "at most 8" in text
    assert "PRIOR" in text
    assert "Do NOT include social-domain tokens" in text


def test_env_overrides_and_timeout_are_read_at_call_time(monkeypatch):
    spy = []
    sink = {}
    _mock_llm(monkeypatch, _capture_handler(sink, _valid_market_content()), spy=spy)
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "on")
    monkeypatch.setenv(
        "RESEARCH_PLANNER_LLM_URL", "http://strata.test:9999/v1/chat/completions"
    )
    monkeypatch.setenv("RESEARCH_PLANNER_LLM_MODEL", "some-model")
    monkeypatch.setenv("RESEARCH_PLANNER_LLM_TIMEOUT", "5")

    build_research_plan(dict(BASE_STATE))

    assert str(sink["request"].url) == "http://strata.test:9999/v1/chat/completions"
    assert sink["payload"]["model"] == "some-model"
    assert spy == [5.0]


# ---------------------------------------------------------------------------
# Mode logging (T2: log which mode was used; failures logged, not raised)
# ---------------------------------------------------------------------------

def test_planner_logs_llm_mode(monkeypatch, caplog):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(_valid_market_content()))
    with caplog.at_level(logging.INFO, logger="app.nodes.research.planner"):
        build_research_plan(dict(BASE_STATE))
    assert any("mode: llm" in record.getMessage() for record in caplog.records)


def test_planner_logs_deterministic_mode(monkeypatch, caplog):
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "off")
    with caplog.at_level(logging.INFO, logger="app.nodes.research.planner"):
        build_research_plan(dict(BASE_STATE))
    assert any("mode: deterministic" in record.getMessage() for record in caplog.records)


def test_llm_failure_is_logged_with_reason(monkeypatch, caplog):
    def handler(request):
        return httpx.Response(500, json={"error": "boom"})
    _enable(monkeypatch)
    _mock_llm(monkeypatch, handler)
    with caplog.at_level(logging.WARNING, logger="app.services.research.llm_planner"):
        result = llm_planner.plan_with_llm(dict(BASE_STATE))
    assert result is None
    assert any("HTTP 500" in record.getMessage() for record in caplog.records)


def test_schema_violation_is_logged(monkeypatch, caplog):
    _enable(monkeypatch)
    _mock_llm(monkeypatch, _json_handler(_mutated_market_content(
        lambda data: data["tasks"][0].__setitem__("notes", "junk")
    )))
    with caplog.at_level(logging.WARNING, logger="app.services.research.llm_planner"):
        result = llm_planner.plan_with_llm(dict(BASE_STATE))
    assert result is None
    assert any("schema violation" in record.getMessage() for record in caplog.records)