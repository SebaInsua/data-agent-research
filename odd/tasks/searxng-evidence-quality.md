# SearXNG evidence quality

Goal: raise web-search evidence quality of the research pipeline to the free ceiling — no generic junk (Canva/Slidesgo/Google homepages) in niche evidence, dead engines off, honest evidence counts.

## Specs

- **S1** (route: implement, task T1): web-search evidence must be relevance-filtered. Results whose title+content share no meaningful token with the query's niche terms must not enter evidence. Junk observed verbatim in job 764fc35d (market Gastronomia): `Plantillas para PowerPoint y Google Slides gratis | Slidesgo`, `Plantillas gratis | Canva`, `Google | https://www.google.com/`, `Inicia sesión: Cuentas de Google`, `Goofies | https://www.goofies.com.ar/`, `GOOFIES SHOP| Indumentaria masculina`. The adapter is shared with market_validation — the filter is additive (drops only non-overlapping results), and market_validation behavior must be preserved (PRESERVE tests).
- **S2** (route: implement, task T2): engines that return 0 results for real queries are disabled in SearXNG config (google, duckduckgo, qwant observed EMPTY in the engine-matrix probe) so the adapter stops retrying them; healthy engines (bing, brave, startpage, mojeek) stay enabled. Config backed up before change; container restarted; probe verifies.
- **S3** (route: verify, task T3): e2e re-run with market Gastronomia: evidence count may drop but junk URLs must be absent from findings; demand/commercial evidence still comes from real connectors (Trends, Gumroad) where available; honest degradation preserved.
- **S4** (route: verify, close, task T4): close the feature with evidence in Log.

## Tasks

- **T1 (S1, route: implement):** relevance filter in `TrailSearchAdapter` results (token overlap query↔title+body, reusing the research relevance vocabulary). Tests RED/GREEN + PRESERVE for market_validation. Commit: n/a (record in Log).
- **T2 (S2, route: implement):** SearXNG `settings.yml` — disable google/duckduckgo/qwant; backup + docker cp + restart; engine probe after. Commit: n/a (container config, not repo; record in Log).
- **T3 (S3, route: verify):** e2e re-run Gastronomia; verify no junk URLs in evidence/findings; record counts before/after. Commit: n/a (evidence in Log).
- **T4 (S4, route: verify, close):** close the feature. Commit: n/a.

## Log

- **L1 (user request, 2026-12-21):** «Si, es mi maximo prioridad mejorar lo maximo posible, necesito alcanzar el techo de calidad que le podamos sacar de forma gratuita» — after the research-pipeline-quality feature closed and a manual Gastronomia run (execution 764fc35d) showed junk evidence.
- **L2 (diagnosis, 2026-12-21):** engine-matrix probe with real research queries. google/duckduckgo/qwant: 0 results (rate-limited). bing: Q1 empty, Q2 junk ignoring site: operator. startpage/mojeek: generic definition pages (Economipedia). brave: relevant titles but broken URLs (`http:///go/v1/...`). All niche queries for one niche returned the identical Canva/Slidesgo/SlidesCarnival set → one engine serving cached generic results while others are rate-limited. Query style (long keyword-stuffed strings with quoted phrases) defeats the engines.
- **L3 (T1 done, 2026-12-21):** relevance filter in `TrailSearchAdapter._parse_search_response`. RED (3 tests failed: junk kept) → GREEN (22 adapter tests pass) → full suite 384 passed / 34 skipped / exit 0. Filter activates only when the query carries a quoted subject phrase; market_validation queries also quote the market, so the filter applies there too (additive, drops only zero-overlap results) — Risk: item 3 (shared adapter). Outside view deferred to the feature-close native review (item 3).