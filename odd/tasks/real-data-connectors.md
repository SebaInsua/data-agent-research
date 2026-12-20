# real-data-connectors

R1 of the product-direction v2 block (`odd/tasks/research-quality.md`). Turn the research evidence foundation from snippet scraping into real, structured data sources with honest degradation.

## Specs

- **S1** (user verbatim): "atacar el punto 1" — point 1 as presented: "Conectores de datos reales: Google Trends API (pytrends), y acceso estructurado/API a Gumroad/Hotmart/Etsy/Amazon bestsellers. Esto convierte ventas/resreñas/demanda de null en números reales."
- **S2** (context verbatim): "la idea es que data agent haga investigaciones sobre que productos digitales conviene crear y vender, luego pasarle la idea a otro agente ejecutor que lo realice y luego encargame de publicar y marketing".
- **S3** (environment findings, measured 2026-12-20): Google Trends via pytrends returns HTTP 400 (Google-side block; pytrends 4.9.2 also needs a urllib3 2.x compat shim for `method_whitelist`). Etsy search 403. Gumroad discover is client-rendered (Inertia, no server JSON). Wikipedia REST pageviews needs a descriptive User-Agent and a valid article title. Local SearXNG (8080/8081) works.
- **S4** (design constraint): connectors must degrade gracefully — a blocked/unreachable source emits a provenance-marked evidence note and never breaks the run. Real numbers only when actually observed; never invented.

## Tasks

- T1 | S1, S4 | connector-framework-trends | done | `connectors/base.py` (EvidenceProvider never raises; degraded provenance note) + `connectors/trends.py` (pytrends + `install_urllib3_retry_compat` shim method_whitelist→allowed_methods; degraded on ImportError/HTTP 400/empty). Commit `dd30254`.
- T2 | S1, S3, S4 | wikipedia-pageviews | done | `connectors/wikipedia.py`: REST pageviews, descriptive UA, title normalization; degraded on non-200/connection error. Commit `dd30254`.
- T3 | S1, S2 | page-enrichment | done | `connectors/page_enrichment.py`: full-page fetch on marketplace domains, `extract_commercial_info` over full text; nothing extra on failure/no data. Commit `dd30254`.
- T4 | S1, S2 | worker-wiring | done | Additive collection in `worker.py` gated behind `state["use_data_connectors"]` (default OFF, preserves exact-count worker tests); `_merge_enrichment` in-place for `enriched_page`; degraded notes kept visible; URL dedupe. `pytrends` in requirements.txt. 16 mocked tests RED→GREEN. Suite **244 passed / 34 skipped / 0 failed** (baseline 228). Commit `dd30254`.

## Log

- **L1**: Authorized 2026-12-20 (see research-quality.md L12). Environment probes measured before spec (S3). Writer must read until ## Log and report which S# it covered.
- **L2** (2026-12-20, writer mxv960by-c-ltqn): Implemented T1-T4, commit `dd30254` (8 files, 1163 insertions). Suite 244/34/0 (parent-verified). S coverage: S1-S4 all met. **Parent decision**: connector collection stays gated behind `use_data_connectors` default OFF — activating it requires graph/API wiring + updating the exact-count `test_research_worker.py`, and with sources currently blocked (Trends 400 / Wikipedia 404/403) a live run would only emit degraded notes. Activation is a deliberate follow-up once sources are reachable or the count tests are updated. Live validation with real numbers DEFERRED (environment egress filtered).