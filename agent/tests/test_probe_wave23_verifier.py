"""Verifier probes for waves 2+3 of odd/tasks/executor-quality-stabilization.md
(S5 outline contract, S6 per-type density, S7 proofread budget) + cross-spec
interactions. Independent probes derived from the spec, not from writer tests.
"""

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.nodes.executor import content_generator as cg
from app.nodes.executor import product_planner as pp

PROMISED_BRIEF = {
    "concept": {"title_stem": "Recetario food trucks", "product_type": "guia_pdf"},
    "mvp_scope": {"format": "pdf", "first_version": "25 recetas"},
}

SHORT_OUTLINE = [
    "Recetas 1-4", "Recetas 5-8", "Recetas 9-11", "Recetas 12-14",
    "Recetas 15-18", "Recetas 19-21", "Recetas 22-23",
]
VALID_OUTLINE = [
    "Portada", "Recetas 1-4", "Recetas 5-8", "Recetas 9-12", "Recetas 13-16",
    "Recetas 17-19", "Recetas 20-22", "Recetas 23-25", "Como usar el producto",
]

GATE_HINT = "Hint correctivo de completitud"
_PAD = "Se cocina a fuego medio y se remueve hasta que espese; el tiempo total de preparacion ronda los cuarenta minutos y el rendimiento es de cuatro porciones generosas. " * 4  # >= 200 chars: pasa el minimo global


def _headers(count):
    return "\n".join("## R-%02d Receta" % i for i in range(1, count + 1))


def _planner_stub(monkeypatch, first, retry=None):
    prompts = []

    def fake(messages, response_format=None):
        prompt = messages[0]["content"]
        prompts.append(prompt)
        if '"queries"' in prompt:
            return json.dumps({"queries": {}}, ensure_ascii=False)
        if retry is not None and "no cumple el contrato" in prompt:
            return json.dumps({"outline": retry}, ensure_ascii=False)
        return json.dumps({"outline": first}, ensure_ascii=False)

    monkeypatch.setattr(pp, "call_executor_model", fake)
    return prompts


def _probe_settings(**overrides):
    base = dict(
        EXECUTOR_CONTENT_CONCURRENCY=2,
        EXECUTOR_CONTENT_MAX_ATTEMPTS=3,
        EXECUTOR_CONTENT_RETRY_BACKOFF_SECONDS=0.0,
        EXECUTOR_PROOFREAD_ENABLED=False,
        EXECUTOR_CONTENT_MIN_SECTION_CHARS=200,
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=0,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=0,
        EXECUTOR_PROOFREAD_MIN_REMAINING_SECONDS=120.0,
        EXECUTOR_PROOFREAD_RICH_MIN_REMAINING_SECONDS=600.0,
        EXECUTOR_GLOSSARY_WAVE_SIZE=4,
        EXECUTOR_SECTION_STRUCTURED_OUTPUT=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_probe_s5_x_s2_corrected_outline_flows_into_single_gate_pass(monkeypatch):
    """(c) S5xS2: an outline violating the sum invariant is re-proposed ONCE with the
    hint and lands valid with no warning; the corrected spec then flows into the recipe
    gate, which runs exactly ONE directed pass (never two, never a loop)."""
    prompts = _planner_stub(monkeypatch, SHORT_OUTLINE, VALID_OUTLINE)
    plan = pp.product_planner({"brief": PROMISED_BRIEF})
    outline_calls = [p for p in prompts if '"queries"' not in p]
    assert len(outline_calls) == 2  # original + ONE corrective, no loop
    assert "no cumple el contrato" in outline_calls[1]
    assert plan["spec"]["outline"] == VALID_OUTLINE
    assert set(plan) == {"spec"}  # fully corrected -> no contract warning

    monkeypatch.setattr(cg, "get_settings", lambda: _probe_settings())
    gen_prompts = []
    declared = {
        "Recetas 1-4": 4, "Recetas 5-8": 4, "Recetas 9-12": 4,
        "Recetas 13-16": 4, "Recetas 17-19": 3, "Recetas 20-22": 3,
        "Recetas 23-25": 1,
    }

    def gen_call(messages, response_format=None):
        prompt = messages[0]["content"]
        gen_prompts.append(prompt)
        if not prompt.startswith("Redacta"):
            return "texto corregido"
        for title, count in declared.items():
            if "Redacta la seccion '%s'" % title in prompt:
                if GATE_HINT in prompt:
                    return _headers(4) + _PAD
                return _headers(count) + _PAD
        return _PAD

    monkeypatch.setattr(cg, "call_executor_model", gen_call)
    result = cg.content_generator({"spec": plan["spec"]})

    assert result["errors"] == []
    assert len(result["sections"]) == len(VALID_OUTLINE)
    hint_prompts = [p for p in gen_prompts if GATE_HINT in p]
    assert len(hint_prompts) == 7  # ONE directed pass over the 7 recipe chapters (no loop)
    assert len([p for p in gen_prompts if p.startswith("Redacta")]) == 16  # 9 initial drafts + 7 re-drafts, punto
    body_total = sum(s["body"].count("## R-") for s in result["sections"])
    assert body_total >= 25  # recount satisfies the promise


def test_probe_s5_inherits_preexisting_state_warnings(monkeypatch):
    """S5: contract warnings are APPENDED to the brief's pre-existing state warnings,
    never overwrite them (inheritance at the unit level)."""
    _planner_stub(monkeypatch, SHORT_OUTLINE)  # retry returns the same -> tie -> warning
    result = pp.product_planner({
        "brief": PROMISED_BRIEF,
        "warnings": ["warning previo del brief"],
    })
    warnings = result["warnings"]
    assert warnings[0] == "warning previo del brief"  # inheritance first
    assert any("contrato" in w for w in warnings)  # contract warning appended


def test_probe_s7_x_s6_thin_section_survives_with_both_warnings(monkeypatch):
    """(b) S7xS6: a section that stays thin through every attempt survives with the
    density warning (S6), AND when the proofread budget is skipped the skip warning
    (S7) rides alongside it — both honest, section never lost."""
    settings = _probe_settings(
        EXECUTOR_PROOFREAD_ENABLED=True,
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=3000,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=1500,
    )
    monkeypatch.setattr(cg, "get_settings", lambda: settings)
    thin = ("texto de apoyo suficientemente largo para el minimo global de 200 "
            "pero corto para el minimo de apoyo de 1500. " * 6)
    assert 200 <= len(thin) < 1500
    calls = {"n": 0}

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        if prompt.startswith("Redacta"):
            calls["n"] += 1
        return thin

    monkeypatch.setattr(cg, "call_executor_model", call)
    deadline = datetime.now(timezone.utc) + timedelta(seconds=95)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "T", "audience": "a",
                  "first_version": "sin conteo"}},
        config={"configurable": {"deadline_at": deadline}},
    )
    assert result["errors"] == []
    assert len(result["sections"]) == 1
    assert result["sections"][0]["body"].startswith("texto de apoyo")  # kept, not lost
    assert calls["n"] == 3  # density retries used the full attempt budget
    warnings = result["warnings"]
    assert any("densidad" in w for w in warnings)  # S6 survival warning
    assert any("no alcanza" in w for w in warnings), warnings  # S7 skip warning
    assert len(warnings) == 2, warnings


def test_probe_s7_allocation_ceiling_with_clock_floor_skip(monkeypatch):
    """S7 boundary: allocation 240 capped by a 100s remaining -> skip fires and the
    warning number is the BINDING budget (~100s, the clock is the floor)."""
    settings = _probe_settings(EXECUTOR_PROOFREAD_ENABLED=True)
    monkeypatch.setattr(cg, "get_settings", lambda: settings)
    body = "texto del borrador de la seccion con longitud suficiente. " * 5
    monkeypatch.setattr(cg, "call_executor_model", lambda m, response_format=None: body)
    deadline = datetime.now(timezone.utc) + timedelta(seconds=100)
    result = cg.content_generator(
        {"spec": {"outline": ["Semana 1"], "title": "T", "audience": "a",
                  "first_version": "sin conteo"}},
        config={"configurable": {"deadline_at": deadline}},
    )
    assert result["sections"] == [{"title": "Semana 1", "body": body.strip()}]
    skip = [w for w in result["warnings"] if "no alcanza" in w]
    assert len(skip) == 1
    assert "~100" in skip[0] or "~99" in skip[0]  # binding budget = the clock


def test_probe_s6_density_survival_and_gate_in_one_run(monkeypatch):
    """(a) S6xS2 en una corrida: un capitulo de recetas flaco (2500 < 3000) agota los
    intentos de densidad y SOBREVIVE con su warning; el gate de conteo lo ve con 5
    headers (< 25 prometidas) y corre UNA pasada dirigida que lo completa a 25 headers
    sobre el umbral. errors vacios, un solo warning de densidad, una sola pasada."""
    settings = _probe_settings(
        EXECUTOR_CONTENT_MIN_RECIPE_SECTION_CHARS=3000,
        EXECUTOR_CONTENT_MIN_SUPPORT_SECTION_CHARS=1500,
    )
    monkeypatch.setattr(cg, "get_settings", lambda: settings)
    filler = ("Se cocina a fuego medio y se remueve hasta que espese; el tiempo total de "
              "preparacion ronda los cuarenta minutos y el rendimiento es de cuatro "
              "porciones generosas. ")

    def sized(n):
        text = _headers(5) + "\n\n"
        while len(text) < n:
            text += filler
        return text[:n]

    thin = sized(2500)  # < 3000: densidad insuficiente todos los intentos
    assert len(thin) == 2500
    complete = _headers(25) + "\n\n"
    while len(complete) < 3100:
        complete += filler
    assert len(complete) >= 3000
    gen_prompts = []

    def call(messages, response_format=None):
        prompt = messages[0]["content"]
        gen_prompts.append(prompt)
        if not prompt.startswith("Redacta"):
            return "texto corregido"
        if GATE_HINT in prompt:
            return complete
        return thin

    monkeypatch.setattr(cg, "call_executor_model", call)
    result = cg.content_generator({
        "spec": {"outline": ["Recetas"], "title": "T", "audience": "a",
                 "first_version": "25 recetas"},
    })

    assert result["errors"] == []
    assert len(result["sections"]) == 1  # la seccion NO se pierde
    body = result["sections"][0]["body"]
    assert body.count("## R-") == 25  # el gate la completo
    assert len(body) >= 3000
    hint_prompts = [p for p in gen_prompts if GATE_HINT in p]
    assert len(hint_prompts) == 1  # UNA pasada dirigida, sin loop
    warnings = result["warnings"]
    assert len(warnings) == 1
    assert "densidad" in warnings[0] and "2500 caracteres" in warnings[0]