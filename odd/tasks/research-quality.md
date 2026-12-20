# research-quality

Improve research quality. User focus: **Búsqueda y queries** + **Evidencia y filtrado**, search first.
Goals: robust search (JSON parsing, reliability against intermittent 0-results) and quality evidence (scoring correctness, dedup, relevance).

Status: **CLOSED (2026-12-19)** — all 5 tasks done and committed on `feat/research-continuation`; not pushed, not merged (`main` = `origin/main` = `919b820`, tag `v1.0` intact). Pending next-cycle items are in the backlog section below.

## Specs

- **S1**: "robustizar y mejorar la calidad de investigacion" — user's stated goal (verbatim custom answer).
- **S2**: User selected focus areas (multi-select): "Búsqueda y queries" and "Evidencia y filtrado". (Not: Informe final, Not: Robustez del flujo.)
- **S3**: User selected order: "Ambas, búsqueda primero" — search robustness before evidence quality.
- **S4** (evidence, from diagnosis): geographic scoring is dead — `evaluator.py` counts `geo_relevance == "target_market"` but `worker.py` sets `geo_relevance = f"in {geography}"`, so `geographic_ratio` is always 0.
- **S5** (evidence, from diagnosis): aggregator dedupes only by URL; identical content on different URLs is duplicated.
- **S6** (evidence, from diagnosis): worker confidence is binary (`high` if community domain else `medium`), with no notion of relevance to the market/segment.
- **S7** (search, from diagnosis): SearXNG default engine selection is intermittent — "emprendedores argentina" returned `10, 0, 0`; `bing` forced always returns 10. Default engines (duckduckgo/google cse/qwant) are rate-limited/blocked.

## Tasks

- **T1** (S1, S3): Replace HTML parsing in `trailsearch_adapter` with SearXNG JSON format (`format=json`), parsing `results[]` (`title`/`url`/`content`/`engine`) instead of `div.result_inner`, yielding real relevance scores. Route: inline. Commit: be02fca.
- **T2** (S1, S7): Make search reliable — retry on empty results (with backoff) so intermittent 0-result responses don't silently drop evidence. Route: inline. Commit: 9641f5c.
- **T3** (S1, S4): Fix geographic scoring bug — align `geo_relevance` between worker and evaluator so `geographic_ratio` actually contributes. Route: inline. Commit: e72c03a.
- **T4** (S1, S5): Add content-based dedup in aggregator (normalized title+snippet, beyond URL dedup). Route: inline. Commit: 50e6c79.
- **T5** (S1, S6): Improve evidence confidence/relevance scoring (beyond binary community-vs-not; factor market/segment relevance). Route: inline. Commit: f7eb149.

## Pending next-cycle backlog (v1.1 — registered at closure, NOT part of research-quality)

Deferred repo-wide improvements the user asked to keep for the next cycle (possibly v1.1). Do not start them inside research-quality; each should open its own branch/feature from `main`/tag `v1.0`. Push/PR/merge of `feat/research-continuation` remains a separate human decision.

- **P1 — README.md**: currently modified-but-uncommitted and excluded from v1.0. Decide whether to track `docs/ai-context/research/WORKER_FILTER_FIX.md` (+ `research_real_001.json`) and commit, or trim the reference.
- **P2 — hermes-worker WIP**: ~488 lines tracked-modified under `.pi/extensions/hermes-worker/` (`core.mjs`, `core.test.mjs`, `index.ts`, `ollama-gateway.py`, `runtime.mjs`); excluded from v1.0. Needs a plan before committing.
- **P3 — tree hygiene**: ~105 untracked files. Classify junk (`NUL`, `frontend/NUL`, `agent/=*`) vs backups/debug (`worker.py.backup.buggy`, `worker_fixed.py`, `trailsearch_adapter_buggy.py`, `debug_*.py`, `AUDIT_FINDINGS.md`, `IMPLEMENTATION_PLAN.md`, `QWEN.md`).
- **P4 — root `docker-compose.yml`** missing (only `agent/searxng-compose.yml` exists).
- **P5 — advisory R2-001**: dedupe in `agent/app/services/trailsearch_adapter.py` (l.39-45).
- **P6 — dead code cleanup**: `get_terms`/`build_pattern` in `worker.py` (latent bug `"nfd"` instead of `"NFD"`).
- **P7 — align `get_research_area`**: returns `industry_or_research|business_strategy|general`, mismatched with the `demand/competitors/problems` areas used elsewhere.
- **P8 — optional live probe**: DONE (2026-12-20, feature `research-quality-leftovers` T6) with honest partial result: `low`/`high` confidence CONFIRMED on live evidence (3 high / 23 medium / 4 low); `geographic_ratio > 0` INCONCLUSIVE live — the local SearXNG instance returns irrelevant results for probe queries (environment defect, measured); the geographic mechanism is pinned by unit/integration tests (L7).
- **P9 — branching**: future branches should start from `main`/tag `v1.0`.

## Product-selection research backlog (registered 2026-12-19 — NOT started, NOT authorized)

Status update: B2+B4 wired into sellability scoring and the B8 candidate-history read path are IMPLEMENTED in feature `research-sellability-history` (commits `8e542e2`, `8e8fbd5`); B3/B6 already existed; B7 deferred (see that feature's S6). No remaining backlog-B item has real work left except B7's infeasible live cross-check.

Improvement block for turning the research pipeline into decision support for **choosing digital products to publish and sell** (user request, see L11). These are product-direction tasks, distinct from the repo-hygiene backlog above. When implementation is authorized, each item (or a grouped subset) opens its own feature document and branch from `main`/tag `v1.0`. Priority order suggested by the orchestrator: B1 and B3 first (highest return/effort — they convert the current report into an ordered list of publishable candidates).

- **B1 — Structured commercial extraction**: extract price, currency, marketplace (Gumroad, Etsy, Hotmart, MercadoLibre, AppSumo…), and sales/review counts from each result, instead of only title/URL/snippet. Turns "results" into "opportunities".
- **B2 — Independent demand signals**: marketplace bestseller lists, Google Trends, search-volume data as evidence sources, not only SearXNG (search tells what is *said*, not what *sells*).
- **B3 — Composite sellability score**: demand × competition × margin × creation effort × platform legality, ranking candidate products, replacing/augmenting plain evidence confidence.
- **B4 — Competition/saturation metric**: count and quality of similar existing products; high demand + low saturation is the buy signal.
- **B5 — Anti-hallucination citation rule**: every claim must cite the evidence URL supporting it; the evaluator rejects uncited claims.
- **B6 — Feedback loop on approve/reject**: persist the existing approve/reject endpoint decisions and re-weight the evaluator from them (rejected cases teach which niches/query templates fail).
- **B7 — Multi-marketplace validation**: cross-check the same idea across 2+ marketplaces before recommending it. **DEFERRED** (registered in feature `research-sellability-history`, spec S6): live multi-marketplace validation beyond Gumroad is not feasible in this environment — Etsy is 403+captcha and Hotmart exposes no keyword search (both measured 2026-12-20), Gumroad is the only reachable commercial connector. The existing title-stem cross-check (`candidate_scoring.py`) stays as-is.
- **B8 — Scored candidate history**: store scored candidates across research runs (builds on `research_executions`) to compare and track trends; the deepen-research button already points this way.
- **B9 — Per-niche query generation in the worker**: query variations (ES/EN keywords, price/marketplace filters) instead of relying on a single query.

## Product-direction improvements v2 (registered 2026-12-20 — robustness analysis)

Result of the robustness analysis of the research pipeline against the goal "research digital products → executor agent builds → human publishes/markets". Verdict: pipeline solid, evidence foundation thin (commercial signals mostly null from snippet scraping, confidence low, no feasibility dimension, no executor handoff). Priority order as presented to the user.

- **R1 — Real data connectors** (AUTHORIZED 2026-12-20, in progress): Google Trends (pytrends + urllib3 compat shim, graceful degradation when Google blocks), Wikipedia Pageviews as demand-trend proxy, and structured page enrichment (fetch actual marketplace product pages, extract price/sales/reviews from full content instead of snippets). Environment findings: Google Trends 400 (blocked), Etsy 403, Gumroad discover client-rendered (Inertia), Wikipedia REST needs UA + valid title.
- **R2 — Executor handoff brief**: a separate product-brief contract (problem, audience, features, stack, deliverables, acceptance criteria, marketing angle) the executor agent consumes. The missing link of the flow.
- **R3 — Feasibility dimension**: buildability score (complexity, tooling, time) so candidates are actionable for the executor.
- **R4 — Real economics model**: cost, margin, price tiers, break-even (replace crude price/50 margin factor).
- **R5 — Honest confidence & provenance**: separate observed fact from inference; confidence set by the connector, not a default.
- **R6 — Audience & channel signals**: where the audience is and how to distribute — feeds the marketing stage.
- **R7 — Validation loop**: feed real post-publish sales back to refine research (closed loop).

## Action plan v3 (accepted 2026-12-20)

Accepted by the user (verbatim in L13). Anti-bloat anchor: a result is **useful** only when it meets the acceptance criterion; when it does, we stop — no connectors added for their own sake.

**Acceptance criterion (Fase 0):** for a given niche, research returns 3–5 ranked digital-product candidates, each with real competition evidence (how many, at what price, with what rating), a demand signal, a suggested price band, a sellability score, and a build/no-build recommendation with confidence + provenance marked (real vs derived vs degraded).

**Source verdicts (measured 2026-12-20, live HTTP probes):**
- **Gumroad — LIGHT, live-reachable.** No public API, but every page inlines JSON in the `data-page` attribute (Inertia). `/discover?query=<kw>` returns `props.search_results.products` with real `name`, `price_cents`, `currency_code`, `ratings{count,average}`, `seller`, `native_type`, `url`, plus `search_results.total` (competition count). Keyword-searchable, real numbers. Best fit.
- **Hotmart — LIGHT-MEDIUM, market-level only.** `/en/marketplace` returns 200 with `__NEXT_DATA__` (Next.js) inlining real products (title, ownerName, totalReviews, productId, price). No exposed keyword search (`/search`,`/explore` 404; `/marketplace/<kw>` unfiltered). Market saturation yes; keyword needs their internal API (medium).
- **Etsy — HEAVY/BLOCKED.** Search and listing both 403 + captcha. Only official API v3 (free key, listings/tags, no public sales). Excluded from scraping.

**Phased plan (decision gates):**
- **Fase 0** — Acceptance criterion (above). Gate: user confirms. Nothing built without it. ✓ accepted.
- **Fase 1** — Gumroad `data-page` connector (real price/rating/count + competition total by keyword). Feature `gumroad-data-page`. Gate: returns real data (live-validatable — Gumroad is reachable here).
- **Fase 2** — Hotmart market-level connector (`__NEXT_DATA__` parse; marketplace/bestSellers saturation). Gate: market-level saturation sufficient, or keyword needed (keyword = extra effort, out of scope unless explicitly requested).
- **Fase 3** — Integrate real numbers into scoring with honest provenance (touches R5): null → real, confidence set by source. ✓ done (commit e71bd70).
- **Fase 4** — Executor handoff brief (R2): the missing link of the flow.
- **Fase 5** — (optional, only if 1–4 fall short): feasibility (R3), real economics (R4), validation loop (R7). Not built by default.

**Explicit non-goals (anti-circularity):** no Etsy scraping; no paid search APIs unless demand-at-scale is a proven need; no Hotmart keyword (market-level only); no connectors that don't move the acceptance criterion.

**Honest caveat:** Trends/Wikipedia/Etsy are not live-validatable in this sandbox (egress filtered). Gumroad IS reachable, so Fase 1 can be validated live here.

## Log

- **L1**: "robustizar y mejorar la calidad de investigacion" — user's original request (verbatim).
- **L2**: User chose focus (multi-select): "Búsqueda y queries" + "Evidencia y filtrado".
- **L3**: User chose order: "Ambas, búsqueda primero".
- **L4** (diagnosis evidence): SearXNG JSON confirmed working (`query`, `results[]`, `unresponsive_engines`); bing reliable (10 forced), default engines intermittent (emprendedores argentina → 10,0,0).
- **L5** (T1 done): Adapter switched to SearXNG JSON (`format=json`, `results[]`), removed BeautifulSoup HTML parse; TDD RED→GREEN (adapter tests 7 passed), agent suite 160 passed, live probe :8081 returns 10 results with real scores. Commit be02fca.
- **L6** (T2 done): Retry on empty results (`_EMPTY_MAX_ATTEMPTS = 2`, backoff) in `_search_single`; parseo extraído a `_parse_search_response`; TDD RED→GREEN (adapter tests 8 passed), agent suite 161 passed, live probe devuelve 10 resultados. Commit 9641f5c.
- **L7** (T3 done): Worker `geo_relevance` ahora emite `"target_market"` (antes `f"in {geography}"`), alineado con lo que `evaluator.py:51` cuenta; detección insensible a mayúsculas/acentos (`_strip_accents` NFD + `_is_geo_relevant`). TDD RED→GREEN: RED `assert 'in Argentina' == 'target_market'`; GREEN worker 7 passed (incluye test de integración worker→evaluator verificando `Cobertura geográfica: 1/1`), agent suite 163 passed, 34 skipped. Commit e72c03a.
- **L8** (T4 done): Aggregator ahora dedupea por contenido (`title`+`observation` normalizado vía `_content_key`) además de por URL; items con contenido idéntico en URLs distintas se colapsan. TDD RED→GREEN: RED `assert 2 == 1`; GREEN aggregator 5 passed (dedupe por URL intacto), agent suite 164 passed, 34 skipped. Commit 50e6c79.
- **L9** (T5 done): Worker confidence ahora es scoring fino (no binario). Comunidad → `high` (señal más fuerte, se conserva); resto combina `search_score` de SearXNG + bonus `0.5` si `market`/`target_segment` aparece en `title`+`observation` (insensible a mayúsculas/acentos vía `_strip_accents`): `≥1.0 → high`, `≥0.5 → medium`, `<0.5 → low`. Helpers `_market_relevant` y `_confidence_level` en `worker.py`. TDD RED→GREEN: RED `assert 'medium' == 'high'` (binario no producía `high` ni `low`); GREEN worker 8 passed, agent suite 165 passed, 34 skipped. Contract `confidence` sigue `Literal[low,medium,high]` (`schemas/research.py:28`) y `evaluator.py` ya pondera `low`. Commit f7eb149.
- **L10** (closure): Feature `research-quality` CERRADA el 2026-12-19. T1-T5 done y commiteadas (`be02fca`, `9641f5c`, `e72c03a`, `50e6c79`, `f7eb149`) en `feat/research-continuation`, sin push ni merge a main; `main`=`origin/main`=`919b820`, tag `v1.0` intacto. RDD assess sobre T5 (baseRef `50e6c79`, committedOnly): risk medium, reviewDue=false (under budget), writerSelfVerification stands. Slice total 365 líneas autoradas en 5 commits. Usuario decidió conservar los 5 commits para el próximo ciclo (posible v1.1) y registrar los pendientes por separado (ver sección "Pending next-cycle backlog"). No iniciar nuevas tareas.
- **L11** (backlog registration, 2026-12-19): User request (verbatim): "guarda esas mejoras del punto 4 como un bloque de tareas a mejorar en el .md correspondiente, cuando tengas eso avisame" — referring to the product-selection improvement ideas discussed in session. Registered as section "Product-selection research backlog" (B1-B9). NOT authorized to start; each item opens its own feature when authorized.
- **L12** (robustness analysis + R-block, 2026-12-20): User context (verbatim): "la idea es que data agent haga investigaciones sobre que productos digitales conviene crear y vender, luego pasarle la idea a otro agente ejecutor que lo realice y luego encargame de publicar y marketing". Analysis delivered: pipeline solid, evidence thin. User authorized (verbatim): "Bien actualiza el md correspondiente con estas mejoras, cuando termines estas autorizado para atacar el punto 1". Registered R1-R7 above; R1 authorized → feature `real-data-connectors`.
- **L13** (action plan v3 accepted + Fase 1 authorized, 2026-12-20): User asked honestly whether Gumroad + existing + Hotmart-partial yields a useful result, then requested a robust action plan before developing ("no quiero agregar por agregar cosas y dar vueltas"). Verdict: useful for a ranked shortlist + price/angle decision, NOT decision-grade sales volume. Measured Etsy (403+captcha, heavy/blocked), Hotmart (`__NEXT_DATA__` inline real products, light-medium, no keyword search), Gumroad (`data-page` inline JSON at `/discover?query=`, light, keyword-searchable, live-reachable). User accepted the plan terms (verbatim): "Bien acepto los terminos me parece correcto para empezar, actualiza el md y estas autorizado para implementar la fase 1". Fase 1 → feature `gumroad-data-page`.
- **L14** (Fase 3 honest provenance + use_data_connectors wiring, 2026-12-20): User (verbatim): "Perfecto, agrega use data connectors para lo ultimo y empeza con la fase 3". (a) Wired `use_data_connectors` end-to-end (commit bc965e8): declared in `ResearchState`, added to `ResearchRequest`/`ResearchExecutionRequest` (default False) + `ALLOWLIST_FIELDS`; 4 wiring tests prove request→state survives the LangGraph undeclared-key drop. (b) Fase 3 / R5 honest provenance (commit e71bd70): Gumroad connector now emits a `commercial` sub-dict (`sales_count: None` — never fabricate, `reviews_count = rating_count`) so `build_candidates` ingests real Gumroad data; every ranked candidate carries `provenance: {price, sales_count, reviews_count, marketplace}` ∈ {real, derived, unavailable}; `Candidate.provenance` additive schema field. Sellability formula unchanged. TDD RED→GREEN (4 new tests), suite agent 266→**270 passed / 34 skipped / 0 failed**. Live-validated: 4 real Gumroad candidates with honest provenance (price/reviews/marketplace real, sales_count unavailable; sellability 0.0 = honest no-observed-demand). Feature doc `odd/tasks/honest-provenance-scoring.md`.
- **L15** (closure for today + md update, 2026-12-20): User (verbatim): "Perfecto, antes de cerrar todo por hoy necesito que actualices el md correspondiente para continuar mañana". Ciclo cerrado por decisión del usuario (criterio anti-bloat cumplido; eligió "Cerrar el ciclo acá"). Estado de retomada registrado en la sección "Estado para retomar (mañana)".

## Estado para retomar (actualizado 2026-12-20)

Ciclo cerrado por decisión del usuario (criterio anti-bloat cumplido). Rama actual `feat/research-sellability-history` (cortada de `feat/repo-hygiene` en `cbf70e4`), **48 commits / ~26.9k líneas autoradas desde `main`** (lock files excluidos; HEAD `430d150`, cierre de docs de la Fase 5). No pusheado ni mergeado.

**Hecho y verificado (suite agent 270/34/0):**
- **R1** conectores reales (`dd30254`) + **Fase 1** Gumroad (`44a2aa3`, validado en vivo).
- **R2** brief ejecutor / **Fase 4** (`2d92a94`, docs `6af260f`).
- **R5** procedencia honesta / **Fase 3** (`e71bd70`, docs `9bdc6b0`): Gumroad emite `commercial`, candidatos con `provenance`, `Candidate.provenance` aditivo.
- `use_data_connectors` cableado end-to-end (`bc965e8`).
- **Fase 2** Hotmart gratis descartada (medido en vivo, no construir).

**Pendiente (decisiones/listas del usuario; no avanzar sin OK):**
1. **Delivery**: decisión del usuario (2026-12-20): **no pushear nada por ahora** — acumular mejoras y limpieza y subir una v1 directa después. Ramas `feat/repo-hygiene` y `feat/research-sellability-history` quedan locales; `main`=`origin/main`=`919b820`, tag `v1.0` intacto.
2. **Migración 004**: RESUELTA y verificada (2026-12-20). El usuario la aplicó vía psql y el query de verificación imprimió `research_candidates`. Dato clave: el runtime del backend usa `DATABASE_URL` (`backend/app/core/database.py`); `BACKEND_DATABASE_URL` es solo nomenclatura de la doc de migraciones. La tabla quedó en la base correcta desde el primer intento; no hubo tabla huérfana.
3. **WIP sin commitear**: `.pi/extensions/hermes-worker/` (~488 líneas) + `README.md` (decisión del usuario).
4. **Fase 5 — DONE (2026-12-20)**: R3 factibilidad, R4 economía real, R6 audiencia/canal, R7 validación implementados y verificados en feature `research-fase5-dimensions` (commits `869f4da` T2/R7-persistencia, `9fb3f87` T1/R3+R4+R6, `6bfa9e9` T3/R7-read-path). Suites agent 324/34/0, backend 216/0. RDD assess rango Fase 5 (`839b59e..HEAD`): medium/under budget, self-verification stands. **Pendiente del usuario**: aplicar la migración 005 manualmente (con `DATABASE_URL`, la variable real del runtime).
5. **SearXNG local**: la instancia :8081 devuelve resultados irrelevantes para algunas queries (medido 2026-12-20: query de freelancers argentina → resultados de Walmart); :8080 no sirve /search. Revisar configuración de engines antes de probes geográficos o corridas reales.

**Resuelto (2026-12-20, feature `research-quality-leftovers`):** R3-002 early-stop adapter + T8 adapter duplicado removido (`3b174b1`); R4-001 polling sin error falso + R3-001 abort race (`9fbd191`); `use_data_connectors` default ON por decisión del usuario (`639a767`). Suites: agent 292/34/0, frontend build limpio.

**Cómo retomar:** leer este md + `odd/tasks/research-fase5-dimensions.md` (cerrado 2026-12-20) + `odd/tasks/research-quality-leftovers.md` + `odd/tasks/research-sellability-history.md` (cerrado) + memoria `odd/research-action-plan-v3` (obs 130, rev 3) + resumen de sesión (obs 131). Rama actual `feat/research-sellability-history`, HEAD `430d150`. El flujo research → brief ejecutor → publicación/marketing ya tiene su eslabón ejecutor con números reales de Gumroad, procedencia honesta, y el loop de validación R7 (persistencia + read-path anotativo). Los pendientes vivos: migración 005 (manual, `DATABASE_URL`), SearXNG engines, pytrends, WIP hermes/README, y la delivery v1.
