# Niche Discovery Research Type

Add a `research_type` discriminator to the research pipeline so it can run autonomous
niche discovery for digital products (the agent generates candidate niches itself and
ranks them by profitability) alongside today's market-validation research.
Backward compatible: default `market_validation` keeps the current behavior unchanged.

## Specs

S1: «lo que yo necesito tambien es poder hacer una invetigacion en la cual obtenga los nichos mas rentables para venta de productos digitales, asi puedo crear diferentes marcas y enfocar varios productos digitales en nichos especificos» — a new research type whose report lists the most profitable niches for selling digital products, each with a suggested digital product.

S2: «yo por ejemplo podria elegir en investigacion de producto o de nicho en el front» — the user chooses the research type (product/market validation vs niche discovery) in the frontend form, per job.

S3: «Y si quiero que directamente me busque cuales son los mejores nichos se puede? o tengo que enviar investigaciones manualmente?» — one job, zero manual per-niche research: the agent generates candidate niches on its own, investigates each, and returns a ranked top-N report.

S4: Default `research_type` = `market_validation` keeps today's behavior byte-for-byte equivalent; all existing tests must pass unchanged.

## Tasks

T1 (S1, S3, S4 — agent core): `research_type` in request schemas, `ResearchState`, and the fail-closed allowlist in `agent/app/main.py:_map_request_body_to_research_state`; planner niche-discovery branch that generates candidate niches and per-niche queries (demand, competition/saturation, commercial evidence); evaluator/aggregator/report generalized area vocabulary and niche-ranking report output; tests. Route: delegated worker. Commit: 5d32034 (done).

T2 (S2 — backend): `research_type` in `ResearchJobInitialCreateRequest` and dispatch/service passthrough (JSONB persistence needs no migration). Route: inline. Commit: 374d929 (done).

T3 (S2 — frontend): research type selector in the research form, adaptive fields, and niche-ranking rendering in the report view. Route: inline. Commit: 066b216 (done).

T4 (S1-S4 — verification): full relevant test suites plus an end-to-end smoke of both research types; differential check that market_validation output is unchanged. Route: inline. Status: done (evidence in L8).

## Delivery

Forecast authored changed lines: ~600 (agent core ~350, backend ~40, frontend ~200, tests included in units). Over the 400-line heuristic → multiple work-unit commits; slice boundaries recorded per commit below. Strategy: ask-on-risk (decided only when the user asks to publish). Commits: 374d929 (T2 backend, 91 lines), 5d32034 (T1 agent core, 823 lines incl. 24 tests). Note: this feature branch stacks on feat/research-quality history (27k lines vs main pre-existing); delivery shape is a publish-time decision, not affected by local work-unit commits. Slice boundary: 28,379 authored changed lines in 61 commits on feat/niche-discovery since main (lock files excluded) — past the ~400-line slice; local work-unit commits are 374d929, 5d32034, 066b216 (+ this doc update); publish shape (single PR vs stacked/chained) decided at publish time.

## Log

L1: «Buenas necesito que modifiquemos algo, en este momento yo puedo mandar una investigacion y la obtengo sin problemas, pero lo que yo necesito tambien es poder hacer una invetigacion en la cual obtenga los nichos mas rentables para venta de productos digitales, asi puedo crear diferentes marcas y enfocar varios productos digitales en nichos especificos, como me recomendas adaptar data agent ?»
L2: «Quiero entender como funcionaria, yo por ejemplo podria elegir en investigacion de producto o de nicho en el front o como es ?»
L3: «Y si quiero que directamente me busque cuales son los mejores nichos se puede? o tengo que enviar investigaciones manualmente?»
L4: User chose «Sí, implementá completo»: frontend selector + research_type in agent/backend + niche planner + ranking, with tests and per-unit commits.
L5 (T2 evidence): backend RED→GREEN. 5 new tests (3 schema + 2 dispatch); full backend suite 224 passed in 4.29s. Commit 374d929. Deployment ordering: backend always sends research_type in the agent payload, so agent T1 (allowlist acceptance) must land before deploying the backend change — same feature branch, consistent at feature completion. Risk: none (additive optional field, default preserves behavior; proven by unchanged existing tests).
L6 (T1 evidence, from worker handoff): S1, S3, S4 covered (S2 is T2/T3). 24 new tests in agent/tests/research/test_niche_discovery.py; RED 17 failed/7 passed → GREEN 24 passed; research suite 295 passed, 11 skipped, 0 failed (84.7s); api/plan-node/llm suites 22 passed, 22 DB-skipped. Commit 5d32034 (spot-checked focused suite 24/24 before commit). Niche-generation approach: deterministic seed catalog of 7 digital-product niches + search-based extraction; llm_service.call_model is only wired to the legacy plan_node graph and blocks up to 120s against remote Ollama, not viable inside the deterministic durable research planner (fallback sanctioned by task; rationale in planner.py comments). Worker risks noted: niche mode fans out to 21 worker tasks (7×3) vs 3 today; market-level connectors repeat per niche task (correctness intact, mocked in tests); legacy /research/run JSON now includes niche_ranking: null on market_validation (additive); niche attribution relies on search_query exact-list-repr equality. Review focus: main.py fail-closed validation placement, report.py scoring honesty (EVIDENCE_SUPPORT_CAP=4.0), planner.py NICHE_CATALOG, schemas ResearchArea additive extension.
L8 (T4 evidence): suites re-run green — backend 224 passed; agent tests/research + tests/services/research 295 passed, 11 skipped; frontend npm run build OK. Live E2E (user-authorized): started backend :8000 + agent :8001 (postgres/SearXNG/model-router already up; services stopped after E2E to restore state). Disposable user note: EmailStr rejects special-use domains (test.local → 422); used example.com. market_validation: job researching → review_required, report_status completed, persisted report keys exactly the 16 legacy keys with niche_ranking absent → S4 differential confirmed live. niche_discovery: researching → review_required (7 polls), report_status completed, niche_ranking present with 5 entries (top-N=5), each with rank/niche/score/score_basis/suggested_product; all scores 4.0 basis evidence_support — honest EVIDENCE_SUPPORT_CAP because SearXNG yielded no commercial sales evidence (ranking tied at cap, products still suggested per niche). RDD assess on the three work-unit commits: medium risk, under_budget, review not due, no escalation. S1-S4 all covered.
L7 (T3 evidence): frontend selector «Tipo de investigación» (Producto/mercado específico | Descubrimiento de nichos) with adaptive labels/placeholders, explanatory hint in niche mode, research_type sent on submit and restored on deepen; niche_ranking rendering in research-report.tsx (rank, niche, score with honest basis label, suggested product, price/currency, evidence count) using the existing defensive helpers. Verification: npm run build (tsc -b + vite) passes. No frontend test framework exists in the repo; build is the structural check. S2 covered.