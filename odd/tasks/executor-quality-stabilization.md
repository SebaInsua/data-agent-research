# executor-quality-stabilization

Estabilizar la calidad del producto del ejecutor: convertir las propiedades que hoy
dependen del azar de cada corrida (outline, 502s, densidad, proofread, completitud)
en contratos verificables. La velocidad deja de importar: el deadline sube a 90 min.
Evidencia: runs 15 y 16 (odd/tasks/executor-e2e-hardening.md L5-L6).

## Specs

S1 (T1, E2 — temperatura y seed explícitas)
`call_executor_model` no envía `temperature` ni `seed`: quedan al default del server
y varían entre corridas (secciones comparables: 8.873 vs 7.280 chars, -18%).
Envs `EXECUTOR_LLM_TEMPERATURE` y `EXECUTOR_LLM_SEED`; cuando están unset se omiten
del payload (comportamiento actual preservado); cuando están seteados viajan en el
payload de cada llamada. Verbatim del usuario: «necesito que podamos estabilizar un
poco el resultado en cuanto a calidad, la velocidad realmente no es tan importante».

L2 — Ola 1 ejecutada y commiteada (2026-12-28): worker A `8e5438a` (S1: `EXECUTOR_LLM_TEMPERATURE`/`EXECUTOR_LLM_SEED` omit-only-when-None pinneado; también agrega `EXECUTOR_ENFORCE_RECIPE_COUNT` a config para el writer B; S3: salvage en el latch de deadline reusando `assemble_product`, `metadata["salvaged"]=True`, size check, cancelación intacta) + re-pin inline del test preexistente `test_executor_worker.py:307` (opción B del escalation del worker: pinneaba failed/DEADLINE_EXCEEDED mid-loop con 1 sección; ahora espera succeeded/salvaged). Worker B `c11fe5b` (S2: gate post-oleadas, UNA pasada dirigida reusando el mecanismo corrective vía parámetro aditivo `recipe_hint`; camino inerte byte-idéntico pinneado; `assemble_product.py` no requirió cambios). T4 `7494ef4` inline. Suite integrada: 935 passed, 0 failed (job-45). TDD evidence: RED S1 KeyError 'temperature'; RED S3 assert False is True; RED S2 8 failed/5 passed. Risk: item 3 en A y B (código compartido por todas las corridas) → verificador independiente pendiente. Boundary del slice: 5534 líneas autoradas / 18 commits desde origin/main.

L3 — Verificación independiente de ola 1 (2026-12-28, verificador `gentle-ai-verify`):
**S1-S4 MET, 0 blockers, 2 advisories**. Candidate `6f1bb19` vs baseline `4c36447`:
suite 927 passed 0 failed (+21 tests aditivos; los 12 errors idénticos en baseline =
fixture DB 5433 ambiental); focused 60 passed; probes propios 4 passed (frontera S4
90 exacto 202 / 90+1s 400 con texto exacto; S1 parcial temperature-set/seed-omitted;
interacción gate+salvage: UNA pasada dirigida, call_count==2, warning honesto en el
producto salvageado). Item 3 preservación: los 4 tests de preserve existen y pasan.
Advisories: A1 el gate ignora el deadline (no exigido por spec; el job termina
honesto vía salvage); A2 el test del writer pinnea 85/91, la frontera 90 la cubren
los probes del verificador → commiteados como `agent/tests/test_probe_wave1_verifier.py`.
Ola 2 lanzada: T5 (product_planner) + T6 (content_generator), superficies disjuntas.

S2 (T2, E4 — gate de completitud de recetas)
Hoy `assemble_product` hace `status = "succeeded" if sections` y el desajuste
23 vs 25 recetas solo genera un warning. Con `EXECUTOR_ENFORCE_RECIPE_COUNT=true`
(default true): si `declared_recipe_count < promised`, se hace UNA pasada dirigida
de re-draft de las secciones de recetas con hint que exige declarar el conteo exacto
de recetas (headers `## R-NN`); se re-cuenta; si sigue corto, degradación honesta
(warning, nunca loop infinito). Verbatim: «Entonces fue una cuestion de azar ?
necesito que podamos estabilizar un poco el resultado en cuanto a calidad».

S3 (T3, E3 — salvage parcial en deadline)
Run 16 ganó por 30 segundos; run 14 perdió todo a las 42.5 min con 10 secciones
listas. Cuando el latch de deadline dispara, ensambelar las secciones ya generadas
en vez de tirarlas: producto con `metadata["salvaged"] = true`, warnings por cada
sección del outline sin contenido, y el job terminal (no DEADLINE_EXCEEDED a secas)
cuando hay secciones que salvar.

S4 (T4 — cap de deadline 90 min)
`MAX_DEADLINE_MINUTES` en `agent/app/api/routes/executor.py` pasa de 60 a 90
(decisión del usuario: «90 min (subir el cap)»). Test-first: route con 90 acepta,
91 rechaza.

S5 (T5, E1 — outline con contrato, ola 2)
Validar el outline post-LLM contra invariantes (Portada presente cuando media_plan
la pide; capítulos de recetas de 3-4; suma de recetas = prometidas; cap de
secciones) y re-proponer UNA vez con hint correctivo si viola. Mismo patrón que
S2 de e2e-hardening (ya probado en run 15).

S6 (T6, E6 — densidad mínima por tipo, ola 2)
Hoy `_MIN_SECTION_CHARS=200` global: una sección de 800 chars es éxito. Umbral por
tipo: capítulo de recetas >= 3000 chars, sección de apoyo >= 1500; bajo umbral =
`_InsufficientContentError` (reintentable).

S7 (T7, E5 — budget de proofread por asignación, ola 3)
Hoy el tier proofread depende del `remaining` al momento (distinto cada corrida:
run 16 salteó el de la última sección a ~95s). Presupuesto asignado por sección:
la decisión es determinística, no depende del reloj.

## Tasks

| ID | Spec | Ruta | Commit |
|----|------|------|--------|
| T1 | S1 | worker A (E2+E3) | `8e5438a` |
| T2 | S2 | worker B | `c11fe5b` |
| T3 | S3 | worker A (E2+E3) | `8e5438a` |
| T4 | S4 | inline (parent) | `7494ef4` |
| T5 | S5 | worker ola 2 | — |
| T6 | S6 | worker ola 2 | — |
| T7 | S7 | ola 3 | — |

Olas: 1 = T1+T3+T4+T2 (mayor impacto observable); 2 = T5+T6; 3 = T7.

## Log

L1 — Solicitud original del usuario (verbatim): «Entonces fue una cuestion de azar ?
necesito que podamos estabilizar un poco el resultado en cuanto a calidad, la
velocidad realmente no es tan importante». Decisión de alcance (formulario): «Los 6,
en 3 olas (recomendado)» y deadline «90 min (subir el cap)».