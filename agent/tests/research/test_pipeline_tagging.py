"""T2 (odd/tasks/research-pipeline-strategies.md — S2.1, S2.3, S2.4-geo, S3).

Behavior-level tests for the W-1 package:
- S2.1: evidence is born tagged — SearXNG and connector items carry
  ``niche_id`` + origin ``search_query``; the HTTP-edge schema preserves
  ``niche_id``; niche ranking attributes evidence by ``niche_id`` with the
  legacy ``search_query`` fallback; the LLM planner builds per-niche scoped
  queries so attribution is unambiguous.
- S2.3: reports carry the generated ``query_plan`` (area/niche/queries).
- S2.4-geo: the geo matcher accepts regional variants per geography
  (e.g. "Latinoamérica" → latam, América Latina, country names).
- Observability: the worker logs one line per task with per-path survivor
  counts (SearXNG vs connectors).
- S3: the niche vs market_validation divergence sits behind named strategy
  functions; market_validation behavior is unchanged.
"""
import asyncio
import json
import logging

import httpx

from app.nodes.research import worker as worker_module
from app.nodes.research.planner import build_research_plan
from app.nodes.research.report import generate_report
from app.nodes.research.worker import research_worker
from app.schemas.research import ResearchEvidence, ResearchReport
from app.services.research import llm_planner


NICHE = "plantillas de contenido digital para reposteros"
QUERIES = ['"plantillas" demanda argentina']


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _SingleItemProvider:
    """SearXNG mock returning one valid evidence item."""

    async def search(self, queries, max_results=5):
        return [{
            "url": "https://ejemplo.com/plantillas",
            "title": "Plantillas para reposteros",
            "body": ("Guia completa para vender plantillas de contenido "
                     "digital a reposteros en Argentina con precios reales."),
            "score": 1.0,
        }]


class _EmptyProvider:
    async def search(self, queries, max_results=5):
        return []


class _FakeConnector:
    name = "fake"

    def __init__(self, items):
        self._items = items

    def collect(self, area, market=None, target_segment=None,
                geography=None, language="es", evidence=None):
        return list(self._items)


def _connector_item(url, evidence_type="marketplace_product", **extra):
    item = {
        "area": "commercial",
        "source": url,
        "url": url,
        "title": "Producto digital para reposteros",
        "observation": ("Producto digital con precio y ventas observados en "
                        "el marketplace para el nicho investigado."),
        "collected_at": "2026-12-20T12:00:00+00:00",
        "confidence": "medium",
        "evidence_type": evidence_type,
        "source_type": "marketplace",
        "data_mode": None,
        "source_metadata": None,
    }
    item.update(extra)
    return item


def _mock_llm(monkeypatch, content):
    def factory(timeout):
        return httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"choices": [{"message": {"content": content}}]}
            )
        ))

    monkeypatch.setattr(llm_planner, "_make_client", factory)
    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "on")


# ---------------------------------------------------------------------------
# S2.1 — evidence born tagged (worker)
# ---------------------------------------------------------------------------

def test_searxng_evidence_is_born_tagged_with_niche_and_query(monkeypatch):
    """S2.1: SearXNG evidence records niche_id and the origin query."""
    monkeypatch.setattr(worker_module, "_PROVIDER", _SingleItemProvider())

    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": QUERIES, "niche": NICHE},
        "market": None,
        "target_segment": None,
    }))

    assert len(result["evidence"]) == 1
    item = result["evidence"][0]
    assert item["niche_id"] == NICHE
    assert item["search_query"] == str(QUERIES)


def test_searxng_evidence_niche_id_is_none_for_market_validation(monkeypatch):
    """PRESERVE: tasks without a niche tag niche_id=None (no fabrication)."""
    monkeypatch.setattr(worker_module, "_PROVIDER", _SingleItemProvider())

    result = asyncio.run(research_worker({
        "current_task": {"area": "demand", "queries": QUERIES},
        "market": None,
        "target_segment": None,
    }))

    assert result["evidence"][0].get("niche_id") is None


def test_connector_items_are_tagged_with_query_and_niche(monkeypatch):
    """S2.1: connector items get search_query/niche_id in the worker loop
    (make_evidence signature untouched). Degraded notes stay tagged too."""
    monkeypatch.setattr(worker_module, "_PROVIDER", _EmptyProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: (
        _FakeConnector([
            _connector_item("https://gumroad.com/l/producto"),
            _connector_item(None, evidence_type="degraded_note",
                            data_mode="degraded"),
        ]),
    ))

    result = asyncio.run(research_worker({
        "current_task": {"area": "commercial", "queries": QUERIES,
                         "niche": NICHE},
        "market": None,
        "target_segment": None,
        "use_data_connectors": True,
    }))

    assert len(result["evidence"]) == 2
    for item in result["evidence"]:
        assert item["search_query"] == str(QUERIES), item
        assert item["niche_id"] == NICHE, item


def test_enriched_page_items_are_merged_not_tagged_or_appended(monkeypatch):
    """S2.1 boundary: enriched_page items merge into existing evidence and
    are not appended as separate tagged items."""
    class _MergeProvider:
        async def search(self, queries, max_results=5):
            return [{
                "url": "https://ejemplo.com/producto",
                "title": "Producto para reposteros",
                "body": ("Producto de plantillas para reposteros con precio "
                         "observado y buena venta en el marketplace."),
                "score": 0.9,
            }]

    monkeypatch.setattr(worker_module, "_PROVIDER", _MergeProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: (
        _FakeConnector([{
            "area": "commercial",
            "source": "https://ejemplo.com/producto",
            "url": "https://ejemplo.com/producto",
            "title": "Producto para reposteros",
            "observation": "crawl",
            "evidence_type": "enriched_page",
            "source_metadata": {
                "enrichment": {"price": 20.0, "currency": "USD"},
                "provenance": {"source": "crawl"},
            },
        }]),
    ))

    result = asyncio.run(research_worker({
        "current_task": {"area": "commercial", "queries": QUERIES,
                         "niche": NICHE},
        "market": None,
        "target_segment": None,
        "use_data_connectors": True,
    }))

    assert len(result["evidence"]) == 1
    item = result["evidence"][0]
    # The search item keeps its born tags after the merge.
    assert item["niche_id"] == NICHE
    assert item["search_query"] == str(QUERIES)
    # _merge_enrichment lifts extracted fields to the top level and records
    # provenance under "enrichment".
    assert item["source_metadata"]["price"] == 20.0
    assert item["source_metadata"]["enrichment"]["extracted"]["price"] == 20.0


def test_research_evidence_schema_preserves_niche_id():
    """S2.1: response_model=ResearchResponse must not strip niche_id at the
    HTTP edge."""
    base = dict(
        area="demand", source="s", url="https://u.test", title="t",
        observation="o", collected_at="2026-12-20T12:00:00+00:00",
    )
    tagged = ResearchEvidence(**base, niche_id="nicho x")
    assert tagged.model_dump()["niche_id"] == "nicho x"

    default = ResearchEvidence(**base)
    assert default.niche_id is None


# ---------------------------------------------------------------------------
# S2.1 — attribution by niche in the report ranking
# ---------------------------------------------------------------------------

def _attribution_state():
    tasks = [
        {"area": "commercial", "niche": "nicho A", "queries": ["q a"]},
        {"area": "commercial", "niche": "nicho B", "queries": ["q b"]},
    ]
    catalog = [
        {"niche": "nicho A", "suggested_product": "pa"},
        {"niche": "nicho B", "suggested_product": "pb"},
    ]
    evidence = [
        # Born tagged: belongs to niche A only.
        {"area": "commercial", "niche_id": "nicho A",
         "source": "https://a.test/1", "url": "https://a.test/1",
         "title": "pa", "observation": "obs", "confidence": "medium"},
        # Tagged for niche B even though its search_query matches niche A's
        # task queries: the explicit niche tag wins, no cross-attribution.
        {"area": "commercial", "niche_id": "nicho B",
         "search_query": str(["q a"]),
         "source": "https://b.test/1", "url": "https://b.test/1",
         "title": "pb", "observation": "obs", "confidence": "medium"},
        # Legacy fallback: no niche tag, search_query matches niche B.
        {"area": "commercial", "search_query": str(["q b"]),
         "source": "https://b.test/2", "url": "https://b.test/2",
         "title": "legacy", "observation": "obs", "confidence": "medium"},
        # Unattributed: neither tag matches any task.
        {"area": "commercial", "search_query": str(["q c"]),
         "source": "https://x.test/1", "url": "https://x.test/1",
         "title": "x", "observation": "obs", "confidence": "medium"},
    ]
    return {
        "research_id": "r-1", "market": "plantillas", "target_segment": "reposteros",
        "objective": "nichos", "research_type": "niche_discovery",
        "research_plan": tasks, "niche_catalog": catalog, "evidence": evidence,
    }


def test_niche_ranking_attributes_evidence_by_niche_id_with_legacy_fallback():
    """S2.1: evidence_count reflects real attributed evidence — niche_id
    primary match, search_query legacy fallback, no cross-attribution."""
    result = generate_report(_attribution_state())
    by_niche = {e["niche"]: e for e in result["report"]["niche_ranking"]}

    assert by_niche["nicho A"]["evidence_count"] == 1
    assert by_niche["nicho B"]["evidence_count"] == 2  # tagged + legacy


# ---------------------------------------------------------------------------
# S2.1 — LLM planner per-niche scoped queries
# ---------------------------------------------------------------------------

LLM_NICHE_CATALOG = [
    {"niche": "recetas semanales para cocineros caseros",
     "suggested_product": "Ebook de menús semanales"},
    {"niche": "checklists de producción para panaderos artesanales",
     "suggested_product": "Pack de checklists de producción"},
]


def _valid_niche_llm_data():
    return {
        "niche_catalog": LLM_NICHE_CATALOG,
        "tasks": [
            {"area": "demand",
             "queries": ["demanda tendencias Argentina",
                         "Google Trends interés de búsqueda",
                         "buyers demand trends market"]},
            {"area": "competition",
             "queries": ["competencia saturación vendedores",
                         "más vendidos best sellers",
                         "sellers count competition market"]},
            {"area": "commercial",
             "queries": ["site:gumroad.com precio ventas",
                         "marketplace precio comisiones",
                         "digital product price sales"]},
        ],
    }


def test_llm_niche_queries_are_scoped_per_niche(monkeypatch):
    """S2.1: under the LLM path every task's queries weave its own niche (and
    the commercial area its suggested product), so attribution is unambiguous
    and no two niches share the same query list."""
    _mock_llm(monkeypatch, json.dumps(_valid_niche_llm_data()))

    result = llm_planner.plan_with_llm({
        "market": "gastronomia", "target_segment": "cocineros caseros",
        "objective": "nichos", "geography": "Argentina", "language": "es",
        "research_type": "niche_discovery",
    })

    assert result is not None
    plan = result["research_plan"]
    assert len(plan) == len(LLM_NICHE_CATALOG) * 3

    for entry in LLM_NICHE_CATALOG:
        group = [t for t in plan if t["niche"] == entry["niche"]]
        assert len(group) == 3
        for task in group:
            for query in task["queries"]:
                assert entry["niche"] in query, (
                    f"query not scoped to niche: {query!r}"
                )
            if task["area"] == "commercial":
                for query in task["queries"]:
                    assert entry["suggested_product"] in query, (
                        f"commercial query not scoped to product: {query!r}"
                    )

    # No two niches may share the same query list (the audited ambiguity).
    for area in ("demand", "competition", "commercial"):
        query_lists = {
            tuple(t["queries"]) for t in plan if t["area"] == area
        }
        assert len(query_lists) == len(LLM_NICHE_CATALOG), area


# ---------------------------------------------------------------------------
# S2.3 — query plan traceability in the report blob
# ---------------------------------------------------------------------------

def test_report_carries_query_plan_from_research_plan():
    """S2.3: the generated plan travels inside the report blob as
    {area, niche, queries} entries."""
    state = {
        "research_id": "r-1", "market": "plantillas",
        "target_segment": "reposteros", "objective": "nichos",
        "research_type": "niche_discovery",
        "research_plan": [
            {"area": "demand", "niche": "nicho A", "queries": ["q a"]},
            {"area": "commercial", "niche": "nicho A", "queries": ["q c"]},
        ],
        "evidence": [],
    }
    report = generate_report(state)["report"]
    assert report["query_plan"] == [
        {"area": "demand", "niche": "nicho A", "queries": ["q a"]},
        {"area": "commercial", "niche": "nicho A", "queries": ["q c"]},
    ]


def test_market_validation_report_carries_query_plan_without_niche():
    """S2.3 shared: market_validation plans carry the query plan too (niche
    is None for market-level tasks)."""
    state = {
        "research_id": "r-1", "market": "plantillas",
        "target_segment": "reposteros", "objective": "validar",
        "research_plan": [{"area": "demand", "queries": ["q"]}],
        "evidence": [],
    }
    report = generate_report(state)["report"]
    assert report["query_plan"] == [
        {"area": "demand", "niche": None, "queries": ["q"]},
    ]


def test_research_report_schema_preserves_query_plan():
    """S2.3: response_model=ResearchReport must not strip query_plan."""
    base = dict(
        research_id="r-1", market="M", target_segment="S", objective="O",
        status="completed", executive_summary="s", evidence_count=0,
        scores=[], findings=[], limitations=[], evidence=[],
    )
    plan = [{"area": "demand", "niche": "n", "queries": ["q"]}]
    report = ResearchReport(**base, query_plan=plan)
    assert report.model_dump()["query_plan"] == plan
    assert ResearchReport(**base).query_plan is None


# ---------------------------------------------------------------------------
# S2.4-geo — regional variants per geography
# ---------------------------------------------------------------------------

def test_geo_matcher_accepts_regional_variants_for_latinoamerica():
    """S2.4-geo: "Latinoamérica" matches latam, América Latina and common
    regional country names, accent-insensitively."""
    assert worker_module._is_geo_relevant(
        "mercado LATAM en crecimiento para emprendedores", "Latinoamérica") is True
    assert worker_module._is_geo_relevant(
        "emprendedores en América Latina venden productos digitales",
        "Latinoamérica") is True
    assert worker_module._is_geo_relevant(
        "vender productos digitales en Brasil y México", "Latinoamérica") is True
    assert worker_module._is_geo_relevant(
        "sin ninguna mencion regional", "Latinoamérica") is False


def test_geo_variants_keep_word_boundary_and_accent_behavior():
    """PRESERVE/S2.4-geo: variants match as whole words only; the exact
    geography name keeps the original word-boundary contract."""
    assert worker_module._is_geo_relevant(
        "the latamoda franchise", "Latinoamérica") is False
    # Existing contract (test_evidence_quality) must keep holding.
    assert worker_module._is_geo_relevant(
        "vender plantillas en Argentina", "Argentina") is True
    assert worker_module._is_geo_relevant(
        "the Indiana Jones franchise", "india") is False
    assert worker_module._is_geo_relevant("based in India", "india") is True


# ---------------------------------------------------------------------------
# Observability — per-path survivor counts
# ---------------------------------------------------------------------------

def test_worker_logs_one_line_with_per_path_survivor_counts(monkeypatch, caplog):
    """Observability: one line per task with searxng vs connector survivor
    counts (the audited run had SearXNG at 0 with empty errors[] and no way
    to tell why)."""
    monkeypatch.setattr(worker_module, "_PROVIDER", _SingleItemProvider())
    monkeypatch.setattr(worker_module, "_connector_providers", lambda: (
        _FakeConnector([_connector_item("https://gumroad.com/l/p")]),
    ))

    with caplog.at_level(logging.INFO, logger="app.nodes.research.worker"):
        asyncio.run(research_worker({
            "current_task": {"area": "demand", "queries": QUERIES,
                             "niche": NICHE},
            "market": None,
            "target_segment": None,
            "use_data_connectors": True,
        }))

    lines = [record.getMessage() for record in caplog.records]
    survivor_lines = [line for line in lines if "searxng=" in line]
    assert len(survivor_lines) == 1, lines
    line = survivor_lines[0]
    assert "searxng=1/1" in line, line
    assert "connector=1/1" in line, line


def test_worker_log_shows_zero_searxng_survivors_without_errors(monkeypatch, caplog):
    """Observability: the audited failure mode (0 SearXNG items, errors[])
    is now visible as searxng=0/0 in the per-task line."""
    monkeypatch.setattr(worker_module, "_PROVIDER", _EmptyProvider())

    with caplog.at_level(logging.INFO, logger="app.nodes.research.worker"):
        asyncio.run(research_worker({
            "current_task": {"area": "demand", "queries": QUERIES},
            "market": None,
            "target_segment": None,
        }))

    lines = [record.getMessage() for record in caplog.records]
    survivor_lines = [line for line in lines if "searxng=" in line]
    assert len(survivor_lines) == 1, lines
    assert "searxng=0/0" in survivor_lines[0]


# ---------------------------------------------------------------------------
# S3 — strategy seam (niche vs market_validation)
# ---------------------------------------------------------------------------

BASE_STATE = {
    "research_id": "r-1", "market": "plantillas digitales",
    "target_segment": "repostería casera",
    "objective": "Encontrar nichos rentables", "geography": "Argentina",
    "language": "es",
}


def test_planner_exposes_named_strategy_functions(monkeypatch):
    """S3: the divergence lives behind named strategy functions in a registry
    on the shared pipeline (light formalization)."""
    from app.nodes.research import planner

    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "off")
    assert set(planner.STRATEGIES) == {"market_validation", "niche_discovery"}
    assert callable(planner.STRATEGIES["market_validation"])
    assert callable(planner.STRATEGIES["niche_discovery"])


def test_market_validation_strategy_is_unchanged(monkeypatch):
    """S3/S4: the market_validation strategy produces the same plan as the
    public builder (behavior-preserving extraction)."""
    from app.nodes.research import planner

    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "off")
    state = dict(BASE_STATE)
    assert planner._market_validation_plan(state) == build_research_plan(dict(state))
    assert "niche_catalog" not in build_research_plan(dict(state))


def test_niche_discovery_strategy_routes_through_public_builder(monkeypatch):
    """S3: niche_discovery dispatches to the niche strategy unchanged."""
    from app.nodes.research import planner

    monkeypatch.setenv("RESEARCH_PLANNER_LLM", "off")
    state = {**BASE_STATE, "research_type": "niche_discovery"}
    result = build_research_plan(dict(state))
    assert result == planner._build_niche_discovery_plan(dict(state))
    assert result["niche_catalog"]


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])