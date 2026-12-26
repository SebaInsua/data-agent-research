# research-wave-6

Ola 6 de la auditoría de research: **salto cualitativo** — de evidencia-cobertura a evidencia-hechos.
Dos piezas autorizadas: (a) **6b** — scraping profundo con extracción estructurada por LLM local
(trafilatura full-text + Qwen4-35B en Strata) y crawl de páginas de producto; (b) **ampliación de
marketplaces** — Hotmart y Etsy (URL-seeded, esquivando los dead ends documentados) + discovery
fácil (Payhip, itch.io).

## Specs

- **S1** (user, verbatim): «Hay alguna forma de mejorar drasticamente el research? Scrapping etc»
  y tras la propuesta: «Queda claro vamos con eso» — aprueba 6b: (1) extracción de texto real
  (trafilatura/readability) en vez de regex sobre HTML strippado; (2) el Qwen4-35B local lee el
  texto de las páginas y devuelve hechos estructurados (precio, moneda, rating, reviews, ventas,
  pain-points, reclamos) como campos de primera clase de la evidencia; (3) crawl de páginas de
  producto de marketplaces (Gumroad hoy guarda el hit de búsqueda con `sales_count: null`).
- **S2** (user, verbatim): «tambien se podria agregar otros sitios como hotmart o etsy y hacer
  scraping ?» — approved with the seeded design: **Hotmart** no tiene búsqueda por keyword (dead
  end documentado B7) pero sus páginas de producto son públicas → URL-seeded vía SearXNG
  (`site:hotmart.com`); **Etsy** bloquea búsqueda directa (403+captcha) → seed `site:etsy.com`
  best-effort (hits parciales esperados, no cobertura); **Payhip** y **itch.io** como discovery
  search-based. Todos alimentan el mismo crawler de páginas de producto + extracción compartida.

## Diseño (decisiones del parent)

- **Capa compartida**: `page_content.py` (fetch + texto limpio vía trafilatura, cap de longitud,
  requests fallback) y `fact_extraction.py` (prompt a Strata → JSON de hechos, validación estricta,
  `None` ante cualquier fallo = mismo patrón sagrado que `llm_planner`).
- **Hechos en la evidencia**: campo nuevo `facts` (dict) en el evidence item + merge en
  `source_metadata`; el evaluator los consume (`has_sales_data` también desde `facts.sales_count`,
  price band y rating en el brief).
- **Flags opt-in** (convención `_env_flag`): `RESEARCH_PAGE_EXTRACTION=on` (trafilatura fetch+texto)
  y `RESEARCH_FACT_EXTRACTION=on` (llamada LLM por página). Defaults off → regresión verde sin Strata.
- **Marketplaces**: `MARKETPLACE_DOMAINS` crece (hotmart.com, payhip.com,itch.io, etsy.com);
  conectores nuevos: HotmartSeeder, PayhipConnector, ItchioConnector, EtsySeeder (best-effort).
- **Gate de relevancia** título↔mercado para candidatos (heurística local first-pass: tokens del
  market vs title_stem; LLM solo si hay empate) — ataca el ruido «VFX Blueprint en mercado Notion».
- **Dependencia nueva**: `trafilatura` en `requirements.txt`.

## Tasks

- **T1** (S1): `page_content.py` — fetch + texto limpio (trafilatura, fallback requests+regex),
  cap de caracteres, timeout, cache por URL dentro del run. Tests con HTML fixture. Route: writer G (`my3v8627-d-cuzo`). Commit: **e71c6a8** (15 tests; cache module-level `_RUN_CACHE` clave url+timeout, solo éxitos; fallback bs4 tag-strip).
- **T2** (S1): `fact_extraction.py` — cliente Strata (patrón `_make_client` de llm_planner),
  prompt acotado (texto de página → JSON `{price, currency, rating, reviews_count, sales_count,
  title, pain_points[], claims[]}`), validación estricta (tipos, rangos, strings ≤ cap), `None`
  sagrado ante HTTP/JSON/schema/timeout. Flag `RESEARCH_FACT_EXTRACTION`. Tests MockTransport. Route: writer G (`my3v8627-d-cuzo`). Commit: **e71c6a8** (50 tests; reuso `_parse_json` de llm_planner; price/rating aceptan int normalizado, bool rechazado; lista>10 o item>300 → None entero).
- **T3** (S1,S2): crawl de páginas de producto — para URLs de marketplace en evidencia/candidatos
  (Gumroad primero) bajar la página, extraer facts, adjuntar a la evidencia; gate de relevancia
  título↔mercado en candidatos. Wiring worker/aggregator. PRESERVE de `use_data_connectors` off. Route: parent (tras G). Commit: **d478291** (15 tests; suite 503/2). Registro de los 4 conectores en `_connector_providers()`; `product_facts.py` nuevo (crawl cap 10, dedup, merge solo-cuando-None, sagrado nunca-raise, ambos flags on); gate de relevancia en evaluator para market_validation (reusa `relevance_terms`/`candidate_is_relevant` existentes — el filtro era niche-path only; terms vacíos preservan todo).
- **T4** (S2): conectores de marketplace — HotmartSeeder (`site:hotmart.com` vía SearXNG → URLs →
  fetch página), EtsySeeder (`site:etsy.com` best-effort), PayhipConnector + ItchioConnector
  (discovery search-based); `MARKETPLACE_DOMAINS` ampliado. Tests con HTML/mock transport. Route: writer H (`my3v86ng-e-tuhi`). Commit: **0b9df22** (22 tests; suite 488/2). Probes live: Payhip /discover 403 → URL-seeded; Etsy `site:` junk → seeds-only; Hotmart 8 seeds reales; itch.io search scrapeable (162 game_cell, precios reales; bugs de probe live: rotación de atributos + entidades HTML, fijados con tests). Query ladder site: → dominio plano. Sin env flags (clases plain instanciables).
- **T5** (S1): consumo — evaluator (`has_sales_data` desde facts), scoring, executor brief (price
  band, rating, ventas reales). PRESERVE del scoring actual. Route: parent (tras G+H). Commit: **0ed4cdf** (8 tests; suite 511/2). `_observed_sales_count` en evaluator (facts primero, bucket comercial después; bool/negativo rechazados); `_observed_facts` en brief (rating/reviews/sales máx observados, provenance extracted/unavailable); price band absorbe facts prices como medidos. Fixture `FIXED_EVIDENCE` re-apuntado con `facts.sales_count` (scores clavados: el scoring no lee facts).
- **T6** (S3): verificación live (3 runs con extracción on) + regresión completa + cierre. Route: parent.
  Commits: **bb7f47f**, **65c08c3**, **cb03874**. Depuración live en 5 rondas + run de verificación:
  (a) `bb7f47f` — timeout extracción 60→120 s (ReadTimeout en 3060 con prompt de 8000 chars) + filtro
  junk-path (`_JUNK_PATH_SEGMENTS` + `_is_product_url`) + gate de targeting: solo evidencia
  commercial/connector es candidata a producto (el cap de 10 crawls no se gasta en logins/homepages);
  (b) `65c08c3` — el gate acepta `evidence_type == "connector"` (el worker taguea los items de conector
  así) y `source` `gumroad:discover` sin prefijo `connector:`;
  (c) `cb03874` — **campo `facts` en `ResearchEvidence`**: `response_model=ResearchResponse` strippeaba
  los facts en el borde HTTP aunque el worker los adjuntara (diagnóstico: 4 rondas live con 0 facts en
  el JSON mientras un enrich in-process adjuntaba 10; test RED→GREEN).
  Live ronda 5: **r1** 181 ev / **16 facts gumroad** (titles/claims/pains) / 14 candidatos / score 8.4 /
  price_band real 10.0; **r2b** (hilo fresco) 63 ev / **8 facts itch.io** con producto real y
  `price: 2.0` server-side / candidatos 0. Regresión completa: 735/35 pre-cb03874 → **743/35 post**
  (job-29, exit 0, 279.85 s; +8 tests de los fixes T6).
  **Residuals (ola 7)**: (R1) `thread_id` fijo por payload → PostgresSaver acumula estado entre rondas
  (evidencia 91→125→156; facts junk del crawl sin filtro de la ronda 1 reaparecen en cada ronda
  re-mezclada) — fix: hilo fresco por ejecución legacy; (R2) junk que pasa el filtro: `help.*`,
  `app-vlc/reports`, `mi-cuenta` — subdominios/apps no cubiertos por la junk list; (R3) facts numéricos
  limitados a precios server-side (itch.io ✓; gumroad renderiza precio en JS → None); (R4) ladder
  `hotmart.com <terms>` de SearXNG devuelve marketing/help pages (seeds junk off-domain); (R5)
  Payhip `/marketplace` e `internal-pages.hotmart.com` → HTTP 403.

## Commits de la ola

| Slice | Commit | Líneas authored vs origin/main |
|---|---|---|
| T1+T2 (writer G) | e71c6a8 | 26660 (100 commits) |
| T4 (writer H) | 0b9df22 | 27791 (101 commits) |
| T3 (parent) | d478291 | 28211 (102 commits) |
| T5 (parent) | 0ed4cdf | 28427 (103 commits) |
| T6 fix timeout+junk (parent) | bb7f47f | 28517 (104 commits) |
| T6 fix gate connector (parent) | 65c08c3 | 28531 (105 commits) |
| T6 fix schema facts (parent) | cb03874 | 28561 (106 commits) |

## Log

- **L1** (user, verbatim): «Hay alguna forma de mejorar drasticamente el research? Scrapping etc»
  → propuesta rankeada de 8 apalancamientos → usuario: «Queda claro vamos con eso, tambien se podria
  agregar otros sitios como hotmart o etsy y hacer scraping ?». Contexto de partida: ola 5 cerrada
  (625 passed / 35 skipped; live 3-run analysis en `docs/evaluations/WAVE5_LIVE_3RUNS_2026-12-26.md`:
  planner LLM OK en 3 mercados; vendabilidad 0.0 en r2/r3 por `gumroad_no_products`; 21 candidatos
  ruidosos en r1; geo 0/36; SearXNG con 3-4 engines sanos; Reddit connector apagado por falta de
  env vars; enrichment = 8 URLs + regex).
- **L2** (evidence, T6 live): rondas 1–4 con 0 facts en el reporte → cadena auditada por referencia
  (worker enrich → aggregator → report pasan los mismos dicts) → `response_model` strippea (cb03874).
  Ronda 5 con facts pero junk en r2/r3 → run de verificación con `thread_id` fresco (`wave6-r2b`):
  63 ev, 8 facts limpios (itch.io reales) → acumulación del checkpointer confirmada (R1).