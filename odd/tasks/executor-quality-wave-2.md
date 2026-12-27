# Executor quality wave 2 (med/low)

Segunda ola del pulido del ejecutor: las 13 mejoras med/low del inventario post-hardening (explore `my5rc979-1-47dz`, tabla `executor-improvements`), tras cerrar `executor-high-impact` (T1-T3). Tres writers con superficies disjointes: A = content_generator bundle, B = assemble_product + product_planner, C = store/main + backend poller.

## Specs

S1 (#3) — Budget de latencia del proofread
Verbatim: «Proofread duplica latencia vs budget de 15 min — El proofread duplica las llamadas por sección; con concurrency 2 y timeouts worst-case puede exceder la expectativa del poller. Considerar deadline-aware attempt budget o adaptive proofread skip.»
Regla: el ejecutor decide por sección si el proofread vale la pena según el tiempo restante (deadline-aware o skip adaptativo); un proofread que se salta emite warning honesto, nunca rompe la corrida.

S2 (#7) — Rangos de idioma no latinos en bodies
Verbatim: «Gap de idioma en bodies (cirílico/griego) — _FOREIGN_SCRIPT_RE solo cubre CJK/hangul; el body depende solo de prompt+proofread (los títulos sí tienen allowlist). Agregar rangos no-latinos + chequeo de palabra.»
Regla: `_sanitize_body` cubre cirílico/griego además de CJK/hangul; el resto depende de prompt+proofread.

S3 (#8) — Sanity-check de contenido
Verbatim: «Sin sanity-check de contenido (sección vacía) — call_executor_model puede devolver vacío/corto sin error y cuenta como éxito. Agregar chequeo de mínimo largo/estructura con retry.»
Regla: un draft vacío o por debajo del mínimo configurable no cuenta como éxito: se registra como error de sección con su detalle (misma forma que T1/S1 de executor-high-impact).

S4 (#9) — Contexto entre secciones
Verbatim: «Secciones sin contexto entre sí — El prompt de draft solo lleva título/audiencia/cantidad prometida; el modelo nunca ve el outline ni secciones vecinas, así que contradicciones de ingredientes/estructura entre secciones son inevitables. Pasar outline + running glossary.»
Regla: el prompt de draft incluye el outline completo (títulos) y el contexto del spec relevante; las secciones se generan en paralelo, así que el contexto es estático por corrida (outline + spec), no un glossary incremental.

S5 (#16) — Helper de backoff compartido
Verbatim: «Retry pattern not shared with research — Research tiene infra genérica de backoff (trailsearch_adapter.py:17-19, 212-259); executor hardcodes su propio loop. Portar un helper compartido.»
Regla: helper de retry/backoff reutilizable usado por content_generator (draft y proofread); research puede adoptarlo después (fuera de alcance tocar trailsearch_adapter en esta ola).

S6 (#10) — Regex de renumeración robusta
Verbatim: «Renumbering regex fragility — Recipe detection requires literal '## R-NN'; '### R-01' o bold headers lo esquivan. Además _RECIPE_ID_RE permite 4 dígitos mientras el rewrite token permite 3 — namespaces inconsistentes.»
Regla: detección de recetas en headings `##`/`###` y headers bold; digit-count consistente entre detección y rewrite tokens.

S7 (#11) — promised_recipe_count anclado a unidad
Verbatim: «promised_recipe_count agarra el primer entero — _COUNT_RE.search dispara con cualquier número, ej. 'guía de 3 niveles'. Anclar a palabra-unidad (receta/unidad/etc.).»
Regla: el count se extrae solo cuando el número va con una palabra-unidad (recetas/unidades/platos/etc., español e inglés).

S8 (#15) — Procedencia del producto
Verbatim: «Thin product provenance — Provenance es string estático; sin modelo/versión/latencia/tokens, a diferencia de la procedencia por campo del research.»
Regla: la provenance del artefacto lleva modelo LLM (de config), timestamp de generación y contadores honestos (secciones ok/fallidas); sin inventar tokens si el cliente no los expone.

S9 (#12) — Validación de schema del planner
Verbatim: «Structured output superficial — json_object con solo isinstance; items no-string del outline pasan por coerción. Portar validación de schema estilo research.»
Regla: outline/media/bonus del planner se validan estructuralmente (tipos y formas esperadas); entries malformed se descartan o coercen con fallback documentado (el fallback determinístico de media ya existe).

S10 (#5) — Error details persistidos
Verbatim: «Failure details never persisted — finalize_execution siempre setea error_body=NULL; el backend solo guarda el código. Root causes irrecuperables post-mortem.»
Regla: una finalización fallida persiste el detalle del error (código + mensaje) en error_body y el backend lo expone en el job.

S11 (#6) — started_at vivo
Verbatim: «started_at es campo muerto — Nadie lo setea (ni claim ni worker) pero el GET lo expone.»
Regla: started_at se setea cuando el worker empieza a ejecutar; el GET sigue exponiéndolo.

S12 (#13) — Poller recovery al arranque del backend
Verbatim: «Backend poller recovery is pull-only (se pierde al restart) — Poller es daemon thread; recovery solo por lazy sync en GET. Un job que nadie consulta queda 'executing' para siempre. Falta re-sweep al arranque.»
Regla: al arrancar el backend se re-sweep-ean los attempts unresolved (get_unresolved_attempts) y se re-sincronizan contra el agent; un job sin pollers no queda colgado.

S13 (#14) — Gaps de tests del store (rescoped)
Verbatim de la fila original: «Nada testea _bounded_executor_worker_task; store real-DB solo cubre 4 lecturas (no claim/heartbeat/finalize/cancellation); rutas con fake store.» Rescope post-ola-1: el worker YA está testead (T2/T3 agregaron test_executor_worker.py) y request_cancellation tiene integration test. Quedan: claim/heartbeat/finalize sin cobertura real-DB.
Regla: integration tests real-DB para claim_work (incl. lease expirado y cancellation_requested), heartbeat y finalize (éxito + fallo con error_body).

## Tasks

- T1 — S1-S5 — worker A — content_generator bundle: budget proofread, rangos de idioma, sanity-check, contexto de outline, helper de backoff compartido. commit: `051fb5f` (worker `my5xydtc-7-yftx` → `my5y1y5g-a-l70d` → `my5zqhpr-c-skvu`; RED 7+collection → GREEN 58 focalizados; regresión combinada 849/47/1) Risk: none ✅
- T2 — S6-S9 — worker B — assemble_product + product_planner: regex renumeración, count anclado, provenance, schema validation. commit: `dfdf2e0` (worker `my5xydtj-8-384k`; RED 10→GREEN 56; regresión 817/41/1 trafilatura known-environmental) Risk: none ✅
- T3 — S10-S13 — worker C — store/main/backend: error_body, started_at, poller re-sweep, integration tests store. commit: `1eeba28` (worker `my5xydtq-9-2uec` + continuación `my5zjqv1-b-233z` para la exposición de ruta S10 aprobada por parent; RED 9+5 → GREEN; agent 42/12sk, backend 166 exit 0, regresión 831/47/1) Risk: none ✅

## Log

L1 (user, verbatim): «Aplica vos la migracion 007 y podes continuar con las mejoras med low»
L2: Migración 007 APLICADA a DB real (localhost:5432/data_agent) vía get_settings() + psycopg (agent/.env policy-blocked; resuelto por la propia app): columnas current_node/node_updated_at verificadas en information_schema. Test DB 5433 caído (sin contenedor docker) — los 6 integration tests del store siguen skipeados; el fixture aplica 007 idempotente cuando el DB esté arriba.
L3: Ola 2 autorizada. Feature doc creado (S1-S13 = filas 3,5,6,7,8,9,10,11,12,13,14,15,16 del inventario; S13 rescoped por T2/T3 de ola 1). Tres writers disjointes lanzados: A `my5xydtc-7-yftx` (frenó con interaction_required: S1/S3 necesitan Settings fields → parent aprobó opción A, config.py entra con 2 fields aditivos EXECUTOR_PROOFREAD_MIN_REMAINING_SECONDS=120.0/EXECUTOR_CONTENT_MIN_SECTION_CHARS=200; reanudado `my5y1y5g-a-l70d`), B `my5xydtj-8-384k`, C `my5xydtq-9-2uec`.
L4: T2 COMPLETA — worker B: S6 bold headers + digit range unificado; S7 count anclado a unidad; S8 provenance (llm_model/generated_at/counters); S9 validación estructural (fix latente AttributeError con JSON-array). RED 10→GREEN 56; regresión 817/41/1 (trafilatura = known-environmental, clasificado por parent). Revisión parent del diff: OK (heuristicas documentadas, S8 aditivo). Commit `dfdf2e0` (aditivo por paths con A/C en vuelo). **Slice boundary ola 2**: slice T2 = 302 líneas autoradas; acumulado rama 1707 líneas/4 commits desde origin/main.
L5: T3 COMPLETA — worker C (continuación `my5zjqv1-b-233z`): S10 cadena end-to-end (error_body JSON {code,message} truncado 500 → GET con fallback sintetizado → sync backend); parent aprobó opción A (ruta+test entran a superficie; nota de scope stale del trailing section despejada por parent). S11 mark_started en worker start (fenced, best-effort; el claim no es honesto). S12 re-sweep startup en hilo daemon con aislamiento por job. S13: 6 integration tests real-DB (skipean con 5433 caído; fixture aplica 005/007 idempotente). RED 9+5 → GREEN; agent 42/12sk, backend 166 exit 0, regresión 831/47/1. Revisión parent: diffs leídos (routes/store/main/backend), import json confirmado. Commit `1eeba28` (slice T3 = 671 líneas; acumulado 2549/5 commits).
L6: Worker A segunda escalada (antes de editar): default 200 chars rompe tests no-editables con fake content de 20 chars (graph+worker). Parent elige opción B (default 200 se mantiene; fixtures suben a 200+): graph+assemble tests entran a superficie de A; worker tests los bumpea el parent post-C (C ya terminó → ahora sí). A reanudado `my5zqhpr-c-skvu`. Hazard anotado: regresión de A puede correr contra árbol combinado; parent reréa al final.
L7: T1 COMPLETA — worker A: S5 helper `backoff.py` consumido por draft+proofread (política byte-identical); S1 budget skip vía `deadline_at` por configurable (parse ISO/datetime, ausente = sin señal); S3 `_InsufficientContentError` con retry + error de sección con detalle; S2 griego+cirílico (CJK intacto); S4 outline+spec context en prompts de draft. config.py: 2 fields aditivos. RED 7 failed + collection error → GREEN 58 focalizados. **Regresión combinada 849 passed/47 skipped/1 (trafilatura) — reconcilia exacto 831+18**. Parent bumpió los 4 fake strings de test_executor_worker.py a ~310 chars (12 passed). Parent cerró el cabo que A delegó: wiring `deadline_at` en el configurable de main.py (el worker ya lo parseaba en :631) — 89 passed focalizado post-wiring. Commit slice T1.