# gumroad-data-page (Fase 1 del action plan v3)

Fase 1 del plan de acción v3 aceptado (research-quality.md, sección "Action plan v3" + L13): conector Gumroad que extrae datos REALES de productos digitales desde el JSON inlineado `data-page`, con degradación elegante y búsqueda por keyword.

## Specs

- **S1**: Parsear el JSON inlineado `data-page` (atributo HTML-escapado de `<div id="app">`, framework Inertia) de `https://gumroad.com/discover?query=<kw>`. Extraer de `props.search_results.products[]` los campos REALES: `name`, `price_cents`, `currency_code`, `ratings.count`, `ratings.average`, `seller.name`, `seller.is_verified`, `native_type`, `url`/`permalink`; y `props.search_results.total` como señal de competencia/saturación. Solo números realmente observados; nada fabricado.
- **S2**: Degradación elegante según el contrato de `connectors/base.py` (`EvidenceProvider.collect` nunca lanza): cualquier fallo (red, no-200, `data-page` ausente, JSON inválido, `search_results` vacío) → una nota degradada con procedencia (`data_mode="degraded"`, `is_synthetic=false`), nunca propagar la excepción al run.
- **S3**: Búsqueda por keyword: el query se deriva de `target_segment` (fallback: `market`). `area` es una categoría de research (demand/competitors/problems), no un keyword, así que nunca se usa como query. Un producto → una evidencia con precio real (price_cents/100), currency, rating count/average, seller, competition total; `source_type="gumroad"`, `evidence_type="connector"`, `data_mode` real (no degradado) cuando hay datos.
- **S4**: Integración aditiva en el worker: exportar `GumroadProvider` en `connectors/__init__.py` y agregarlo a `_connector_providers()` en `worker.py`; la collection sigue gateada tras `use_data_connectors` (default OFF, sin cambios de comportamiento existente). Evidencia alineada con la shape `ResearchEvidence`.

## Schema real medido (2026-12-20, probe en vivo)

`GET https://gumroad.com/discover?query=<kw>` → 200, `<div id="app" data-page="...">` (HTML-escapado) → JSON:
- `props.search_results.total` (int) — count de productos que matchean el query.
- `props.search_results.products[]` — cada uno: `id`, `permalink`, `name`, `seller{id,name,is_verified}`, `ratings{count,average}`, `native_type` ("digital"), `quantity_remaining`, `is_sales_limited`, `price_cents` (int, centavos), `currency_code`, `url`.
- Top-level: `component`, `props`, `url`, `version`, `encryptHistory`, `clearHistory`, `deferredProps`.

## Tasks

- T1 | S1, S2 | gumroad-connector | done | Commit `44a2aa3`. `GumroadProvider` (183 líneas): `_fetch_html` (seam mockeable), `_parse_data_page` (regex data-page + html.unescape + json.loads), `_to_evidence` por producto (price_cents/100, currency, ratings, seller, marketplace_total), `degraded()` en cualquier fallo.
- T2 | S1, S2, S3 | tests | done | 10 tests mockeando `_fetch_html` (RED `ModuleNotFoundError` → GREEN 10 passed). Cubre: datos reales, rating con reviews, múltiples productos, skip sin nombre, degraded en red/data-page-ausente/JSON-inválido/productos-vacíos, no-query→[], query prefiere target_segment. Suite 254/34/0.
- T3 | S4 | wiring | done | `GumroadProvider` exportado en `__init__.py` + agregado a `_connector_providers()`. Gate `use_data_connectors` intacto (default OFF). Suite 254/34/0. Commit `44a2aa3`.

## Log

- **L1**: Autorizado 2026-12-20 (research-quality.md L13, verbatim: "estas autorizado para implementar la fase 1"). Schema real medido por probe en vivo antes de spec. Worker/parent lee hasta ## Log y reporta qué S# cubrió.
- **L2** (2026-12-20): Implementada T1-T3, commit `44a2aa3` (4 archivos, 377 insertions). Suite agent **254/34/0** (baseline 244 + 10). **Validación EN VIVO exitosa** (Gumroad alcanzable a diferencia de Trends/Wikipedia/Etsy): `collect('demand', target_segment='reposteria')` → 4 productos Gumroad reales con price (39.0/97.0/15.0 USD), ratings (0.0/0, 5.0/1), sellers, `marketplace_total=4`, `data_mode=None`. S coverage: **S1-S4 todos cumplidos**. Deviation menor: `build_query` no usa `area` (es categoría de research, no keyword) — spec S3 corregida en el mismo commit.