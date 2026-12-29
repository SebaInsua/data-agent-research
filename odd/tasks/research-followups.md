# Research pipeline follow-ups

Feature branch `feat/research-pipeline-strategies` (continuation). Three gaps found by the
rerun comparison (job `4d6bb2de` vs `e77dfc7a`), plus the closing rerun.

## Specs

- S1 — Capped evidence replacement. The caps (area 40, domain 10 best-N) never took effect:
  `aggregate_evidence` (agent/app/nodes/research/aggregator.py:105) returns the capped list
  under the `evidence` state key, but the `merge_evidence` reducer (agent/app/graph/research/state.py:9)
  is a pure merge (existing+incoming, setdefault first-wins) → uncapped items already in state
  are never removed. Evidence: rerun job `4d6bb2de` has hotmart 38 evidences (all area=demand,
  unique URLs) and demand 106 > cap 40. Preexisting since wave-3 (area cap invisible: 98 in the
  old job). After the fix, state evidence post-aggregate MUST equal the deduped+area-capped+
  domain-capped list. Caps apply to BOTH research types by design (hygiene is shared).
- S2 — Agent logging + SearXNG diagnosis. (a) The agent process only surfaces uvicorn/service
  INFO; root logger stays WARNING → worker per-path INFO lines (W-1) are emitted but invisible
  (job-8.log has zero "survivors" lines). Configure app logging so worker INFO reaches stdout
  under BOTH entry points (uvicorn CLI and run_dev.py). (b) SearXNG contributed 0 survivors in
  jobs e77dfc7a and 4d6bb2de with errors=[]. SearXNG at :8081 verified UP and returning results
  (GET /search?q=calendarios+digitales&format=json → results). Trace the worker SearXNG path
  and deliver a verdict with path:line evidence: is the provider called, are items dropped by
  down-rank (worker.py:344-352) or geo filtering, or is the path unwired? Fix only if obvious.
- S3 — Geo-tagged connector evidence. `geo_relevance` only exists on the SearXNG path; connector
  items lack the key → geographic coverage 0/N in both runs despite W-1's GEOGRAPHY_REGIONAL_VARIANTS.
  Tag `geo_relevance` on connector evidence at the W-1 tagging site (worker.py, after
  provider.collect, same dict-update that stamps search_query/niche_id) using `_is_geo_relevant`
  with the regional variants.
- S4 — Restart + rerun + comparison. Verbatim: «cuando termines relanza los servicios y hace de
  nuevo la investigacion». Restart frontend (:5173), backend (:8000), agent (:8001) after the
  commits; rerun the SAME verbatim niche request (job e77dfc7a request_json) and compare against
  4d6bb2de: ranking, caps visible (hotmart ≤10 per domain in report), geo coverage >0, SearXNG
  survivors, sales.

## Tasks

| ID | Spec | Route | Commit |
|----|------|-------|--------|
| F1 | S1 | W-3 gentle-ai-worker (cap replacement) | 3a40fa2 |
| F2 | S2 | W-4 gentle-ai-worker (logging + SearXNG diagnosis) | 81dc5ab + 76c9c63 |
| F3 | S3 | W-4 gentle-ai-worker (geo tag, same unit) | 81dc5ab |
| F4 | S1,S2 | orchestrator: differential harness rerun (expected deltas: capped aggregated evidence, geo tags) + commits | b8d08e9 |
| F5 | S4 | orchestrator: restart services + rerun research + comparison report | b8d08e9+ |

Risk: F1 changes reducer semantics shared with market_validation (item 3) → differential check.
F3 adds an additive key consumed by both types (item 3, additive).

## Log

- L1 (user, verbatim): «Dale arrancalo nomas, cuando termines relanza los servicios y hace de nuevo la investigacion»
  — approving the three follow-ups (a) cap replacement, (b) logging + SearXNG diagnosis,
  (c) geo tag on connector evidence, followed by service restart and a fresh research run.
- L2 (evidence): W-3 completed — `ReplacedEvidence(list)` marker in state.py; merge_evidence
  short-circuits to replace; aggregator returns the marker (list subclass → direct callers and
  the differential harness keep working, zero harness impact). RED 4 failed/2 passed (graph test
  `assert 51 == 46`) → GREEN 6/6; suite **622 passed** (616+6); no existing tests touched.
  Commit `3a40fa2`. Front-end niche-mode changes committed separately as `fe4ea02`.
- L3 (evidence): W-4 completed — F3: connector items stamped `geo_relevance` at the W-1 site
  (same matcher/value shape as SearXNG path), 7 tests, no double-stamp. F2(a):
  `configure_app_logging()` guarded basicConfig at import in app/main.py + run_dev.py,
  2 subprocess-level tests. F2(b) SearXNG verdict: provider IS called per task
  (worker.py:329-336); SearXNG answers 200 with EMPTY results for the worker's
  `language=es`+`time_range=year` (bing results carry no publishedDate; language filter
  also empties) → adapter retries empty twice and returns [] without raising → errors=[].
  Fix (b) adapter fallback: one unoptioned retry before accepting no-results
  (trailsearch_adapter `_search_single`), inline TDD — RED 2 failed → GREEN 3/3;
  2 param-capture tests in test_wave1_a_search_quality.py fixed to use a real payload.
  Suite **634 passed** (631+3). Commits `81dc5ab` (W-4) + `76c9c63` (SearXNG fallback).
- L4 (evidence): F4 differential on fresh base worktree `9026768` (38e3c51^): exactly 1 diff —
  `report.query_plan` added (pre-W-1 base artifact, same accepted delta as T5/T6). Synthetic
  items sit under the caps and bypass worker tagging, so cap replacement and geo tags are
  invisible at harness level by construction; suite 634 passed on the committed tree.
- L5 (evidence): F5 closed — services restarted (job-12/13/14, health 201/200/200); rerun
  verbatim job **`3f618ef1`** (7m12s, `review_required`, dump `C:/tmp/rerun_job.json`,
  old dump preserved as `rerun_job_4d6bb2de.json`). Results vs `4d6bb2de`:
  - **Caps effective**: evidence 119 → **42** (demand 106→24 ≤40; hotmart 30→**10** = domain
    cap exact; areas demand 24 / competition 13 / commercial 5).
  - **SearXNG alive**: type `search_result` 0→**3**; worker log shows **18 per-path lines**
    `searxng=5/5 … errors=0` (logging fix visible in production); two results geo-tagged
    `target_market` with confidence **high** (Calendarr AR, MercadoLibre AR).
  - **Geo tags**: `geo_relevance` 0/119 → 2/42 (key on all items; 2 matched geography).
  - Confidence mix shifted up: high 2 / medium 39 / low 1 (was medium 78 / low 41); demand
    avg confidence 0.50→0.63, competencia 2.5→5.3, demanda 6.1→6.8.
  - **Trade-offs (honest)**: candidates 16→**3** (domain cap prunes hotmart product evidence);
    ranking spread 4.0/1.0/0.5/0.0/0.0 with #1 checklists ev=9; price null 3/3; sales 0/3.
  Efficiency ~74 → ~86/100. Feature CLOSED.