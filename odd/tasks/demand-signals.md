# demand-signals

Independent demand signals and multi-marketplace validation (backlog B2+B7 from `odd/tasks/research-quality.md`). Builds on sellability-scoring (candidates) and research-evidence-upgrade (commercial extraction).

## Specs

- **S1**: "B2 — Independent demand signals: marketplace bestseller lists, Google Trends, search-volume data as evidence sources, not only SearXNG (search tells what is *said*, not what *sells*)." (verbatim, backlog B2)
- **S2**: "B7 — Multi-marketplace validation: cross-check the same idea across 2+ marketplaces before recommending it." (verbatim, backlog B7)

## Design (orchestrator, 2026-12-20)

B2 (additive, no 4th area — avoids contract churn in evaluator/graph):
- planner: append 2 demand-signal queries to the demand area per run: one Google Trends-oriented (`trends.google.com` / "tendencias de búsqueda") and one marketplace bestseller-oriented ("más vendidos" / "best sellers" + market). Deterministic f-strings, appended after existing queries and variations.
- worker: tag evidence `source_type = "demand_signal"` when the result URL matches demand-source patterns (trends.google.com hostname, or path/query containing best-seller markers: "best-sellers", "bestsellers", "mas-vendidos", "más vendidos"); else keep "web".
- evaluator: demand rationale gains an additive mention of demand-signal evidence count (no score formula change).

B7 (within-run cross-marketplace validation):
- candidate_scoring: each ranked candidate gains `validated_marketplaces` (count of DISTINCT marketplaces whose evidence shares its title stem) and `multi_marketplace_validated` (bool, True when >= 2). Uses existing duplicates_by_stem data; deterministic.
- schemas: Candidate model gains both fields with defaults (additive).
- evaluator vendabilidad rationale: additive mention of how many candidates are multi-marketplace validated.

## Tasks

- T1 | S1 | demand-signal-sources | resolved | Planner queries + worker tagging + evaluator rationale mention. Route: single writer. Commit: `ba43910`.
- T2 | S2 | multi-marketplace-validation | resolved | Candidate validation fields + schema + rationale mention. Route: same writer (cohesive unit with T1). Commit: `ba43910`. Full suite 218 passed / 34 skipped / 0 failed.

## Log

- **L1**: Program authorization "Segui hasta resolver todos" (2026-12-20); step 2 of the backlog program after sellability-scoring. Explorer map (backend lifecycle) available for the later candidate-history feature; not needed here.
- **L2** (2026-12-20): T1+T2 committed as `ba43910` (319 lines, 8 files). Authorized deviation: `test_research_planner.py` demand allowance raised baseline+2 → baseline+4 (allowances dict) and continuation assertion +2 demand-signal queries (spec-mandated +2 made the old counts stale). Demand area now 9 queries (12 with prior_research); no downstream consumer assumes ≤7. RDD assess on `ba43910` vs `fe39a09`: risk medium, reviewDue false (under_budget), writerSelfVerification stands, no verifier. Slice boundary: 2060 authored changed lines in 11 commits since main; delivery shape is a human decision at publish time.