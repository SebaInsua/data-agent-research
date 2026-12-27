# Executor high-impact polish

Polish del agente ejecutor (lado agent) con las 3 mejoras de impacto high del inventario post-hardening (explore `my5rc979-1-47dz`, tabla `executor-improvements`). Ola 1: T1 + T2 en workers paralelos (superficies disjointes); ola 2: T3 (pisa store/main.py que T2 modifica).

## Specs

S1 — Un error de sección no puede matar el grafo (inventario #1)
Verbatim de la fila seleccionada: «Crash de todo el nodo con errores no-ServiceUnavailable — El retry solo captura ServiceUnavailableError; cualquier otra excepción viaja por executor.map y tumba el grafo completo, perdiendo todas las secciones ya generadas. content_generator.py:106-118, 216-218».
Regla: cualquier excepción del draft o proofread de una sección (más allá de ServiceUnavailableError) queda registrada como error de ESA sección con su detalle; el grafo completa y `assemble_product` arma el artefacto con las secciones exitosas y las fallidas listadas en errors. La degradación honesta no se rompe (no se fabrica contenido).

S2 — Worker respeta deadline y cancelación (inventario #2)
Verbatim de la fila seleccionada: «Worker sin deadline ni cancelación — El worker nunca chequea deadline_at ni cancellation_requested; el store ya tiene request_cancellation pero no hay ruta DELETE y el worker nunca lo chequea. Peor caso: 10 secciones × 2 llamadas × 600s ≫ 15 min. main.py:564-704, executor_execution_store.py:199-217».
Regla: (a) ruta DELETE que pide cancelación vía `store.request_cancellation` con las convenciones existentes (bearer, UUID estricto → 400); (b) el worker chequea cancelación en frontera de sección y finaliza como cancelada con razón; (c) el worker y el supervisor no siguen ni claimen trabajo pasado `deadline_at`, finalizando con razón deadline_exceeded.

S3 — Progreso visible durante la corrida (inventario #4)
Verbatim de la fila seleccionada: «Sin progreso en corrida — Research tiene current_node/node_updated_at; el executor no tiene columnas de progreso y el GET solo expone timestamps. El frontend no muestra nada durante 10-20 min. migrations/005 vs 006, research_execution_store.py:538-566».
Regla: `executor_executions` gana `current_node` + `node_updated_at` (migración 007, espejo de la 006 de research); los nodos del grafo ejecutor actualizan progreso best-effort con fencing; el GET de la ejecución los expone. Propagación a backend/frontend = follow-up fuera de alcance.

## Tasks

- T1 — S1 — inline/worker — catch-all de error por sección en content_generator + proofread fail-safe + tests. commit: `8e2e719` (worker `my5s344t-2-qf9d`; RED 4 tests → GREEN; 64 tests ejecutor en verde; regresión agent 782 passed/38 skipped, error pre-existente trafilatura) Risk: none
- T2 — S2 — worker — ruta DELETE de cancelación, worker chequea deadline/cancelación en frontera de sección, supervisor no claima vencidos, finalización con razón + tests. commit: (pendiente) Risk: none
- T3 — S3 — worker — migración 007, store.update_progress, nodos reportan progreso, GET expone + tests. commit: (pendiente) Risk: item 1 (migración nueva) → verificación independiente

## Log

L1 (user, verbatim): «Recien terminamos de hacer una pulida bastante grande al research, ahora necesito que hagamos lo mismo con el agente ejecutor, necesito que analices como funciona y busques posibles mejoras/upgrades, cuando termines enlistalo y vemos como seguimos»
L2: explore `my5rc979-1-47dz` — flujo mapeado; hardening T1-T8 ya implementado; inventario de 16 mejoras (tabla gentle_ui `executor-improvements`); 3 de impacto high: #1 crash de nodo, #2 deadline/cancelación, #4 progreso. Suite claims 460 passed sin verificar (el explorador no la corrió).
L3 (user, verbatim): «Vamos con todos las mejoras con impacto high de momento» → alcance = filas 1, 2, 4. Rama `feat/executor-high-impact`. Ola 1: T1+T2 workers paralelos; ola 2: T3.
L4: T1 CERRADA — worker `my5s344t-2-qf9d`, commit `8e2e719`. Diseño: solo ServiceUnavailableError es transitoria (el cliente LLM ya envuelve timeouts/conexión/malformed); proofread que falla conserva el borrador y emite warning; guard last-resort en `_run_job`; warnings se mergean con los pre-existentes del estado (no hay reducer).
L5: T2 PARCIAL→DECISIÓN — worker `my5s34dx-3-aicl` entregó la ruta DELETE (RED 6×405 → GREEN 17) y frenó con interaction_required: la chequeación en frontera de sección vive en content_generator.py, fuera de su superficie (verificó que no hay hook in-surface; jobs pre-enviados al ThreadPool). Decisión del parent: **opción 1** (superficie reemplazada incluyendo content_generator.py + su test; T1 ya commiteada, sin conflicto) + fork del supervisor = **finalización post-claim** (no filtro SQL en claim_work, que huerfana filas vencidas en queued). Continúo en `my5tecx2-4-raoh`.
L6: T2 COMPLETA — worker `my5tecx2-4-raoh`: lifecycle_check closure thread-safe inyectada vía `config.configurable`, `_SKIPPED` sentinel (stop de lifecycle ≠ error de sección), pre-graph checks (cancelled antes que deadline), post-claim deadline → failed/DEADLINE_EXCEEDED, claim_work también claim-ear rows 'cancellation_requested' (nada huerfano). Focalizados 48 passed/5 skipped (store integration sin DB de test). Regresión completa en background job-1. Semántica honesta aprobada: llamadas LLM in-flight no se interrumpen.