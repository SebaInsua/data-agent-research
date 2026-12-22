# Feature: executor-backend — F2 (orquestación del ejecutor en el lado backend)

**Status:** CERRADA (F2 — T1–T7; pendiente operativo: migración 006 manual + push/PR del usuario)
**Branch:** `feat/executor-backend` (stacked on `feat/executor-agent`, base `c90fdea`)
**Scope:** solo F2 (backend: dispatch + persistencia del ejecutor). F3 (frontend: UI) es feature posterior, NO incluida acá. F2 cuelga del runtime de F1 (el agente ejecutor ya existe en `/v1/executor-executions`).

## Specs

S1 (verbatim usuario): «Vamos con F2 y F3» — construir F2 (backend) y F3 (frontend) como features separadas (docs y commits propios).

S2 (decisión usuario, seleccionada): «Tabla propia + migración (espeja research)» — el backend persiste cada executor job en su propia tabla y espeja el patrón research (NO proxy stateless).

S3 (decisión usuario, seleccionada): «Cuelga de una conversación» — ownership conversation-bound: `executor_jobs.conversation_id` FK → `conversations`; el ownership se valida igual que en research (`get_conversation(pool, conversation_id, user_id)` → 404 `resource_not_found`).

S4 (decisión usuario, seleccionada): «Espejo completo (4 tablas)» — `executor_jobs`, `executor_job_attempts`, `executor_artifact_versions`, `executor_decisions`; el gate 2 («revisar artefacto») persiste una decisión approved/rejected por versión de artefacto.

S5 (decisión usuario, seleccionada): «backend/migrations/006_...sql» — la migración vive en `backend/migrations/` (numeración backend continua 001→006; las de raíz `migrations/` son 001–003 y las de agent son `agent/migrations/`).

S6 (heredado de F1 S6, diseño aprobado): el backend orquesta (el frontend NO habla directo con el agent). F2 es solo el lado backend; el agente ejecutor (F1) ya existe.

## Contrato backend → agent (F1 ya lo define)

- **Submit:** `POST {DATA_AGENT_URL}/v1/executor-executions` con header `Authorization: Bearer {DATA_AGENT_SERVICE_BEARER_TOKEN}` + `Idempotency-Key` (= execution UUID) + body con `brief` (el executor brief, con `concept`/`mvp_scope` en top-level) + envelope (`contract_version`, `job_id`, `attempt_id`, `execution_id`, `deadline_at`). Respuesta esperada **202 + `Location: /v1/executor-executions/{execution_id}`**. *(Fix: el agent lee la clave `brief`, no `executor_brief`; commit `0fb51d3`.)*
- **Poll:** `GET {DATA_AGENT_URL}/v1/executor-executions/{execution_id}` con Bearer. Estados `queued/running/succeeded/failed/cancelled`.
- **Auth:** `DATA_AGENT_SERVICE_BEARER_TOKEN` (SecretStr, `backend/app/core/config.py`); `ensure_service_auth_configured()` lanza `DataAgentConfigurationError` → 503 si falta.
- **Timeouts de transporte:** espejar los de research (connect 3 / pool 3 / read 5 / write 5); el poll del agent puede tardar (el ejecutor corre ~6–10 min), así que el GET de poll no usa `raise_for_status` y tolera no-200.

## Tasks

| ID | Linked | Route | Commit |
|----|--------|-------|--------|
| T1 | S2,S4,S5 | migración `backend/migrations/006_create_executor_jobs.sql` (4 tablas + triggers de inmutabilidad de artefactos) | 4748056 |
| T2 | S2,S4 | schemas `backend/app/schemas/executor_job.py` (Pydantic espejando los CHECKs + mapa de transiciones consistente) | 7e4c180 |
| T3 | S2,S3,S4 | repository `backend/app/repositories/executor_job_repository.py` (create + dispatch CAS + status updates + finalize + decisions) | 1827c7e |
| T4 | Contrato | client: endpoints executor en `backend/app/services/data_agent_client.py` (`submit_executor_execution` + `get_executor_execution`) | c8a5f96 |
| T5 | S1,S6 | service `backend/app/services/executor_job_service.py` (dispatch con Idempotency-Key + polling daemon thread, espejando 5s × 240) | d0ad3f4 |
| T6 | S1,S3,S6 | route `backend/app/api/routes/executor_jobs.py` (POST crear + GET estado/result + GET lista + POST/GET decisions) | 0aa3eab |
| T7 | S1,S6 | wiring `backend/app/main.py` (register router + cliente executor) + regresión del suite backend | cbed1f8 |

Cada task lleva sus tests (TDD RED→GREEN). Regresión del suite backend al cierre de cada slice.

## Log

**L1** (verbatim usuario + decisiones de diseño): «Vamos con F2 y F3». Decisiones: «Tabla propia + migración (espeja research)»; «Cuelga de una conversación»; «Espejo completo (4 tablas)»; «backend/migrations/006_...sql». Orden de ejecución: F2 antes que F3 (F3 depende del backend y además tiene un paso interactivo = revisión de mockups). exploración del patrón research CERRADA (handoff de route/service/migración/repository/schemas/wiring/auth/gaps).

**L2** (T1 cerrado — migración 006 + test de contrato): TDD RED→GREEN. RED: 9 fallos (`Migration file missing`). GREEN: 9 passed. Decisiones de schema cerradas con el usuario: enum de status de 8 valores (sin `needs_clarification`; `executing` reemplaza `researching`) y columna de contenido `product_jsonb` (nombre fiel). Commit `4748056` (2 files, +410).

**L3** (T2 cerrado — schemas + mapa de transiciones único): TDD RED→GREEN. RED: `ModuleNotFoundError: app.schemas.executor_job`. GREEN: 28 passed (enums de 8/5/2/2 estados, validadores espejando los CHECKs de 006, `_validate_valid_transition` con `current=None` para creación). Decisión de diseño (no preguntada, concern técnico): el mapa `EXECUTOR_VALID_TRANSITIONS` se define UNA vez en schemas y el repository (T3) lo reutiliza — corrige la deriva de research (schema permitía `failed→prepared` que el repository no). Decisión sobre el brief: llega en el request (`executor_brief` como dict no vacío); su estructura interna es concern del agente (valida `concept`/`mvp_scope`), el backend solo exige objeto JSON no vacío. Regresión backend: 314 passed. Commit `7e4c180` (2 files, +652).

**L4** (T3 cerrado — repository executor_job_repository): TDD RED→GREEN. RED: `ModuleNotFoundError: app.repositories.executor_job_repository`. GREEN: 47 passed (repository) / 84 conviviendo schemas+migración+repository. Decisión técnica (no preguntada, concern técnico): el repository NO redefine enums ni mapa de transiciones — reexporta `EXECUTOR_JOB_STATUSES`, `EXECUTOR_JOB_ATTEMPT_STATUSES`, `EXECUTOR_ARTIFACT_REPORT_STATUSES`, `EXECUTOR_DECISION_TYPES`, `EXECUTOR_VALID_TRANSITIONS` y `_validate_valid_transition` desde `app.schemas.executor_job` (mapa y validación únicos; cierra la deriva de research). Sin DDL, sin artifact UPDATE (inmutable), SQL parametrizado, CAS guards, `PartialWriteRollbackRequired` como sentinel de rollback. Regression backend: 361 passed in 24.12s. RDD assess (baseRef `ed0b009`): risk medium, reviewDue false (under_budget). Commit `1827c7e` (2 files, +1654).

**L5** (T4 cerrado — client endpoints executor): TDD RED→GREEN. RED: 4 fallos (`AttributeError: submit_executor_execution`/`get_executor_execution`). GREEN: 9 passed (5 research + 4 executor). `submit_executor_execution` (POST `/v1/executor-executions`, Bearer + Idempotency-Key, `raise_for_status`) y `get_executor_execution` (GET poll, sin `raise_for_status`). Espeja la política de transporte research exacta (connect 3.0 / pool 2.0 / read 5.0 / write 5.0; el Contrato del doc decía pool 3 pero el código real de research es pool 2.0 — se espeja el código). Regression backend: 365 passed. RDD assess (baseRef `d8b831f`): risk medium, reviewDue false (under_budget). Commit `c8a5f96` (2 files, +114).

**L6** (T5 cerrado — service executor_job_service): TDD RED→GREEN. RED: `ImportError: cannot import name 'executor_job_service'`. GREEN: 21 passed (dispatch accepted/rejected/unknown + digest canónico + ownership 404 + client None → DataAgentConfigurationError + sync 404/410/no-200 + succeeded/warnings/sin-result/failed + contract mismatch no-muta + non-syncable + transporte error + polling terminal/max_polls + thread daemon). Decisiones espejando research adaptadas al ejecutor: estado `executing` (sin `needs_clarification`); columna de attempt `agent_execution_id`; `report_status` derivado honestamente de `warnings`/`errors` del producto (`completed`/`completed_with_warnings`, pues el product del agent no trae status); accepted 202 exige echo de identidad (`job_id`/`attempt_id`/`execution_id`) + `state in {queued, running}` + `Location /v1/executor-executions/{id}`. Polling daemon thread 5.0s × 240 (~20 min > deadline de 15 min). Contrato verificado contra la ruta del agent (POST 202 ecoa job_id/attempt_id/execution_id + `state: queued`; GET trae contract_version/execution_id/state/result/error.code). Regression backend: 386 passed in 35.65s. RDD assess (baseRef `ae21088`): risk medium, reviewDue false (under_budget). Commit `d0ad3f4` (2 files, +886).

**L7** (T6 cerrado — route executor_jobs): TDD RED→GREEN. RED: `ImportError: cannot import name 'executor_jobs'`. GREEN: 26 passed (auth 401 ×2, validación 422 ×2, creación 201/404/503 ×3, lista por conversación ×3, estado con lazy sync ×5, decisions POST ×8, decisions GET ×3). Decisiones de diseño (concern técnico, no preguntadas): (a) el body del cliente en gate 2 solo trae `artifact_version_id`, `decision` y `comment?` — el server deriva `actor_user_id` (usuario autenticado), `content_digest` (del artefacto almacenado), `idempotency_key` (UUID fresco) y `job_id` (path); nuevo schema `ExecutorDecisionSubmitRequest`; (b) POST `/{job_id}/decisions` hace el gate 2 completo: transición CAS (`review_required→approved/rejected`) + fila de decisión, espejando el orden de research (transición primero); si persistir la falla → 500 honesto (el response ES la decisión; el retry es seguro porque la transición es idempotente y el repo permite re-decidir); (c) ownership dos pasos (job → conversación) colapsado a 404 `resource_not_found` vía helper `_require_owned_job`. Coexistencia módulos executor: 140 passed. Regression backend: 412 passed in 19.62s. RDD assess (baseRef `71da0b7`): risk medium, reviewDue false (under_budget). Commit `0aa3eab` (3 files, +1357).

**L8** (T7 cerrado — wiring + regresión final): wiring mínimo en `backend/app/main.py` (import + `include_router(executor_jobs.router)`; el cliente executor es el mismo `DataAgentClient` de T4 ya construido en lifespan, cero deploy nuevo). Test de wiring de comportamiento (no estructural): esta versión de FastAPI no aplana rutas (`_IncludedRouter` sin `.path`), así que el test verifica 401 sin credenciales en las 4 superficies (POST/lista/estado/decisions) — prueba registro + auth activa. RED→GREEN real: sin router → 404 ≠ 401 (falla); con router → 1 passed. Regression backend final: 413 passed in 33.00s. RDD assess (baseRef `6acb436`): risk medium, reviewDue false (under_budget). Commit `cbed1f8` (2 files, +40). **F2 CERRADA** (T1–T7); pendiente operativo: migración 006 la aplica el usuario a mano con `BACKEND_DATABASE_URL`; push/PR (PR apilado F1→F2) = decisión del usuario. Pendiente de diseño: recovery de pollers al arranque (`get_unresolved_attempts`).

## Slice boundary

- **F2 slice 1 (T1):** commit `4748056` — migración 006 + test de contrato SQL estático (410 líneas autoría).
- **F2 slice 2 (T2):** commit `7e4c180` — schemas executor_job + test de validación (652 líneas autoría).
- **F2 slice 3 (T3):** commit `1827c7e` — repository executor_job_repository + test de fakes (1654 líneas autoría).
- **F2 slice 4 (T4):** commit `c8a5f96` — client endpoints executor (114 líneas autoría).
- **F2 slice 5 (T5):** commit `d0ad3f4` — service executor_job_service + test de dispatch (886 líneas autoría; slice >400 = código + tests de una misma unidad de comportamiento, se mantienen juntos).
- **F2 slice 6 (T6):** commit `0aa3eab` — route executor_jobs + schema de submit + test de routes (1357 líneas autoría; slice >400 = código + tests de una misma unidad de comportamiento, se mantienen juntos).
- **F2 slice 7 (T7):** commit `cbed1f8` — wiring main.py + test de wiring (40 líneas autoría; cierra la feature F2).
- **Boundary acumulado de rama:** 7209 líneas autoría en 25 commits desde `origin/main` (F1 `feat/executor-agent` apilado bajo F2). Push/PR (forma de entrega: PR apilado F1→F2) = decisión del usuario.