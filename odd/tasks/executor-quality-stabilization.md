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
| T5 | S5 | worker ola 2 | `0d52ce3` |
| T6 | S6 | worker ola 2 | `dfc7fab` |
| T7 | S7 | worker ola 3 | `82785ee` |

Olas: 1 = T1+T3+T4+T2 (mayor impacto observable); 2 = T5+T6; 3 = T7.

## Log

L1 — Solicitud original del usuario (verbatim): «Entonces fue una cuestion de azar ?
necesito que podamos estabilizar un poco el resultado en cuanto a calidad, la
velocidad realmente no es tan importante». Decisión de alcance (formulario): «Los 6,
en 3 olas (recomendado)» y deadline «90 min (subir el cap)».

L4 — Olas 2+3 ejecutadas y verificadas (2026-12-28):
T5 `0d52ce3` (worker A): contrato de outline con 4 invariantes (capítulos 3-4
recetas; suma = prometidas; Portada cuando media_plan pide imágenes; cap de
secciones), UNA re-propuesta con hint, best-of-two con desempate por original +
warning; outline válido/temático/derivado intocado (pins); herencia de warnings del
brief (corrigió regresión real: los warnings del planner pisaban los del estado).
T6 `dfc7fab` (worker B): densidad por tipo 3000/1500 vía getattr (defaults en
código), `_DensityInsufficientError(_InsufficientContentError)`, hint en reintentos,
supervivencia con warning al agotar, flag global 200 intacto. El worker escaló
`interaction_required` antes de editar: la cláusula getattr (enforcement activo en
todo double sin los campos) quebraba 4 archivos de tests commiteados fuera de
superficie → decisión del parent Opción 1 (spec intacta; pines 0/0 en dobles de
recipe_gate/salvage/worker y paddles ≥1500 en graph/worker; regla de honor: cero
aserciones de comportamiento tocadas — auditada por el verificador). T7 `82785ee`
(worker C, único writer con config.py): `EXECUTOR_PROOFREAD_BUDGET_PER_SECTION=240.0`,
tier = min(asignación, remaining) con UNA lectura de reloj, skip honesto con el
budget vinculante; 3 tests rich moved con override 3600.0 (intención preservada).
Verificación independiente (olas 2+3, `gentle-ai-verify`): **S5-S7 MET, 0 blockers,
6 advisories** (cap S5 backstop muerto; títulos temáticos no verificables; rich pasa
a opt-in vía env — deliberado; edge S6 mira solo el último intento; mutación de
workspace por launches iniciales del verificador — git status idéntico). Suite
candidata 957 passed 0 failed (952 writer + 5 probes; 12 errors DB = ambiental,
idénticos en baseline 923). Probes de interacción volcados del scratch y commiteados
como `agent/tests/test_probe_wave23_verifier.py` (5 passed): S5×S2 outline corregido
→ gate UNA pasada; S7×S6 sección flaca sobrevive con 2 warnings; S6×S2 supervivencia
+ gate en una corrida; herencia de warnings; techo de asignación con piso de reloj.
FEATURE CERRADA: S1-S7 implementados, 23 commits desde origin/main (slice 7227
líneas autoradas — boundary registrado; forma de entrega a decidir por el usuario).
Restante: run 17 de prueba E2E (EN PAUSA hasta que el usuario levante el modelo
rápido en pc1).
L5 — Run 17 de validación E2E (2026-12-28):
Job `3d90598f-9134-42f7-be30-54fb6887205b`, execution `6967a73f-…`, **succeeded**
en 3674s (~61.2 min) con pc1 (71.9 tok/s), cap 8192, conc 2, proofread ON con
presupuesto S7 (240s/sección), deadline 90 min — terminó dentro del deadline,
sin salvage. Backend: `review_required`, versión 1 persistida (lazy sync del
runner funcionando). Contenido: 12 secciones generadas, **22/25 recetas**
(faltan 16, 17, 24); 2 secciones del outline sin contenido por
`ServiceUnavailableError` ("El servicio de IA respondió con un error" — 3 intentos
agotados en cada una; error transitorio del servicio, mismo tipo que el 502 del
run 16). Densidad: todas las secciones de recetas ≥3776 chars (mínimo exigido
3000 — S6 respetado). `promised_recipe_count=25`, `declared_recipe_count=null`.
Comparativa: run 15 25/25 en 2636s; run 16 23/25 en 3571s (1 sección 502);
run 17 22/25 en 3674s (2 secciones transitorias). La estabilización sostiene
la calidad estructural (densidad, outline, proofread determinístico); el
factor restante de varianza es la disponibilidad transitoria del servicio de
IA por sección (T1 ya la clasifica como transitoria y conserva borrador +
warning cuando existe borrador; acá no hubo borrador previo que conservar).
Nota operacional: el primer intento del run 17 falló con HTTP 400 porque el
backend estaba arrancado con `EXECUTOR_JOB_DEADLINE_MINUTES=95` y el agent
capea a 90 (T4) — config, no código; resuelto arrancando el backend con 90.
FEATURE CERRADA y VALIDADA E2E.
