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

1. Crear la app: probar `old.reddit.com/prefs/apps`, otra IP (tethering), o cuenta más vieja.
   Tipo **script**, redirect `http://localhost:8080`. **(lado del usuario)**
2. `agent/.env`: `REDDIT_CLIENT_ID=...` + `REDDIT_CLIENT_SECRET=...` (sensitive path — lo edita
   el usuario; verificar por el log del agente, no leyendo el .env).
3. Restart del agente + smoke: «el log NO debe imprimir «Reddit connector skipped»».
4. «Un run live corto confirmando evidencia `reddit` en el dump.»

### S3 — Eje A: entrega / publicación (decisión del usuario)

8 olas sin publicar. Forma pendiente:

- Opción 1: merge de la rama completa a main (1 commit de merge, historia de 120 commits).
- Opción 2: PRs encadenados por ola (olas 1–8 como slices revisables) — skill
  `gentle-ai-chained-pr`.

Riesgo: item 3/5 (contrato de entrega). Push/PR/merge = decisión del usuario (policy).

### S4 — Eje D (opcional): gaps de la auditoría §4

Solo si A/B/C quedan chicos: elegir 2–3 gaps de la lista de residuals (ítem 4 de abajo).

## Tasks

| ID | Specs | Tarea | Route | Commit |
|----|-------|-------|-------|--------|
| T0 | — | Promoción a spec + mirror Engram + todo | parent | (docs) |
| T1 | S1 | Probes precio hotmart: checkout/purchase API por refcode, campañas, oferta opaca | parent | — |
| T2 | S1 | Conector/extensión de precio según T1 (+ browser solo si 1–3 fallan) + tests RED→GREEN | parent | — |
| T3 | S1 | Regresión + run live: criterio de cierre S1 (band real sample ≥ 3) | parent | — |
| T4 | S2 | Reddit: app (usuario) + `.env` + restart agente + smoke por log | usuario + parent | — |
| T5 | S2 | Run live corto con evidencia `reddit` en el dump | parent | — |
| T6 | S3 | Entrega según forma decidida (merge o PRs encadenados) | decisión usuario + parent | — |
| T7 | S4 | 2–3 gaps de auditoría §4 (opcional) | parent | — |

## Log

- **L1** (usuario, 2026-12-26): «Guarda en algun .md la ola 9 para realizar mas tarde» — tras
  el cierre de ola 8 y la pregunta «¿Arrancamos la entrega, el eje precio, o cerramos el día
  acá?». Este documento nació como la propuesta guardada.
- **L2** (usuario, 2026-12-26): «Bueno perfecto, quiero que leas el archivo research wave 9.md
  dentro de odd/tasks y inicies la implementacion de la ola 9, estas autorizado» — autorización
  de la ola 9; doc promovido a spec (S1–S4 / T0–T7).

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
   `agent/.env`.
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