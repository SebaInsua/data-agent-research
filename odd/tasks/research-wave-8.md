# Research wave 8 — de hechos a decisión de venta

Cierre ola 7: residuals R1–R5 resueltos (762/35; live facts con precio + bands real). Wave 8 ataca el
cuello de botella del objetivo: **candidatos 0 en r2/r3** (la evidencia buena no se convierte en
producto vendible) + volumen de ventas + fit ES (hotmart) + Reddit.

## Specs

- **S1** (objetivo, verbatim): «El objetivo es investigar el mercado de productos digitales para poder
  vender, que tan cerca estamos de lograr el objetivo?» — respuesta medida: ~60–65%; capa de evidencia
  resuelta, faltan candidatos consistentes, volumen de ventas y fit ES verificado.
- **S2** (autorización, verbatim): «Como vos prefieras, quiero que a partir del estado actual propongas
  los proximos pasos para lograr el objetivo, estas autorizado» — propuesta y ejecución.

## Diagnóstico (exploration de apertura, 2026-12-26)

- `rank_candidates` → `build_candidates(evidence)` (`candidate_scoring.py:277`): **excluye todo item sin
  `commercial.marketplace`** (`:288`).
- Live wave 7: r1 = 52 connector con bucket `commercial` (gumroad) → 5 candidatos. r2/r3 = 32–35
  connector (itch.io) con facts (price 2.0, ratings) pero **0 commercial** → 0 candidatos.
- `MARKETPLACE_DOMAINS` (`commercial_extraction.py:13`) ya mapea itch.io, gumroad.com, hotmart.com,
  etsy.com, payhip.com — el host→marketplace está resuelto.
- `_commercial_of` (`candidate_scoring.py:122`): lee `source_metadata.commercial`.
- Consecuencia: los facts observados (ola 6/7) no alimentan la generación de candidatos. Ese es el eje.

## Tasks

- **T1** (S1): candidatos desde facts — `build_candidates` acepta items con `facts.price` numérico sin
  bucket commercial; marketplace por MARKETPLACE_DOMAINS desde host; price/currency/reviews/sales desde
  facts; dedup (marketplace, stem) y ranking intactos. TDD RED→GREEN + PRESERVE commercial. Route: parent.
  Commit: **`9d129d2`** — 9 tests RED (4 failed nuevos / 5 pinean gate+PRESERVE) → GREEN 9/9;
  suite research **547/2** (538+9). `Risk: item 3` (código compartido con rank_candidates/evaluator —
  verificado vía suite completa + 2 PRESERVE).
- **T2** (S1): `sales_count` hotmart — **12 rondas de probes live** (Firefox UA) cerraron el alcance:
  SearXNG no respeta `site:hotmart.com` (0 hits con path ni dominio); `/es/marketplace?searchTerm=` es
  shell JS (búsqueda client-side, params ignorados); páginas de producto sin JSON-LD Product ni precio
  meta; sweeps de 21 chunks JS sin REST de búsqueda. **Superficie estática hallada**: páginas de
categoría SSG — `__NEXT_DATA__` → `resultsData.requestData.results` (24 productos: title,
  slug, producerReferenceCode, rating, totalReviews; `offer` = código opaco; **precio y ventas no
  están en el payload estático** → None honestos, no fabricados); taxonomía de 18 categorías en
  `/es/marketplace/categorias` (slugs pt-BR, locale-agnósticos). Fix: conector nuevo
  `hotmart_categories.py` — keyword map términos→categorías (fallback 6 defaults determinísticos,
  cap 6 fetches), relevance filter con stem 6 chars (inflectores ES: «electricistas»→«electricidad»),
  evidencia `commercial` por producto (rating/reviews en facts y commercial bucket, url
  `www.hotmart.com/product/<slug>/<refcode>`), never-raise por categoría (degraded solo si todas
  fallan), UA Firefox/126 (WAF hotmart 403-a Chrome, ola 7 T5). Tests: `test_wave8_hotmart_categories.py`
  (10: parse, url, payload roto, rating/reviews ausentes, selección por keyword, defaults, relevance,
  error aislado, degraded total, wiring). RED→GREEN 10/10 (bug de paréntesis en `_relevant`: el join
  externo espaciaba caracteres del haystack); suite research **557/2** (+10). Route: parent.
  Commit: **`d119ea9`**.
  Residual honesto: `sales_count` y `price` de hotmart son client-side → quedan None; el conector
  aporta marketplace/rating/reviews (candidatos vía commercial bucket de T1).
- **T3** (S1): verificación hotmart ES end-to-end — **run live `wave8-r1`** (20m57s, 106 KB, payload
  electricistas/plomeros MX): status completed, 71 ev, **13 evidencia `commercial` de
  `connector:hotmart_categories`** (primera vez commercial en un run ES live; relevance funcionó —
  items de electricidad arriba, defaults culinaria/saude después), commercial bucket íntegro
  (marketplace Hotmart, rating observado, reviews_count). **Pero candidatos 0**: el gate
  `candidate_is_relevant` (ola 6 T3) matchea palabra completa — «electricistas» nunca matchea
  «electricidad» (misma inflexión que el conector T2 arregló con stem 6 chars). Fix: el gate acepta
  también prefix de 6 chars (`candidate_is_relevant`, código compartido con evaluator/report/
  executor_brief — un solo fix cubre los tres call sites). Tests: `test_wave8_relevance_gate.py` (6:
  2 RED inflexión + 4 PRESERVE/guard). GREEN 6/6; suite research **563/2** (+6).
  `Risk: item 3` (código compartido) → mitigado con suite research completa. Re-run de verificación:
  `wave8-r2` (19m56s, 127 KB): status completed, 79 ev, 13 commercial hotmart_categories, **4
candidatos** — 3 Hotmart electricidad (sellability 1.0: «manual completo de electricidad
domiciliaria», «mecanica electricidad electronica», «tecnico en reparacion de electrodomesticos»)
  + 1 itch.io («electroscape», 0.4). Gate fix verificado end-to-end: «electricistas» matcheó
  «electricidad». Residual honesto: precio None en todos (hotmart client-side, itch free) →
  price_band unavailable; el eje precio sigue débil hasta tener precio de hotmart. Route: parent.
  Commit: **`ea2e57f`** (gate) + dumps `wave8-r1/r2.json` en el commit de cierre T3.
- **T4** (S1): Reddit on — `REDDIT_CLIENT_ID`/`REDDIT_CLIENT_SECRET` (app gratis usuario) + smoke del
  connector. Route: **usuario** (env) + parent (smoke). Commit: —.
- **T5** (S1): regresión completa + 3 runs live + cierre docs. Route: parent. Commit: **PENDING**.
  - Regresión completa (job-37): **787 passed / 35 skipped, exit 0, 4m23s** (762 fin ola 7 + 25 ola 8:
    T1 9 + T2 10 + gate T3 6).
  - T4 (Reddit): **residual user-side** — «Max clients have been reached» con 0 apps creadas
    (restricción de cuenta nueva/karma de Reddit, no del proyecto; intentos: old.reddit.com/prefs/apps,
    cuenta más antigua). Connector cableado desde ola 3; solo falta el env cuando se pueda crear la app.
  - 3 rondas live T5 (job-38, 47m20s): payloads reconstruidos desde los dumps wave7 (plantillas
    notion / sin geo · hojas de calculo MX · meal prep España) → `wave8-t5-r{1,2,3}.json`, cooldown
    30s. Reddit off (T4 pospuesto). **Resultados: candidatos > 0 en las 3** (wave 7: 5/0/0 →
    wave 8: **21/4/2**):
    - r1 notion: 131 ev, 30 hm_cat, 21 candidatos con precio (gumroad 0.99–19 usd, sell 7.8),
      band **real** usd sample 30 {0.0, 10.0, 79.0}.
    - r2 electricistas MX: 106 ev, 30 hm_cat, 4 candidatos (3 hotmart electricidad sell 5.0 +
      1 itch), band **real** MXN 149 sample 1.
    - r3 meal prep ES: 101 ev, 30 hm_cat, 2 candidatos (payhip €8.99 + hotmart donas),
      band **derived** €8.99 sample 1.
    - `hotmart_categories` = 30 items en las 3 rondas (MAX_PRODUCTS cap); commercial 30/run.
    Residual honesto de ola 8: precio de hotmart client-side → candidatos hotmart sin precio;
    band r3 sample 1 (derived). Route: parent.

Routing: todo parent (inline). T1 es un fix acotado en `candidate_scoring.py`; T2–T3 necesitan probes/runs
live que el parent ejecuta mejor en contexto.

## Commits de la ola

| Task | Commit | Slice boundary |
|---|---|---|
| T1 | `1b239ee` (amend de `9d129d2`) | 29441/115 |
| T2 | `d119ea9` → amend `2d77aba` | 29972/116 |
| T3 gate inflexión | `ea2e57f` | 30043/117 |
| T3 docs + dumps live | `3e4d66e` | 30064/119 |
| T5 cierre (dumps + docs) | `e1abd15` | 29564/120 |

## Cierre

**Ola 8 CERRADA** — «de hechos a decisión de venta»: T1 candidatos desde facts (`1b239ee`),
T2 conector hotmart_categories (`2d77aba`), T3 verificación ES end-to-end + gate inflexión
(`ea2e57f`, `3e4d66e`), T4 residual user-side (Reddit app creation bloqueado por cuenta/IP),
T5 regresión 787/35 + 3 runs live con candidatos > 0 en los 3 mercados. Eje de la ola:
el sistema pasó de evidencia a decisión — 0 candidatos en 2 de 3 mercados (ola 7) → 21/4/2 (ola 8).
Residuals: precio hotmart client-side (None honesto), band r3 sample 1, Reddit off.

## Log

- **L1** (usuario, verbatim): «Como vos prefieras, quiero que a partir del estado actual propongas los
  proximos pasos para lograr el objetivo, estas autorizado» — sobre el diagnóstico de cierre de ola 7
  (commit `32ee173`; 762/35; live r1 10 facts con precio + band real sample 30; r2/r3 0 candidatos;
  residuals: payhip Cloudflare 403, itch free sin price meta, candidatos 0 eje evaluador, Reddit env off,
  rama 29205/114 sin entregar). Propuesta aceptada por el usuario («como vos prefieras»).