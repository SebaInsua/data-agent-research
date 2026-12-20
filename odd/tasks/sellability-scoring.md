# sellability-scoring

Composite sellability score and competition/saturation metric (backlog B3+B4 from `odd/tasks/research-quality.md`). Builds on research-evidence-upgrade T1 (commercial extraction in `source_metadata.commercial`).

## Specs

- **S1**: "B3 — Composite sellability score: demand × competition × margin × creation effort × platform legality, ranking candidate products, replacing/augmenting plain evidence confidence." (verbatim, backlog B3)
- **S2**: "B4 — Competition/saturation metric: count and quality of similar existing products; high demand + low saturation is the buy signal." (verbatim, backlog B4)

## Design (orchestrator, 2026-12-19)

Candidates derived from aggregated evidence: items whose `source_metadata.commercial.marketplace` is not None. Group by (marketplace, title stem = first 40 normalized chars). Deterministic formulas, all components 0-1, final score 0-10:
- demand = min(1.0, sales_count/500 + reviews_count/2000) (None → 0)
- competition_factor = 1/(1 + cross-marketplace count for same title stem)
- margin_factor = min(1.0, price/50) if price known else 0.5 (neutral)
- legality = 1.0 known marketplace else 0.4 (creation effort folded into demand/margin proxies; documented in module docstring)
- sellability = round(demand × competition_factor × margin_factor × legality × 10, 1)
Saturation (B4): competition_index = distinct commercial evidence URLs; levels low(<5)/medium(5-15)/high(>15); cross-marketplace duplicates per title stem count as quality-of-saturation signal.
Integration (additive only): `Candidate` pydantic model + `ResearchReport.candidates` default []; evaluator emits state["candidates"] + a "vendabilidad" score entry; report node passes candidates through. findings/list[str] and existing scores untouched.

## Tasks

- T1 | S1, S2 | scoring-module | resolved | New `candidate_scoring.py`: build_candidates, saturation metric, sellability formula, ranking. Route: single writer. Commit: `812a980` (237-line module + 360-line tests).
- T2 | S1, S2 | evaluator-report-wiring | resolved | State key candidates, "vendabilidad" score entry, schema Candidate + report passthrough, additive only. Route: same writer (one cohesive unit). Commit: `812a980`. Full suite 206 passed / 34 skipped / 0 failed. RDD assess: risk medium, reviewDue false (under_budget), writerSelfVerification stands, no verifier.

## Log

- **L1**: "Segui hasta resolver todos" — user authorization (verbatim) to resolve all remaining backlog improvements; this feature is step 1 (B3+B4). Prior context: "Buenas vamos a continuar con data agent, la idea es pulir al maximo la capacidad de investigacion..." (research-evidence-upgrade, closed 2026-12-19).
- **L2** (2026-12-20): T1+T2 completed and committed as `812a980` on `feat/sellability-scoring` (644 lines). Authorized deviation: `test_research_graph.py:56` re-pinned from `len(scores)==3` to the exact criteria list `["demanda","competencia","problemas","vendabilidad"]` (spec-required 4th entry made the old assertion stale). Slice boundary: 1717 authored changed lines in 9 commits since main (365 inherited research-quality + 695 research-evidence-upgrade + 644 this); delivery shape (chained PR vs squash-merge) is a human decision at publish time. RDD assess on `812a980` vs `241a10c`: risk medium, reviewDue false, self-verification stands.