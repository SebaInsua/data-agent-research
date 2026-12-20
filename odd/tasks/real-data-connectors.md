# real-data-connectors

R1 of the product-direction v2 block (`odd/tasks/research-quality.md`). Turn the research evidence foundation from snippet scraping into real, structured data sources with honest degradation.

## Specs

- **S1** (user verbatim): "atacar el punto 1" — point 1 as presented: "Conectores de datos reales: Google Trends API (pytrends), y acceso estructurado/API a Gumroad/Hotmart/Etsy/Amazon bestsellers. Esto convierte ventas/resreñas/demanda de null en números reales."
- **S2** (context verbatim): "la idea es que data agent haga investigaciones sobre que productos digitales conviene crear y vender, luego pasarle la idea a otro agente ejecutor que lo realice y luego encargame de publicar y marketing".
- **S3** (environment findings, measured 2026-12-20): Google Trends via pytrends returns HTTP 400 (Google-side block; pytrends 4.9.2 also needs a urllib3 2.x compat shim for `method_whitelist`). Etsy search 403. Gumroad discover is client-rendered (Inertia, no server JSON). Wikipedia REST pageviews needs a descriptive User-Agent and a valid article title. Local SearXNG (8080/8081) works.
- **S4** (design constraint): connectors must degrade gracefully — a blocked/unreachable source emits a provenance-marked evidence note and never breaks the run. Real numbers only when actually observed; never invented.

## Tasks

- T1 | S1, S4 | connector-framework-trends | pending | `agent/app/services/research/connectors/` package: provider interface + `TrendsProvider` (pytrends with urllib3 `method_whitelist`→`allowed_methods` shim; on failure emit degraded evidence with provenance, never raise into the run).
- T2 | S1, S3, S4 | wikipedia-pageviews | pending | `WikipediaPageviewsProvider`: monthly pageviews per article as a demand-trend proxy (real numbers), descriptive UA, title normalization; degraded note on failure.
- T3 | S1, S2 | page-enrichment | pending | `PageEnrichmentProvider`: for marketplace-domain evidence URLs, fetch the actual page and run `extract_commercial_info` over the FULL content (not the snippet) to fill price/sales/reviews; marketplace product pages are typically server-rendered.
- T4 | S1, S2 | worker-wiring | pending | Wire providers into the research worker's evidence collection (additive: connector evidence merges with search evidence, tagged `evidence_type`/`source_type` + provenance); tests deterministic with mocked HTTP; agent suite green.

## Log

- **L1**: Authorized 2026-12-20 (see research-quality.md L12). Environment probes measured before spec (S3). Writer must read until ## Log and report which S# it covered.