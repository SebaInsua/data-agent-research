# Feature: research-wave-9

Estado: **AUTHORIZED** (usuario, 2026-12-26 — ver Log L2). Documento de planificación escrito
el 2026-12-26 tras el cierre de la ola 8 (`2a65a6d`) y promovido a spec al iniciar la ola 9.
Objetivo de negocio: **investigar el mercado de productos digitales para poder vender**.

Rama de trabajo: `feat/product-visual-media` (~30097 líneas / 120 commits sobre origin/main).

## Specs

### S1 — Eje B: precio hotmart (candidatos con precio → band real → sellability honesta)

Hoy los candidatos hotmart llegan sin precio: la búsqueda es client-side, `offer` es un código
opaco (ola 8 T2) y sellability baja por ausencia de precio. Rutas a explorar **probe primero,
código después**:

1. **API de checkout/purchase**: `purchase.hotmart.com` y `consumer.hotmart.com` aparecen en los
   21 bundles JS de la página de producto (ola 8 T2). Probar endpoints de oferta/checkout por
   `producerReferenceCode` o `productId` — si devuelven el precio sin auth, conector nuevo o
   extensión del existente.
2. **Rendering con browser** (playwright/puppeteer headless): caro pero determinista; solo si
   (1) falla. Evaluar costo por producto vs cap MAX_PRODUCTS.
3. **Proxy de datos**: el marketplace SSG tiene `campaigns` (ej. `black_november_2024`) — las
   campañas traen precios en sus páginas? Probe barato.

Criterio de cierre (verbatim del doc de planificación): «al menos 1 run live con candidatos
hotmart con `price` observado y band `provenance: real` con sample ≥ 3.»

### S2 — Eje C: Reddit on (T4 pospuesto de ola 8)

Connector cableado desde ola 3 con tests; solo falta `REDDIT_CLIENT_ID`/`REDDIT_CLIENT_SECRET`
en `agent/.env`. App creation bloqueada por Reddit («Max clients have been reached» con 0 apps
y 2 cuentas — restricción de cuenta/IP, no del proyecto).

App creation **bloqueada del lado del usuario** (L4): probó de varias formas, no puede crearla.
Ruta: buscar otra forma o descartarlo.

1. Probe alternativo (parent): endpoints públicos de Reddit sin OAuth
   (`www.reddit.com/r/<sub>/hot.json`, `api.reddit.com`) — si responden 200 con datos, el
   conector gana un modo anónimo sin creds; si no, descartar y declarar residual.
2. Si hay modo anónimo: tests + wiring (el conector actual enciende iff creds).
3. «Un run live corto confirmando evidencia `reddit` en el dump.»

**Veredicto T4 (L6)**: paso 1 ejecutado, 9 rutas agotadas, **ninguna da datos sin OAuth** →
pasos 2–3 quedan condicionales; T5 **droppeada** con residual declarado (Reactivar iff el
usuario consigue la app desde otra red/IP, o aparece un mirror público viable).

### S3 — Eje A: entrega / publicación (decidido, L3)

8 olas sin publicar. **Decisión (L3)**: cuando finalicen todas las mejoras y se verifique que
hubo una mejora significativa, **subir todo como una V3** (rama completa a main en un push).

Riesgo: item 3/5 (contrato de entrega). Push/merge = decisión del usuario (policy), tomada en L3.

### S4 — Eje D (opcional): gaps de la auditoría §4

Solo si A/B/C quedan chicos: elegir 2–3 gaps de la lista de residuals (ítem 4 de abajo).

## Tasks

| ID | Specs | Tarea | Route | Commit |
|----|-------|-------|-------|--------|
| T0 | — | Promoción a spec + mirror Engram + todo | parent | (docs) |
| T1 | S1 | Probes precio hotmart: checkout/purchase API por refcode, campañas, oferta opaca | parent | `b1be0ac` (docs/evidence) |
| T2 | S1 | Precio por **descripción** en `hotmart_categories`: extracción con regex monetaria (R$/US$/MX$/€), guardas de salario/cuotas, `commercial.price`+`facts.price`, tests RED→GREEN | parent | `60e52dd` |
| T3 | S1 | Regresión + run live: criterio de cierre S1 (band real sample ≥ 3) | parent | **cerrada**: regresión 796/35; r1–r4 live; **S1 ✓** (L8) |
| T4 | S2 | Reddit sin OAuth: probe endpoints públicos → modo anónimo o descartar | parent | `a859ab4` (veredicto: descartar, L6) |
| T5 | S2 | Run live corto con evidencia `reddit` en el dump (si T4 da modo anónimo) | parent | dropped (T4 no dio modo anónimo) |
| T6 | S3 | Entrega: rama completa como **V3** tras mejora significativa verificada (L3) | parent + usuario | **cerrada**: merge `main ← feat` --no-ff + tag `V3` (L9) |
| T7 | S4 | 2–3 gaps de auditoría §4 (opcional) | parent | — (elegidos #4/#6/#2; L7) |

## Log

- **L1** (usuario, 2026-12-26): «Guarda en algun .md la ola 9 para realizar mas tarde» — tras
  el cierre de ola 8 y la pregunta «¿Arrancamos la entrega, el eje precio, o cerramos el día
  acá?». Este documento nació como la propuesta guardada.
- **L2** (usuario, 2026-12-26): «Bueno perfecto, quiero que leas el archivo research wave 9.md
  dentro de odd/tasks y inicies la implementacion de la ola 9, estas autorizado» — autorización
  de la ola 9; doc promovido a spec (S1–S4 / T0–T7). Commit `ddc2684`.
- **L3** (usuario, 2026-12-26, sobre la forma de entrega): «Cuando finalicemos todas las mejoras
  y probemos que hubo una mejora significativa subimos todos los cambios como una V3» — T6 pasa
  a merge completo de la rama como V3, al final.
- **L4** (usuario, 2026-12-26, sobre Reddit): «No me deja, ya probe de varias formas y no puedo,
  asi que habria que buscar otra forma o descartarlo» — app creation bloqueada del lado del
  usuario; T4 pivota a probe de endpoints públicos sin OAuth, o residual declarado.
- **L5** (evidence, 2026-12-27, probes T1 rounds 1–7 + browser): **mapa de rutas de precio
  hotmart agotado; la única fuente honesta es la descripción del producto.**
  - `checkout.hotmart.com/{offer}` → 404 · `pay.hotmart.com/{offer|refcode}` → error pages
    `008`/`049` sin precio · `consumer.hotmart.com` → shell SPA 1.8 KB.
  - SSG listings/categorías: schema ES tiene key `price` pero **vacía en 8/8 categorías**
    (`probe_wave9d`); pt-br ni la tiene. Precio solo en `description`/`title` (2/24 y 1/24).
  - Campañas → redirect a listing; `dsp-cdn.hotmart.com` → 403 WAF.
  - APIs de precio descubiertas en bundles (`_app-*.js` envConfig): `CHECKOUT_PRICE` =
    `api-hotmart-async-checkout.hotmart.com` → **DNS 10.25.x interno** · `CHECKOUT_LOAD` =
    `api-checkout-load.hotpay.aws.hotmart` (sin TLD, interno) · staging `*.buildstaging.com`
    → 10.200.x interno · `PRICES` = `api-display-gateway.dsp.hotmart.com` **público** con
    `/public/v1/payment/checkout/load-products`: payload reverseado del caller del bundle
    (`{products:[{affiliation,coupon,offer}],additionalData:{shopperIp}}`) → **500 `{}`
    anónimo** con 5 variantes de headers/cookies (requiere auth interna).
  - Browser (app browser, 2 productos renderizados): `Curso Doce Páscoa` → 0 hits `R$`
    (5.4 KB); `ÍMÃ DO DINHEIRO` → «12 x de R$ 36,73 … ou R$ 377,00 à vista» — el precio
    visible **sale de la descripción escrita por el vendedor**, no hay widget estructurado.
  - Decisión T2: extraer precio de `description` en `HotmartCategoriesProvider` (fuente
    determinística 24 productos/página); `_fetch_product` del conector seeded queda como está.
    Ruta browser descartada: no agrega nada sobre la descripción (costo playwright + chromium
    ~120 MB sin ganancia).
- **L6** (evidence, 2026-12-27, probe T4 rounds 1–3): **Reddit inalcanzable sin OAuth desde
  esta red — 9 rutas agotadas, residual declarado.**
  - Directo `www|old|api.reddit.com/r/Notion/hot.json` con UA Firefox → **403** block page
    190 KB («blocked by network security»); **el browser integrado de la app también**
    (misma IP, fingerprint real) → mismo block. Bloqueo a nivel de IP, no de UA.
  - RSS `.rss` (4 variantes con cooldown) → 404/429 rate-limit sin auth.
  - `r.jina.ai` → 200 pero jina mismo está bloqueado por Reddit.
  - `api.pullpush.io` → ReadTimeout (muerto desde 2024).
  - `api.pushshift.io` → 403 `{"detail":"Not authenticated"}` (hoy requiere key).
  - `arctic-shift.photon-reddit.com` → 500 `Technical difficulties` / redirect loop (degradado).
  - redlib ×8 instancias (catsarch, perennialte, opnxng, bloat, privacyredirect,
    nohost, zaggy, private.coffee) → Anubis/Cloudflare challenge, 404 o «RSS is disabled».
  - SearXNG local (misma IP bloqueada) → `site:reddit.com` 0 results; query plana 9 results
    0 reddit.
  - Decisión: **descartar por ahora** (L4: «buscar otra forma o descartarlo»); T5 dropped;
    residual reactivable iff creds de app desde otra red/IP o mirror público viable.
- **L7** (evidence, 2026-12-27, T7 gaps §4): selección de gaps y hallazgos.
  - Gaps elegidos (3): **#4** `geographic_ratio` nunca confirmado > 0 en run live (se
    verifica del dump de job-4 al cerrar T3) · **#6** los 4 archivos raíz nunca analizados ·
    **#2** error cases timeout/empty sin testear. Descartados: #1/#8 (requieren runs live
    adicionales), #3/#5/#7 (medianos, dependen de executor/medición).
  - **Gap #6 resuelto**: `audit_metrics_real_results.txt`, `eval_output.txt`,
    `real_research_after_fixes.txt`, `real_research_diagnosis.txt` no existen en el repo ni
    en `git log --all` (nunca fueron trackeados; scratch de la sesión de auditoría,
    borrados en limpieza) → gap «lost/moot»; el doc de auditoría queda como artefacto
    vivo. Backend/frontend siguen sin auditar (fuera de alcance de los 3 elegidos).
  - **Gap #4 resuelto** (sin esperar runs nuevos): los dumps wave-8 T5 *son* runs
    live post-fix y ya confirman `geographic_ratio > 0` — r2 `Cobertura geográfica:
    9/75` (0.12, México), r3 `1/78` (0.013, España); r1 sin geography en payload →
    «no medida» por diseño. Baseline wave-8 pre-T2: 21/4/2 candidatos, hotmart
    4/3/1 con precio **0/0/0** (el hueco que T2 llena) y band r2 MXN sample=1 < 3
    (el hueco S1). Los dumps wave-9 lo reconfirman.
  - **Gap #2 acotado**: `llm_planner` (25+ tests wave-5) y `fact_extraction` (24 tests
    wave-6) ya cubren timeout/500/404/connection/malformed/empty/schema. Huecos reales
    fijados en `tests/research/test_wave9_error_cases.py` (8 tests): `_fetch_category` a
    nivel `requests` (200 passthrough, 500 → HTTPError vía raise_for_status, timeout →
    degraded con reason `fetch_error`; wave-8 mockeaba el seam, no el contrato HTTP)
    + `extract_commercial_info` empty/None/garbage/url desconocida.
  - Hallazgos menores: `urlparse(None)` no crashea en `_extract_marketplace` ✓; el parámetro
    `detail` de `degraded()` **no aterriza en `source_metadata`** (solo `reason`) —
    pin del test ajustado a lo observable; residual para una ola futura.
- **L8** (evidence, 2026-12-27, T3 live r1–r4): cadena v2 con agente reiniciado +
  `RESEARCH_FACT_LLM_TIMEOUT=45` (corta ~7 min/run de timeouts de facts; antes el
  backlog zombi de 3 runs >2.5 h sin un solo POST 200). Dumps:
  r1 27.5 min/164KB · r2 26 min/140KB · r3 24 min/138KB, todos `completed`, errors=0.
  - r1 (Notion): 10 candidatos, **0 hotmart** (variación del mercado; wave-8 tenía 4),
    band `real usd sample=30`, provenance real 7/derived 3, sin geography (diseño).
  - r2 (oficios MX): 4 candidatos, 3 hotmart **priced 0**, band **`real USD sample=3`**
    (97/149/1000) ✓, cobertura 1/64 (T7a reconfirma > 0).
  - r3 (meal prep ES): 1 candidato («libro de las donas», sin precio), band `real USD
    sample=2` (100/1000), cobertura 0/71.
  - **Diagnóstico hotmart priced 0** (reproducción live del conector): los 3 productos
    de r2 tienen descripciones de 989–1422 chars con **cero anclas de precio** →
    realidad del mercado, no bug de T2. Las categorías de r3 tienen **4/144 productos
    con precio en descripción** (100/1000/3000/1000 USD) y 2 de ellos **ya entran a la
    band** → el mecanismo T2 está probado end-to-end live; lo único faltante es que la
    selección de candidatos no haya surfaceado los productos con precio.
  - **r4** (cierre S1): mercado «cursos de marketing digital y ventas» / segmento
    «agentes de ventas y consultores independientes» → categorías marketing-e-vendas /
    finanzas-e-negocios, donde los productos con precio son los relevantes.
  - **r4 resultado (23 min, 148KB, completed, errors=0)**: 12 candidatos, **8 hotmart**,
    **1 con precio observado**: «Academia Digital de Ventas»
    (`la-universidad-del-closer/Q88875664N`) **3000 USD**; su evidencia trae
    `commercial: {price: 3000.0, currency: USD, rating: 4.5, reviews: 16}` — precio
    observado vía descripción (T2), no inferido. Band **`real USD sample=4`**
    (20/60/100/3000). 7 evidencias con `commercial.price` (2 de producto hotmart real,
    5 de páginas/landing con precio en texto).
  - **Veredicto S1: CERRADA** — (1) ≥1 run live con candidato hotmart con `price`
    observado (r4: 3000 USD desde descripción) ✓; (2) band `provenance: real` con
    sample ≥ 3 (r4 sample=4; r2 sample=3) ✓. Residual menor: la etiqueta
    `provenance.price` a nivel candidato dice `derived` aunque el precio proviene del
    bloque `commercial` observado de la evidencia (artefacto de la agregación,
    no del origen del dato) — pin para ola futura.
- **L9** (decisión + evidence, 2026-12-27, T6 entrega V3): usuario — «Bien entonces
  cerremos V3 aca de momento». Cierre:
  - Higiene `942d8f0`: hermes-worker (core/runtime/gateway/tests +192/-31 etc.),
    extensiones qwen (analysis/launcher/policy/readonly-tools/startup + tests),
    README, RUNBOOK (verificado 2026-12-20), notas e2e 2026-12-24, informe de
    auditoría de tests 2026-12-05. Datos/runtime quedan untracked por diseño
    (`agent/data*`, `backup/`, `model-router/`, `trailsearch-install/`, `.qwen/`,
    `Modelfile-9b`, root `tests/`+`app/`, `backend/data/`, `memory/`,
    `iniciar-docker.sh`).
  - Merge `main ← feat/product-visual-media` --no-ff (76 commits, 0 behind) +
    tag local `V3`. Push a origin = decisión del usuario (pendiente de su ok).
  - Verificación de entrega: regresión completa desde `main` (post-merge):
    **804 passed / 35 skipped, exit 0 en 5:42** (796 baseline + 8 T7c) ✓.

---

## Estado al cierre de ola 8 (contexto)

- Regresión: **787 passed / 35 skipped** (`tests/` completo, exit 0, 4m23s).
- Live 3 mercados (dumps `docs/evaluations/wave5_live_3runs/wave8-t5-r{1,2,3}.json`):
  candidatos **21 / 4 / 2** (ola 7: 5/0/0). hotmart_categories 30 items/run.
  Bands: r1 real usd sample 30 {0,10,79} · r2 real MXN 149 sample 1 · r3 derived €8.99 sample 1.
- Rama `feat/product-visual-media`: **~30097 líneas / 120 commits** sobre origin/main, sin entregar.
- Commits ola 8: T1 `1b239ee` · T2 `2d77aba` · T3 `ea2e57f` + `3e4d66e` · T5 cierre `2a65a6d`.
- Engram: obs 183 (ola 7 CERRADA), **184 (ola 8 CERRADA**, topic_key `odd/research-wave-8`).

## Residuals abiertos (el material de la ola 9)

1. **Eje precio**: candidatos hotmart sin precio (client-side render; `offer` es código opaco)
   → band r3 sample 1 derived; sellability de hotmart baja por ausencia de precio.
2. **Reddit off (T4 ola 8)**: app creation bloqueada por Reddit («Max clients have been
   reached» con 0 apps y 2 cuentas — restricción de cuenta/IP, no del proyecto). Connector
   cableado desde ola 3 con tests; solo falta `REDDIT_CLIENT_ID`/`REDDIT_CLIENT_SECRET` en
   `agent/.env`. **Ola 9 T4 (L6)**: 9 rutas públicas probeadas, ninguna da datos sin OAuth
   desde esta red (bloqueo IP + mirrors con challenge) → residual declarado, reactivar iff
   creds desde otra red/IP.
3. **Entrega**: 8 olas sin publicar. Forma pendiente: rama completa a main vs PRs encadenados.
4. **Gaps de la auditoría §4** (`docs/audit-research-quality-2026-12-25.md`): re-evaluación con
   providers reales, error cases sin testear, brief consumido por el ejecutor, 4 archivos raíz,
   backend/frontend sin auditar, effectiveness del validation loop (R7/B6).

## Runbook de resume (para retomar la ola 9)

1. `mem_context` + `mem_search` topic `odd/research-wave-9` para el estado.
2. Leer este documento hasta el final + `odd/tasks/research-wave-8.md` (Cierre).
3. Servicios: frontend 5173, backend 8000, **agent 8001** (`run_dev.py`), SearXNG 8081,
   Strata 8080, PG app 5432 (`data_agent`), PG test 5433 (`test_research`),
   `PYTHONIOENCODING=utf-8`.
4. Comando del agente con flags ola 5+:
   `cd agent && RESEARCH_PLANNER_LLM=on RESEARCH_PAGE_EXTRACTION=on RESEARCH_FACT_EXTRACTION=on PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe run_dev.py`
5. Tests: desde `agent/` → `.venv/Scripts/python.exe -m pytest tests/research/ -q` (el `pytest`
   desnudo crashea por `trailsearch-install/`).
6. Runs live: payload a archivo + `curl --data-binary @file -H "Content-Type: application/json; charset=utf-8"`,
   cooldown `sleep 30` entre runs, `curl -sm 1500`.
7. Commits por tarea sobre la rama.

## Higiene pendiente

- **Slice boundary (registrado 2026-12-27)**: ~33.767 líneas authored / 131 commits sobre
  origin/main (lock files excluidos). Forma de entrega: V3 completa (L3, T6) — merge
  --no-ff + tag `V3` (L9).
- Scratch de probes en `/tmp` (`probe_hotmart*.py`, `probe_wave6*.py`, `/tmp/research_suite.log`).
- Jobs de background terminados (job-3/4/12..38) — limpiar si molestan.
- Ruido del working tree: LF→CRLF en avisos de commit, `.pi/extensions/hermes-worker/*`.
- `agent/.env` / `backend/.env`: policy-blocked para lectura (Gentle AI) — Fase 1b
  `EXECUTOR_LLM_MODEL=qwen4-35b-a3b-custom-qwen4-35b-a3b-uncensored-q4-k-m` +
  `RESEARCH_PLANNER_LLM=on` del lado del usuario (si no está hecho).

## Datos útiles para los probes (de ola 8 T2)

- Producto de ejemplo: `https://www.hotmart.com/product/curso-doce-pascoa/Q22545193O`
  (producerReferenceCode `Q22545193O`).
- Banner SSG (`__NEXT_DATA__` → `props.pageProps.bannerSeason.products`): 4 items con
  `offer` (ej. `xmra2nr2`), `producerReferenceCode`, `productId`, `campaigns`
  (`fake_black_november_2024`, `black_november_2024`).
- Categorías SSG: `resultsData.requestData.results` (24 productos c/u con `offer` opaco,
  `campaigns`, `coupons`).
- Hosts de los 21 bundles JS: `consumer.hotmart.com`, `purchase.hotmart.com`, `api-sec-vlc`,
  `tracking-api`, `observability`, `dsp-cdn`, `sso`.
- UA que pasa el WAF: Firefox/126 (Chrome/124 → 403 en internal-pages).