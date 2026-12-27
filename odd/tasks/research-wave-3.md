# research-wave-3

**Estado: CERRADO** (2026-12-26). Suite `tests/research/`: **358 passed / 2 skipped** (295 baseline + 40 wave-3 D + 23 wave-3 E). Regresión completa `tests/`: **596 passed / 35 skipped, exit 0** (job-10, 119.74s).

Ola 3 de la auditoría de research (`docs/audit-research-quality-2026-12-25.md`): fuentes y extracción — D7 (conectores), D8 (enrichment), D9 (commercial_extraction multi-idioma), D10 (cap de evidencia).

## Specs

- **S1** (D7, verbatim del reporte): «**Trends recibe la geografía y manda `geo=""`** (`trends.py:101`) → interés worldwide, no local. HN: 5 hits, 2 queries, sin filtro de recencia (soporta `numericFilters=created_at_i>` gratis); español → 0 hits frecuentes. Reddit: existe y es gratis (100 req/min) pero **apagado por default** (creds opt-in). Wikipedia pageviews: 2 títulos, stopwords-stripped, proxy débil, 404 frecuentes. **Fix gratuito**: pasar geo ISO-3166 a Trends; subir límites + recencia en HN; documentar/encender Reddit; ampliar Wikipedia.»
- **S2** (D8, verbatim del reporte): «Solo 17 dominios marketplace califica (`page_enrichment.py:53`), ≤8 URLs, requests+bs4 sin JS, solo emite si hay campos numéricos. **Fix gratuito**: extender full-text extraction a los top-N de evidencia no-marketplace por score.»
- **S3** (D9, verbatim del reporte): «Patrones de ventas/resñas EN/ES únicamente (`commercial_extraction.py:41-44`); sin catalán/italiano/portugués/francés, faltan TLDs .es/.it/.ca → los items contaminados tampoco aportan data comercial. **Fix gratuito**: regex adicionales + dominios.»
- **S4** (D10, verbatim del reporte): «Evidence ilimitado (max 10/query pero sin truncación posterior) → ruido en report y candidates para mercados amplios. **Fix gratuito**: cap determinista por área antes de scoring (por search_score/confidence).»
- **S5** (user, verbatim): «Empeza con la ola 3»

## Tasks

- **T1** (S1): Trends — mapa determinista geography→ISO-3166 alpha-2 y `geo` real en la llamada. Route: gentle-ai-worker D (`my3pprrd-9-gzgl`). Commit: **692b30f**. Risk: none.
- **T2** (S1): HN — subir límites y `numericFilters=created_at_i>` (recencia ~1 año). Route: gentle-ai-worker D. Commit: **692b30f**. Risk: none.
- **T3** (S1): Reddit — encender por default cuando hay creds (env opt-in), skip con warning explícito sin creds, docstring/documentación. Route: gentle-ai-worker D. Commit: **692b30f**. Risk: item 5 (default-on cambia comportamiento live con creds; env-driven, nada hardcodeado).
- **T4** (S1): Wikipedia — ampliar títulos (determinista desde términos del market) y tolerar 404. Route: gentle-ai-worker D. Commit: **692b30f**. Risk: none.
- **T5** (S2): enrichment — extender full-text extraction a top-N de evidencia no-marketplace por score. Route: gentle-ai-worker E (`my3pps6h-a-h73c` → continuación `my3qeo77-b-wfi4`, escalación de superficies aprobada). Commit: **f14b66c**. Risk: none.
- **T6** (S3): commercial_extraction — regex CA/IT/PT/FR + TLDs .es/.it/.ca. Route: gentle-ai-worker E. Commit: **f14b66c**. Risk: none.
- **T7** (S4): cap determinista por área antes de scoring (constante documentada, ranking confidence/search_score, dedup por url key). Route: gentle-ai-worker E. Commit: **f14b66c**. Risk: none.
- **T8**: regresión completa + cierre. Route: inline (parent). Regresión `tests/`: **596 passed / 35 skipped, exit 0** (job-10). Commit: docs de cierre.

## Log

- **L1** (user, verbatim): «Empeza con la ola 3» — Ola 3 del reporte `docs/audit-research-quality-2026-12-25.md` (Ola 1 cerrada: waves 1 commits a5dc124/f99432c/4ba31ac/8b70e9d; Ola 2 cerrada: commits 5d0ee83/01ca457/70d64dc/0ab5700). Restricciones heredadas: determinista + gratuito (sin LLM); down-rank antes que drop (R3-001); no romper los fixes de las olas 1-2 (todos commiteados en `feat/product-visual-media`). Superficies disjuntas D/E por regla de writers; escalación de superficies permitida con precedentes de las olas 1-2 (tests que pinnean comportamiento viejo → re-apuntar preservando intención).
- **L2** (evidence, 2026-12-26): **Escalación writer E**: la superficie de T5 que redactó el parent cites `page_enrichment.py` sin el prefijo `connectors/` (el reporte cita `page_enrichment.py:22,53`) → decisión parent opción A: `connectors/page_enrichment.py` + `test_connectors.py` (el pin `test_page_enrichment_skips_non_marketplace_urls:269` re-apuntado a «marketplace + top-N acotado», intención preservada). Conflicto concurrente con writer D irrelevante: D ya había terminado. **Hallazgo real de T5**: el `break` del pass marketplace terminaba la collection cuando items marketplace lideraban → `break`→`continue` con bound 8 intacto (lo catcheó el test de boundedness mixta). Constantes: `MAX_NON_MARKETPLACE_URLS=5` (≤13 fetches/run), `MAX_EVIDENCE_PER_AREA=40`. **Slice boundary**: rama `feat/product-visual-media` = 23673 líneas/92 commits sobre origin/main; wave-3 = 692b30f, f14b66c + docs.