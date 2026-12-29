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
| F1 | S1 | W-3 gentle-ai-worker (cap replacement) | — |
| F2 | S2 | W-4 gentle-ai-worker (logging + SearXNG diagnosis) | — |
| F3 | S3 | W-4 gentle-ai-worker (geo tag, same unit) | — |
| F4 | S1,S2 | orchestrator: differential harness rerun (expected deltas: capped aggregated evidence, geo tags) + commits | — |
| F5 | S4 | orchestrator: restart services + rerun research + comparison report | — |

Risk: F1 changes reducer semantics shared with market_validation (item 3) → differential check.
F3 adds an additive key consumed by both types (item 3, additive).

## Log

- L1 (user, verbatim): «Dale arrancalo nomas, cuando termines relanza los servicios y hace de nuevo la investigacion»
  — approving the three follow-ups (a) cap replacement, (b) logging + SearXNG diagnosis,
  (c) geo tag on connector evidence, followed by service restart and a fresh research run.