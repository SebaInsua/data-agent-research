# research-wave-7

Ola 7 de la auditoría de research: **residuals de la ola 6** — de evidencia-hechos a hechos
numéricos y targeting limpio. Seis tareas sobre los residuals R1–R5 del cierre de la ola 6 más la
verificación live final.

## Specs

- **S1** (R1, thread): «`thread_id` fijo por payload → PostgresSaver acumula estado entre rondas
  (evidencia 91→125→156; facts junk del crawl sin filtro de la ronda 1 reaparecen en cada ronda
  re-mezclada) — fix: hilo fresco por ejecución legacy». Evidencia: ronda 5 r2 con hilo compartido
  156 evidencias vs r2b con hilo fresco 63.
- **S2** (R2, junk hosts): «junk que pasa el filtro: `help.*`, `app-vlc/reports`, `mi-cuenta` —
  subdominios/apps fuera de la junk list». Evidencia: r2b con 3 de 8 facts en páginas de
  ayuda/app (app-vlc/reports, help.hotmart mi-cuenta, help.etsy Cómo-abrir).
- **S3** (R3, numéricos): «facts numéricos limitados a precios server-side (itch.io ✓
  `price: 2.0`; gumroad renderiza precio en JS → None)». Objetivo: rescatar precio/rating/ventas
  donde existan en JSON-LD, meta tags o metadata del conector, sin tocar el contrato merge
  solo-cuando-None.
- **S4** (R4, seeds): «ladder `hotmart.com <terms>` de SearXNG devuelve marketing/help pages
  (seeds junk off-domain)». Evidencia: ronda 2 crawl de hotmart.com/ (root) y /la; los productos
  reales viven en `/es/marketplace/productos/...`.
- **S5** (R5, 403): «Payhip `/marketplace` e `internal-pages.hotmart.com` → HTTP 403». Best-effort
  con User-Agent de navegador; si persiste, residual honesto.
- **S6** (cierre): 3 runs live con flags on (hilos frescos) + regresión completa `tests/` +
  residuals honestos + cierre.

## Tasks

- **T1** (S1): hilo fresco por ejecución legacy `/research/run`. Route: parent. Commit: —
- **T2** (S2): junk por subdominio/app + segmentos en español. Route: parent. Commit: **`b1819b8`**.
  `_JUNK_HOST_PREFIXES` (help., app., app-vlc., sso., club., accounts., support., internal-pages.,
  status., blog., careers., developers., docs., api.) + segmentos es (`mi-cuenta`, `ayuda`, `reports`,
  `perfil`, `settings`). PRESERVE: marketplace/products gumroad/etsy listing/itch.io siguen pasando.
  25 tests en test_wave6_product_facts; suite 522/2.
- **T3** (S3): facts numéricos: JSON-LD/meta price + metadata del conector gumroad. Route: parent. Commit: **`419881a`**.
  Probe live: gumroad renderiza `product:price:amount`/`currency` server-side en meta tags (79.0 USD en
  enigmavfx) + JSON-LD Product; el conector gumroad ya trae `commercial.price`/`product.rating_average`
  del data-page. Fix: `page_content.extract_meta_facts(html)` (regex meta tags, nunca raise) + cache por
  URL (`meta_facts_for`); backfill merge-only-when-None en `enrich_product_facts` (meta → conector →
  facts); PRESERVE: valor LLM gana, sin numéricos → sin facts, merge a bucket intacto. 50 tests en los
  dos archivos wave 6; suite 532/2.
- **T4** (S4): seeds de producto por patrón de path (hotmart `/marketplace/productos/`, etsy `/listing/`). Route: parent. Commit: **`90dc9b8`**.
  Ladder de 3 pasos: seed por patrón de path primero (los engines sin soporte de path en `site:`
  devuelven cero y la ladder cae al siguiente), luego `site:<domain>` amplio, luego dominio plano.
  4 tests pre-existentes actualizados (pinneaban la ladder vieja — contrato legítimamente cambiado por S4).
  25 tests en test_wave6_marketplace_connectors.
- **T5** (S5): User-Agent de navegador en fetches + best-effort 403. Route: parent. Commit: **`1e4c11f`**.
  Probe live: `internal-pages.hotmart.com` → 403 con Chrome/124 pero **200 (497 KB) con Firefox/126** (WAF con
  fingerprint de UA); `payhip.com/marketplace` → 403 con ambos (muro Cloudflare, residual honesto); help/app-vlc
  → 200 pero ya los filtra T2. Fix: `FALLBACK_USER_AGENT` + un retry con UA alternativo en 403 dentro de
  `fetch_page_text` (nunca raise; segundo fallo → None); PRESERVE: 404 no reintenta. El conector payhip ya
  mandaba UA. 23 tests en test_wave6_page_content; suite 538/2.
- **T6** (S6): live + regresión + cierre. Route: parent. Commit: **`2a25544`**.
  **Regresión completa: 762 passed / 35 skipped, exit 0** (job-32, 214.51s; 743 + 19 nuevos T1–T5).
  **Live 3 rondas** (job-30 agente con código ola 7 + job-31, 39m18s; payloads wave6-r{1,2,3} con hilos
  frescos por T1): `wave7-r{1,2,3}.json` en `docs/evaluations/wave5_live_3runs/`.
  - **r1**: 88 ev / **10 facts gumroad TODOS con precio** (79.0/54.0/24.99/2.99/24.0/5.99/14.99/4.9/10.0/9.99
    USD/EUR — backfill meta tags T3) / 5 cand (cap MAX_CANDIDATES) / scores [6.7,5.9,5.9,7.8] /
    **band {0.0, 10.0, 79.0} usd sample 30 provenance REAL** / observed rating 5.0 (9 reviews) extracted.
  - **r2**: 70 ev / 5 facts itch.io (1 con price 2.0 USD) / 0 cand / scores [5.9,5.5,5.2,0.0] / band {2.0} USD REAL.
  - **r3**: 70 ev / 8 facts itch.io (fadrio 2.0 EUR + rating 5.0/4) / 0 cand / scores [5.4,6.0,5.0,0.0] / band {2.0} EUR REAL.
  - **vs ola 6**: r1 181 ev (acumuladas) → 88 limpias; facts junk → 0 junk (T2: todo gumroad/itch producto);
    band r1 derived/parcial → **real sample 30**; r2/r3 band 0.0/derived → real 2.0.
  - **Falso positivo diagnosticado**: dump de evaluación con doble lookup (`band.get('price_band')` sobre el
    propio dict) — el band siempre estuvo; `provenance.measured.price_band: "real"` lo confirmó. No hay bug de código.
  - **Residuals honestos**: (a) `payhip.com/marketplace` 403 Cloudflare con ambos UAs (no hay ruta por UA);
    (b) itch.io free/pay-what-you-want sin price en meta/JSON-LD → price None (requiere render JS);
    (c) candidatos 0 en r2/r3 — eje del evaluador/generación de candidatos, no objetivo de la ola 7;
    (d) Reddit connector off por env vars.

Routing: todo parent (inline). Cada fix es chico-medio; T3 es el único que se acerca al peso de un
writer y necesita probes live del HTML de Gumroad que el parent ejecuta mejor en contexto.

## Log

- **L1** (user, verbatim): «Okey vamos con la ola 7 entonces» — autorización de la ola sobre los
  residuals R1–R5 reportados en el cierre de la ola 6 (commits bb7f47f/65c08c3/cb03874/da58383;
  regresión 743/35; live r1 16 facts gumroad, r2b 8 facts itch.io con price 2.0 server-side).
- **L2** (parent, cierre T6): live 3 rondas con código ola 7 — r1 88 ev/10 facts gumroad con precio/
  5 cand/band real sample 30; r2 70 ev/5 facts itch/band 2.0 USD; r3 70 ev/8 facts/band 2.0 EUR.
  Regresión 762/35. Residuals: payhip Cloudflare 403, itch free sin price meta, candidatos 0 en r2/r3
  (eje evaluador), Reddit env off. Falso positivo del band en el dump de evaluación (doble lookup, sin bug).

## Commits de la ola

| Task | Commit | Slice boundary |
|---|---|---|
| T1 | `ef2030c` | 28726/108 |
| T2 | `b1819b8` | 28823/109 |
| T3 | `419881a` | 29034/110 |
| T4 | `90dc9b8` | 29084/111 |
| T5 | `1e4c11f` | 29167/112 |
| docs T1–T5 | `b3cfcb4` | 29180/113 |
| T6 cierre | `2a25544` | 29205/114 |

Slice boundary registrado: la rama supera las ~400 líneas de slice desde ola 5-live (25579/99 →
29167/112); la forma de entrega se decide al publicar (rama completa vs PRs encadenados).