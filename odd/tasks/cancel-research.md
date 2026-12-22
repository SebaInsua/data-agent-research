# Feature: cancel-research (F5) — botón para cancelar una investigación en curso

**Status:** DONE (F5)
**Branch:** `feat/executor-frontend` (apilada sobre F4, base `37c1f68`)
**Risk:** item 3 (cambia el mapa de transiciones y el mapeo sync agent→job que comportamiento existente ya consume: `cancelled` hoy cae a `failed`)
**Commits:** backend T1–T4 `3a6ac94` · frontend T5 `0d0cb08` · docs (cierre)

Contracto confirmado por exploración (`gentle-ai-explore` task `mxytrn70-8-71zz`):

- **Agent**: `DELETE /v1/research-executions/{execution_id}` (Bearer service token, sin body). Terminal → 200 snapshot; no terminal → 202 con estado `cancellation_requested`; el supervisor corta el grafo en el borde de nodo y finaliza `cancelled` (`agent/app/main.py:378-405`). 401/404/503 según token/execution/store.
- **Backend client**: NO hay método cancel; se espeja `get_research_execution` (`backend/app/services/data_agent_client.py:46-60`, sin raise).
- **Gap de transiciones** (`backend/app/schemas/research_job.py:93-113`, duplicado en repository `:90-110`): `submitted → cancelled` permitido; **`researching → cancelled` NO**; `needs_clarification → cancelled` permitido.
- **Sync actual** (`backend/app/services/research_job_service.py:416-421`): agent `failed`/`cancelled` → `_mark_attempt_and_job_failed` → job **`failed`** (no `cancelled`).
- **Rutas backend**: no hay endpoint cancel; patrón a espejar: ownership 404, CAS 409, auth router-level.
- **Frontend**: poll useEffect `App.tsx:249-290` (AbortController, se detiene solo si `activeResearchJobId` cambia o el status es terminal); `TERMINAL_STATUSES` ya incluye `cancelled` (`research-job.ts:60-66`); botón natural en `ResearchProgress.tsx:48-66`; hoy `cancelled` cae en el copy genérico «La investigación no pudo completarse (estado: …)» (`ChatView.tsx:186-189`).

## Specs

- **S1** — «un boton para cancelar investigacion por si me arrepiento o si quiero frenarla» (verbatim). El botón debe cancelar de verdad la investigación en curso (no solo dejar de mostrarla).
- **S2** — Decisión de diseño (agente, autorizada por S1): endpoint `POST /research-jobs/{job_id}/cancel` que llama al agent (`DELETE /v1/research-executions/{execution_id}`), marca el job `cancelled` (CAS) y la attempt `failed`; el frontend agrega «Cancelar» en el progress de research y copy propio para `cancelled`.

## Tasks

- **T1** (S2) — Mapa de transiciones: agregar `cancelled` a los destinos de `researching` en `backend/app/schemas/research_job.py` y `backend/app/repositories/research_job_repository.py` (los dos copios). Tests de schema/repository. **DONE** (RED→GREEN; regresión backend 415 passed). Route: inline. Commit: batch backend (T1–T4).
- **T2** (S2) — Client `cancel_research_execution(execution_id)` espejando `get_research_execution` (sin raise). Test de cliente. **DONE** (RED→GREEN; client 11 passed). Route: inline. Commit: batch backend (T1–T4).
- **T3** (S2) — Service `cancel_research_job` + mapeo sync agent `cancelled` → job `cancelled` (antes `failed`); attempt `failed`. Tests de servicio (incluye actualizar los tests viejos que asertaban cancelled→failed). **DONE** (RED→GREEN; regresión backend 420 passed). Route: inline. Commit: batch backend (T1–T4).
- **T4** (S1,S2) — Ruta `POST /research-jobs/{job_id}/cancel`: ownership 404, estados live only, 409 en terminal/CAS, 502 honesto si el agent falla. Tests de rutas (comportamiento: 401/404/409/200). **DONE** (RED→GREEN; regresión backend 425 passed). Route: inline. Commit: batch backend (T1–T4).
- **T5** (S1) — Frontend: prop `onCancel` + botón «Cancelar» en `ResearchProgress`, copy «Investigación cancelada» en `ChatView`, handler en `App.tsx` (POST cancel + re-read del job). Verificación: `npm run build` **EXIT 0 (31 módulos, 120ms)**. **DONE**. Route: inline. Commit: `0d0cb08`.
- **T6** (S2) — Regresiones backend + RDD assess + cierre del feature doc. **DONE** (regresión backend 425 passed; RDD assess high/due item 3; review nativa desactivada por el usuario → política ordinaria). Route: inline. Commit: docs.

## Log

**L1** (autorización y arranque F5): el usuario pidió «un boton para cancelar investigacion por si me arrepiiento o si quiero frenarla, agregalo a las tareas pendientes». Exploración completó el contrato (agent DELETE, gap de transiciones researching→cancelled, sync cancelled→failed, ausencia de ruta backend). Diseño: push-cancel endpoint + mapeo honesto a `cancelled` + botón frontend.

**L2** (F5 T1 completado): agregado `cancelled` a los destinos de `researching` en `backend/app/schemas/research_job.py` y `backend/app/repositories/research_job_repository.py`. TDD: RED (2 tests nuevos fallan con `ValueError: Invalid job status transition from 'researching' to 'cancelled'`; 92 pasan) → GREEN (regresión backend completa **415 passed in 8.95s**, sin deriva). Commit pendiente en el slice backend T1–T4.

**L3** (F5 T2 completado): agregado `cancel_research_execution(execution_id)` en `backend/app/services/data_agent_client.py` (DELETE `/v1/research-executions/{id}`, Bearer, sin raise — espeja `get_research_execution`). TDD: RED (2 tests fallan por `AttributeError`; 9 pasan) → GREEN (client **11 passed in 2.06s**). Commit pendiente en el slice backend T1–T4.

**L4** (F5 T3 completado): agregado `cancel_research_job` + helper `_mark_attempt_and_job_cancelled` en `backend/app/services/research_job_service.py`; el sync mapea agent `cancelled` → job `cancelled` (antes `failed`), attempt `failed`. Tests: rework del test viejo (researching+cancelled→cancelled) + clase `TestCancelResearchJob` (3 tests). TDD: RED (4 failed, 30 passed) → GREEN (focused 34 passed; regresión backend **420 passed in 9.62s**, sin deriva). Commit pendiente en el slice backend T1–T4.

**L5** (F5 T4 completado): agregada la ruta `POST /research-jobs/{job_id}/cancel` en `backend/app/api/routes/research_jobs.py` (ownership 404, 409 BusinessRuleError, 502 ResearchCancellationError; imports de `BusinessRuleError` y `ResearchCancellationError`). Tests: clase `TestCancelResearchJobRoute` (5 tests: 401/404/409/502/200). TDD: RED (4 failed, 1 passed espurio) → GREEN (regresión backend **425 passed in 9.85s**, sin deriva). Commit pendiente en el slice backend T1–T4.

**L6** (F5 T5 completado): frontend de cancelación — prop `onCancel`/`cancelling` + botón «Cancelar investigación» en `ResearchProgress.tsx`; props `onCancelResearch`/`researchCancelling` + copy «Investigación cancelada» para `cancelled` en `ChatView.tsx`; handler `cancelResearchJob` (POST cancel + re-read + remove badge) + estado `researchCancelling` en `App.tsx`; estilo `.research-cancel-button` en `App.css`. Verificación: `npm run build` EXIT 0 (31 módulos, 120ms). Commit pendiente: frontend (T5).

**L7** (F5 T6 cierre): regresión backend **425 passed in 9.92s** (sin deriva). RDD assess del slice backend commiteado (`3a6ac94`, base `37c1f68`): riesgo **high** / `reviewDue: true` (escalación item 3: cambia el mapa de transiciones y el mapeo sync agent→job que comportamiento existente consume). Se intentó la review nativa (linaje `review-c15d47340a856226`, lente `risk`) pero el revisor `openai/gpt-6-luna` falló por **sin créditos** (`provider-unavailable`; no reintentable ni cambiable por el asistente). El usuario decidió **desactivar el switch RDD** para este clone (`review mode disable --scope clone` → `clone-local: off`); con RDD off la política ordinaria decide la entrega y push/PR quedan desbloqueados. Commits: backend T1–T4 `3a6ac94` (10 archivos, +436/−14), frontend T5 `0d0cb08` (4 archivos, +71/−2). Feature doc cerrado.