# research-sellability-history

Feed real demand/saturation signals into the sellability scoring (B2+B4 from the research-quality backlog) and add a read path for the scored candidate history (B8). B7 deferred as not feasible in this environment. Branch `feat/research-sellability-history` cut from `feat/repo-hygiene` HEAD `cbf70e4` (same deviation precedent as research-evidence-upgrade: the B work depends on pipeline commits that exist only here).

## Specs

- **S1** (scope, verbatim user decisions): "Buenas, vamos a seguir con las mejoras pendientes de research, busca el md correspondiente y primero recordame que mejoras teniamos para hacer" → user selected "Backlog B (sellability y demanda)" → user selected "Ambos slices (recomendado)": Slice 1 sellability with real demand/saturation, Slice 2 candidate-history read path, B7 deferred with measured reason.
- **S2** (B2 verbatim, `odd/tasks/research-quality.md`): "Independent demand signals: marketplace bestseller lists, Google Trends, search-volume data as evidence sources, not only SearXNG (search tells what is *said*, not what *sells*)." Current gap: Trends/Wikipedia connectors exist (`agent/app/services/research/connectors/trends.py`, `wikipedia.py`) but their numbers never reach `candidate_scoring`; evaluator only mentions them in rationale (`evaluator.py:219-226`).
- **S3** (B4 verbatim): "Competition/saturation metric: count and quality of similar existing products; high demand + low saturation is the buy signal." Current gap: Gumroad returns `marketplace_total` in `source_metadata` (`gumroad.py:159`) but `saturation()` (`candidate_scoring.py:167-197`) does not use it.
- **S4** (B8 verbatim): "Scored candidate history: store scored candidates across research runs (builds on `research_executions`) to compare and track trends; the deepen-research button already points this way." Current gap: table `research_candidates` (migration 004) + upsert (`store_research_candidates`) exist, but there is NO read/query path — no SELECT route returns candidates.
- **S5** (provenance honesty, binding for Slice 1): demand/competition components must carry honest provenance — real numbers only when observed; when the source is blocked/degraded (Trends 400, Wikipedia 404/403 in this sandbox) the component is marked degraded and contributes no fabricated value. Sellability formula shape stays; changes are additive and provenance-aware.
- **S6** (B7 deferral, measured): live multi-marketplace validation beyond Gumroad is NOT feasible in this environment — Etsy 403+captcha (measured 2026-12-20), Hotmart exposes no keyword search (measured 2026-12-20), Gumroad is the only reachable commercial connector. Title-stem cross-check (`candidate_scoring.py:253-262`) stays as-is; deferral documented, not implemented.

## Tasks

- **T1** (S2, S3, S5): Slice 1 — feed demand signals (Trends/Wikipedia numbers when real) and Gumroad `marketplace_total` into the sellability demand/competition components with honest provenance and graceful degradation. Route: gentle-ai-worker. Commit: pending.
- **T2** (S4): Slice 2 — candidate-history read path: repository getter over `research_candidates` + route returning scored candidates (per job and/or recent across jobs). Route: gentle-ai-worker. Commit: pending.
- **T3** (S6): Document B7 deferral with the measured reason in this file and in `odd/tasks/research-quality.md` backlog. Route: inline. Commit: pending.
- **T4**: Full verification — agent suite + backend suite green, differential check on scoring when formula inputs change; update both mds and Log. Route: inline. Commit: pending.

## Log

- **L1** (verbatim): "Buenas, vamos a seguir con las mejoras pendientes de research, busca el md correspondiente y primero recordame que mejoras teniamos para hacer". Reminder delivered from `odd/tasks/research-quality.md` "Estado para retomar".
- **L2**: User selected scope "Backlog B (sellability y demanda)". Exploration (gentle-ai-explore) found B3/B6 already implemented, B2/B4/B7/B8 partial or with gaps — real remaining work reduced to two slices.
- **L3**: User accepted "Ambos slices (recomendado)": Slice 1 B2+B4 into scoring with honest provenance; Slice 2 B8 read path; B7 deferred with measured reason (S6).