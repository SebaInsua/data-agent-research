"""Problems-area controlled experiments (research-wave-2, T3, Spec S4).

Measures the live retention of the `problems` area through the current
filter stack, varying one factor at a time, per AUDIT_FINDINGS recommendation
6.3 and the four hypotheses of AUDIT_FINDINGS section 5:

  H1 non-indexable domains in queries  -> E0 vs E1 (social queries removed)
  H2 severity penalty (up to -6)       -> resolved by archaeology: the
      calculate_relevance() penalty stack no longer exists in agent/app;
      removed with contract-v1 (0e0ecf3). Recorded in the results doc.
  H3 excluded_terms containing needed  -> same: no excluded_terms set in
      agent/app anymore (0e0ecf3). Recorded in the results doc.
      terms
  H4 threshold 2.5 vs 3.0              -> same: minimum_relevance gone;
      the live filter stack is the adapter relevance filter + the worker
      stages measured here.

Stages measured per query (worker.py research_worker):
  raw (SearXNG) -> adapter filter -> invalid(url/title) -> body<60 ->
  no domain -> noise domain -> duplicate -> retained.

Usage (from repo root, agent stack up, SearXNG on :8081):
  agent/.venv/Scripts/python.exe agent/scripts/problems_area_experiments.py
  > docs/evaluations/problems_area_experiments_results_2026-12-26.json
"""

import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx

AGENT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT_ROOT))

from app.nodes.research.planner import build_research_plan  # noqa: E402
from app.nodes.research.worker import (  # noqa: E402
    _is_noise_domain,
    _provider_supports_search_options,
    _resolve_provider,
    text_matches_language,
)
from app.services.research.url_dedup import normalized_url_key  # noqa: E402

SEARXNG_URL = "http://localhost:8081/search"
MAX_RESULTS = 5

STATE = {
    "research_id": "problems-experiments-2026-12-26",
    "market": "plantillas de Notion para productividad",
    "target_segment": "freelancers y creadores de contenido",
    "objective": "validar nichos digitales vendibles para freelancers en Argentina",
    "geography": "Argentina",
    "language": "es",
    "research_type": "market_validation",
    "max_results_per_query": MAX_RESULTS,
}

SOCIAL_TOKENS = ("twitter", "instagram", "facebook")


def raw_searxng_count(query: str) -> int:
    """Unfiltered SearXNG result count for one query (adapter bypassed)."""
    try:
        resp = httpx.get(
            SEARXNG_URL,
            params={
                "q": query,
                "format": "json",
                "language": "es",
                "time_range": "year",
            },
            timeout=30,
        )
        resp.raise_for_status()
        return len(resp.json().get("results", []))
    except Exception:
        return -1


def apply_worker_stages(items: list, seen_keys: set) -> dict:
    """Replicate the worker per-item filter stack; mutate seen_keys for dedup."""
    counts = {
        "invalid": 0,
        "short_body": 0,
        "no_domain": 0,
        "noise_domain": 0,
        "duplicate": 0,
        "retained": 0,
    }
    retained_domains: list[str] = []
    language_demoted = 0
    geo_demoted = 0
    for item in items:
        url = item.get("url") or ""
        title = str(item.get("title") or "").strip()
        observation = str(item.get("body") or "").strip()
        if not url or not title:
            counts["invalid"] += 1
            continue
        if len(observation) < 60:
            counts["short_body"] += 1
            continue
        domain = urlparse(url).hostname or ""
        if not domain:
            counts["no_domain"] += 1
            continue
        if _is_noise_domain(domain):
            counts["noise_domain"] += 1
            continue
        key = normalized_url_key(url)
        if key in seen_keys:
            counts["duplicate"] += 1
            continue
        seen_keys.add(key)
        counts["retained"] += 1
        retained_domains.append(domain)
        text = f"{title} {observation}"
        if not text_matches_language(text, "es"):
            language_demoted += 1
        # geo demotion mirrored from the worker (geography mentioned check is
        # domain-level here; the worker uses _is_geo_relevant)
        from app.nodes.research.worker import _is_geo_relevant

        if not _is_geo_relevant(text, STATE["geography"]):
            geo_demoted += 1
    return {
        **counts,
        "retained_domains": retained_domains,
        "language_demoted": language_demoted,
        "geo_demoted": geo_demoted,
    }


async def run_variant(name: str, queries: list[str]) -> dict:
    provider = _resolve_provider()
    supports_options = _provider_supports_search_options(provider)
    per_query = []
    seen_keys: set = set()
    totals = {
        "queries": len(queries),
        "raw": 0,
        "post_adapter": 0,
        "invalid": 0,
        "short_body": 0,
        "no_domain": 0,
        "noise_domain": 0,
        "duplicate": 0,
        "retained": 0,
    }
    for query in queries:
        raw = raw_searxng_count(query)
        if supports_options:
            items = await provider.search(
                [query],
                MAX_RESULTS,
                language="es",
                time_range="year",
                categories="general",
            )
        else:
            items = await provider.search([query], MAX_RESULTS)
        stages = apply_worker_stages(items, seen_keys)
        per_query.append(
            {
                "query": query,
                "raw": raw,
                "post_adapter": len(items),
                **{k: v for k, v in stages.items() if k != "retained_domains"},
                "retained_domains": stages["retained_domains"],
            }
        )
        totals["raw"] += max(raw, 0)
        totals["post_adapter"] += len(items)
        for key in (
            "invalid",
            "short_body",
            "no_domain",
            "noise_domain",
            "duplicate",
            "retained",
        ):
            totals[key] += stages[key]
    all_domains = sorted({d for pq in per_query for d in pq["retained_domains"]})
    return {
        "variant": name,
        "queries": queries,
        "totals": totals,
        "retention_rate": round(totals["retained"] / totals["post_adapter"], 3)
        if totals["post_adapter"]
        else None,
        "adapter_pass_rate": round(totals["post_adapter"] / totals["raw"], 3)
        if totals["raw"] > 0
        else None,
        "retained_domains": all_domains,
        "per_query": per_query,
    }


async def main() -> None:
    plan = build_research_plan(STATE)["research_plan"]
    problems_task = next(t for t in plan if t["area"] == "problems")
    all_queries = problems_task["queries"]
    e1_queries = [
        q
        for q in all_queries
        if not any(tok in q.lower() for tok in SOCIAL_TOKENS)
    ]
    print(
        f"problems queries: {len(all_queries)} total, "
        f"{len(all_queries) - len(e1_queries)} social, {len(e1_queries)} indexable",
        file=sys.stderr,
    )
    e0 = await run_variant("E0_baseline_all_queries", all_queries)
    e1 = await run_variant("E1_without_social_queries", e1_queries)
    print(
        json.dumps(
            {
                "meta": {
                    "date": "2026-12-26",
                    "state": STATE,
                    "h2_h3_h4": (
                        "penalty/excluded_terms/threshold code paths removed "
                        "with contract-v1 (0e0ecf3); not present in agent/app"
                    ),
                },
                "E0": e0,
                "E1": e1,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())