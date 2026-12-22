# F6 — Progreso en tiempo real de research

Status: DONE (F6)
Branch: `feat/executor-frontend`
Base: `0d7d3ff` (cierre F5)
Risk: none (confirmado contra el diff `0d7d3ff..1d8df53`: 13 archivos, +329/−5, todo aditivo — columnas nuevas nullable en `agent.research_executions`, campos nuevos en el GET del agent y en `ResearchJobStatusResponse`, display de frontend; ningún contrato existente eliminado; el persist del worker es best-effort).

## Specs

**S1** — El frontend muestra el progreso real de la investigación mientras corre (la fase/nodo actual del grafo de research), en lugar de la aproximación por tiempo transcurrido (`phaseForElapsed`). El progreso se actualiza en tiempo real.

> Pedido del usuario: "progreso en tiempo real de research" (F6 de la pila F1→F6; en este tramo seleccionó "Arrancar F6 (progreso en tiempo real)").

Camino mínimo (handoff de exploración `mxytwes1-9-gc2o`): no existe progreso por nodo en ninguna capa.
- **agent**: persistir `current_node` (+ timestamp) por evento del grafo y exponerlo en el GET `/v1/research-executions/{id}`.
- **backend**: passthrough + `progress` en `ResearchJobStatusResponse`.
- **frontend**: reemplazar `phaseForElapsed()`.

## Tasks

| ID | Specs | Route | Commit |
|----|-------|-------|--------|
| T1 | S1 | agent | `a1eba92` (TDD GREEN; regresión 437) |
| T2 | S1 | agent | `90758fe` (TDD GREEN; regresión 437) |
| T3 | S1 | backend | `7100914` (TDD GREEN; regresión 428) |
| T4 | S1 | frontend | `1d8df53` (build EXIT 0) |
| T5 | S1 | regresión+cierre | done — backend 428 + agent 437; cierre en este commit de docs |

- **T1** (S1, agent): migración `006` agrega `current_node` / `node_updated_at` a `agent.research_executions`; store `update_progress(execution_id, current_node)`; el worker (`_bounded_worker_task`) persiste `current_node` por evento del grafo (best-effort, no rompe la research).
- **T2** (S1, agent): el GET `/v1/research-executions/{id}` expone `progress` (`current_node`, `node_updated_at`).
- **T3** (S1, backend): `ResearchJobStatusResponse` incluye `progress` (passthrough del agent en el sync/status).
- **T4** (S1, frontend): `ResearchProgress` muestra la fase real (reemplaza `phaseForElapsed`).
- **T5** (S1, regresión+cierre): regresión backend + agent; cierre del feature doc (Status DONE); memoria espejo.

## Log

- **L1** (pedido original): "progreso en tiempo real de research" — F6 de la pila F1→F6.
- **L2** (este tramo): tras cerrar F5, el usuario seleccionó "Arrancar F6 (progreso en tiempo real)".
- **L3** (exploración): handoff `mxytwes1-9-gc2o` — no hay progreso por nodo en ninguna capa; camino mínimo agent→backend→frontend.
- **L4** (T1 completado): commit `a1eba92` — migración `006` aditiva (`current_node`, `node_updated_at`), `ResearchExecutionStore.update_progress` con fencing de lease, y persist best-effort del nodo activo en el worker (`_bounded_worker_task`, vía `_run_sync_call_to_completion`). Tests: `TestUpdateProgress` (unitario, cursor fake) + afirmación de cableado en `test_phase5_execution_behavior`. Regresión agent **437 passed, 34 skipped**. ⚠️ La migración `006` debe aplicarse a la DB que usa el servicio agent en el deploy para que el progreso se persista en vivo; los tests pasan sin ella (best-effort, el fallo se traga).
- **L5** (T2 completado): commit `90758fe` — el GET `/v1/research-executions/{id}` ahora expone `progress: {current_node, node_updated_at}` (vía `execution.get(...)`, degrada a `null` si aún no está la migración `006`). `get_execution` ya hace `SELECT *`, sin cambios en el store. Test real-DB `test_get_execution_includes_progress` (persiste `current_node` vía SQL y afirma que el GET lo expone). Harness compact **14 passed**; regresión agent **437 passed, 35 skipped**. ⚠️ Nota: al correr el suite completo CON el env de DB, `test_research_execution_api_real_db.py::test_module_works_without_token_set` falla por contaminación de env entre archivos (pasa aislado; ortogonal a T2 y preexistente — no toca la lógica del token).
- **L6** (T3 completado): commit `7100914` — `ResearchJobStatusResponse` incluye `progress` (passthrough) y el GET del backend trae el progreso del agent best-effort (`_fetch_agent_progress`: intento con mayor `attempt_no` con `agent_research_id`; devuelve `None` si no hay client, respuesta no-200, excepción o body sin `progress` dict). RED 3 failed → GREEN 9 focales; regresión backend **428 passed**.
- **L7** (T4 completado): commit `1d8df53` — `ResearchProgress` muestra la fase real vía `status.progress.current_node` (`NODE_PHASE_LABELS` mapea los 5 nodos del grafo a labels en español); `phaseForElapsed` queda como fallback graceful cuando `current_node` es null (p.ej. migración 006 sin aplicar). `progress` tipeado en `ResearchJobStatusResponse`. Build EXIT 0 (31 módulos).
- **L8** (T5 cierre): regresión backend **428 passed in 10.24s** y agent **437 passed, 35 skipped in 207.94s** — sin regresiones. Risk confirmado contra el diff `0d7d3ff..1d8df53`: 13 archivos, +329/−5, todo aditivo. Boundary del slice: **10240 authored changed lines in 39 commits** en `feat/executor-frontend` desde `origin/main` (lock files excluidos) — la forma de entrega al publicar (pila de PRs o squash) queda como decisión del usuario (#16). ⚠️ Para que el progreso se vea en vivo, la migración `006` del agent debe aplicarse a la DB real del servicio agent (#17, pendiente del usuario).