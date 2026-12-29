# Research pipeline strategies

Separate niche-discovery and market-validation research logic as explicit strategy modules on one shared pipeline. Evidence is born tagged (origin query + niche), niche ranking scores niches by attributed evidence, candidates gain real commercial data, and shared hygiene (domain cap, confidence, ended_at, geo) improves both modes without regressing market_validation.

## Specs

### S1 — Audit baseline (what is broken today)

From the efficiency audit of niche research job `e77dfc7a-12e2-4a34-a7f4-961a9d84003f` (117 evidences, 13 candidates, 5 niches):

- Niche ranking degenerate: all 5 niches `score=0.0`, `score_basis=evidence_support`, `evidence_count=0` — evidence is never attributed to niches; ranking order is arbitrary. User: «el ranking ES el entregable principal del modo nichos».
- Query attribution: 0 evidences record the query that produced them; attempts store no query plan.
- Confidence: 0/117 evidences persist a confidence value (only aggregated inside score rationales).
- Attempt integrity: attempt `succeeded` with `ended_at: null`.
- Geographic coverage: 0/N in all four criterion scores despite geography "Latinoamérica".
- Domain concentration: `www.hotmart.com` = 30/117 URLs (mitigated by source_type diversity: hotmart 38, gumroad 20, payhip 18, hn 17, etsy 8, itchio 7).
- Commercial depth: 13 candidates with `price: null`, `sales: null`, `economics: unavailable`, demand 0.108; `vendabilidad 0.3`, saturation high, 0/13 validated in 2+ marketplaces.

### S2 — Improvement package (user asked what I would improve; approved)

1. **Evidence ↔ niche attribution + two-stage niche pipeline** (niche branch only): planner generates candidate niches first; each niche gets its own scoped queries; evidence is born tagged with `niche_id`; ranking scores niches by attributed evidence instead of guessing. Query rebalance stays INSIDE the niche branch (validation keeps its demand-focused budget).
2. **Commercial extraction** (shared): candidates get price/sales extracted from marketplace product pages already being fetched (Hotmart, Gumroad, Payhip show them). Additive fields only.
3. **Query traceability** (shared): every evidence persists the query that produced it; attempts persist the generated query plan.
4. **Hygiene** (shared): evidence cap per domain keeping the BEST N (by confidence/relevance, target 8-10) — never truncate in arrival order; persist per-evidence confidence; set `ended_at` when attempt succeeds; geographic coverage fix (regional terms per requested geography or matcher fix) — decided after 3 makes it diagnosable.

### S3 — Strategy separation

User: «No seria mejor ya que tienen objetivos diferentes, seria separar la logica de la investigacion de nicho a la de producto?»

Divergence at decision points (what to ask, how to synthesize), uniformity in mechanics (search, dedupe, scoring primitives, storage). Formalize `NicheDiscoveryStrategy` and `MarketValidationStrategy` behind the existing seams: planner branch (`planner.py:230`), `RESEARCH_AREAS.get(research_type, ...)`, report conditional (`report.py:246`). NOT two forked pipelines — the 85% shared machinery (collectors, adapters, dedupe, evidence schema, scoring) stays single.

### S4 — Approval + no-regression constraint

User: «Dale dale hacelo asi podemos cerrar la parte de research».

Constraint from discussion: market_validation must not regress. Domain cap prioritizes best-N; geo fix helps both modes; query rebalance stays in the niche branch. Verification includes one differential check: same market_validation research before/after the change, comparing evidence collected, scores and candidates — explainable differences only, no silent regressions.

## Root cause (T1 map + blob forensics)

1. All 117 audited evidences were built by the connector path via `make_evidence` (`connectors/base.py:22`) — key set `{area, source, url, title, observation, collected_at, confidence, evidence_type, source_type, data_mode, source_metadata}`. The SearXNG path (`worker.py:313-380`) — the only one that sets `search_query` — contributed **0 surviving items** in that run (`errors: []` → either no results or all filtered by observation<60/noise/dedupe). Observability needed: per-path survivor counts.
2. Connector items carry no `search_query`/`niche_id`/`geo_relevance` → `_attributed_evidence` (`report.py:59`) matches `item.search_query == str(task["queries"])` → 0 attributed → ranking `score 0.0 / evidence_count 0`. Geo 0/N same cause (no `geo_relevance` on connector items; matcher `worker.py:160` needs the geography name in text).
3. ~~`ended_at` null~~ — **audit artifact, corrected in L3**: the attempt DID have `ended_at = 2026-12-28T23:53:26` (start 23:45:48 → 7m38s). The audit printed `finished_at`/`completed_at` (keys that do not exist on the attempt row). No work item; `2ee70bb` (12-18) holds.
4. Per-evidence confidence EXISTS as string (high/medium/low); the audit's "0/117" was a numeric-typing artifact. No work item.
5. `sales_count` is never captured by any connector (hardcoded None: `hotmart.py:227`, `gumroad.py:170`, `etsy.py:168`, `payhip.py:159`, `itchio.py:192`; client-rendered: `hotmart_categories.py`). Price/ratings already extracted. Downstream (`candidate_scoring.py:334-410`, DB columns) already wired.
6. `llm_planner.py:273-284`: niche branch shares the SAME area queries across every catalog entry → attribution ambiguous under the LLM path.
7. `make_evidence` accepts `**extra` → tagging connector items needs no base.py change (worker tags after `collect`).

## Tasks

| ID | Specs | Route | Commit |
|----|-------|-------|--------|
| T1 | map | gentle-ai-explore | done |
| T2 | S2.1, S2.3, S2.4-geo, S3 | worker W-1 (planner/worker/report/schemas) | 38e3c51 |
| T3 | S2.2, S2.4-cap | worker W-2 (connectors/aggregator) | 7962e61 |
| T4 | S1 ended_at | ~~inline~~ | dropped — audit artifact (L3) |
| T5 | S4 | orchestrator (differential check) | pinned — GATE only-report (L5) |
| T6 | S4 | gentle-ai-verify | green (static + differential + 616 suite) |
| T7 | close | orchestrator | 71ddfd0+ (L6) |

Risk: W-1 and W-2 both change code market_validation shares (item 3) → S4 differential check required. **Closed green.**

## Log

- L1 (user): «Dale dale hacelo asi podemos cerrar la parte de research» — approving S2+S3 package. Prior user messages: «Quiero que revises la investigacion y me digas que tan eficiente es» (→ S1 audit); «Si lo tuvises que mejorar que harias?» (→ S2); «Esto solo aplica a la investigacion de nichos?» and «No seria mejor ya que tienen objetivos diferentes, seria separar la logica de la investigacion de nicho a la de producto?» (→ S3); «Bien, los otros cambios no van a afectar la calidad de las investigaciones de productos no?» (→ S4 constraint).
- L2 (evidence): T1 map + blob forensics → Root cause section above. Attempt query plan persistence via backend migration DROPPED in favor of `query_plan` inside the report blob (free-form, no migration); attempt-level plan deferred as future work. Confidence audit artifact; ended_at is a real current bug (T4 inline).
- L3 (evidence): T4 DROPPED — `ended_at` correction: the audited attempt had `ended_at = 2026-12-28T23:53:26` (7m38s after start); the audit script printed `finished_at`/`completed_at`, keys that do not exist. Second audit artifact (after confidence). W-1 launched (my8n8vqx-3-33v4); W-2 serialized behind it (parallel-writer admission rejected overlapping `agent/tests/`); branch `feat/research-pipeline-strategies` created.
- L4 (evidence): W-1 finished partial (environmental only): 574 passed + 1 pre-existing collection error (`trafilatura` declared requirements.txt:21, not installed; install authorized by parent). T2 committed `38e3c51` (9 files, +780/−45). Slice boundary note: the branch diff since origin/main counts 9093 lines / 30 commits (prior unmerged waves); this feature's own unit starts at `38e3c51` — delivery shape decided at publish. W-2 launched (my8nu4x6-4-c0gw).
- L5 (evidence): job-3 suite clean **597 passed** with trafilatura installed. Differential harness built (`C:/tmp/diff_pipeline.py`, base worktree `C:/tmp/rd_base` at `38e3c51^`, deterministic market_validation state ×10 items): plan/aggregated/eval/candidates **IDENTICAL**, report differs only by additive `query_plan` (base null → populated). Rerun after W-2: same GATE only-report. W-2 finished completed (616 passed = 597 + 19 new; RED observed). T3 committed `7962e61` (8 files, +584/−18). etsy/payhip documented-unavailable (403+bot protection); hotmart/itchio extract observed markers only; gumroad sales wired for payload-exposed sales_count (observed-absent today).
- L6 (evidence): gentle-ai-verify green — differential exactly 1 diff (`.report.query_plan`, additive); S2.1-S2.4, S3, S4 confirmed clause-by-clause in code; S4 test-edit matrix exact (T3 edited zero existing tests; T2 only the two intentional). Verifier's own suite job hung at task close → orchestrator reran on the committed tree: **616 passed, 2 skipped** (job-5, exit 0). Worktree `C:/tmp/rd_base` removed. Agent :8001 relaunched with new code (was down; job-4). FEATURE CLOSED.