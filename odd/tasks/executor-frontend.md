# Feature: executor-frontend (F3) — UI del ejecutor en el frontend

**Status:** CERRADA (F3)
**Branch:** `feat/executor-frontend` (apilada sobre `feat/executor-backend`, base `0b90124`)
**Risk:** none (docs y design; el código de UI se evalúa por slice)

UI del ejecutor en `frontend/src`: brief → job en curso → revisión del artefacto con los dos gates humanos. El frontend habla solo con el backend (orquestador); nunca con el agent directamente.

## Specs

- **S1** — «Vamos con F2 y F3» (autorización explícita del usuario para la feature frontend después del backend).
- **S2** — Decisión de diseño «Mockups primero (gentle-design)»: mockups en `design/` para revisión del usuario antes de implementar la UI.
- **S3** — Decisión «Features separadas»: documentación de feature separada por feature (esta es la de F3).
- **S4** — Arquitectura: `frontend → backend → (research agent | executor agent)`. El frontend NO habla directo con el agent (no exponer el service token en el browser).
- **S5** — v1 = Nivel 2: spec + contenido generado. El ejecutor no publica nada. Dos gates humanos: elegir candidato (contexto previo) + revisar artefacto (`POST /executor-jobs/{job_id}/decisions`).

## Contrato backend→agent (superficie HTTP que consume el frontend, F2/T6)

- `POST /executor-jobs` → 201 `ExecutorJobResponse` (body: `conversation_id`, `executor_brief`).
- `GET /executor-jobs?conversation_id=` → lista de jobs de la conversación.
- `GET /executor-jobs/{job_id}` → estado: `status`, `attempts[]`, `result` (`product_jsonb` | null).
- `POST /executor-jobs/{job_id}/decisions` → gate 2 (body: `artifact_version_id`, `decision` approved|rejected, `comment?`).
- `GET /executor-jobs/{job_id}/decisions` → decisiones del job.
- Shapes del producto (`assemble_product`): `{spec, content:[{title, body}], metadata, provenance, warnings, errors}`; `status` succeeded|failed (el store guarda el producto pelado).

## Tasks

- **T1** (S2,S3) — Sync del design system + mockups `design/executor-flow/` (3 direcciones) para revisión del usuario. Route: inline (design). Commit: 7822a30
- **T2** (S5) — `frontend/src/executor-job.ts`: tipos, `EXECUTOR_TERMINAL_STATUSES` propio del ejecutor (review_required terminal; reconciliation_required NO), `pollExecutorJobStatus` (5s × 240, AbortSignal), builders del brief y chips. Route: inline. Commit: f59281b (slice boundary: +678 en T2–T4 together)
- **T3** (S5) — `frontend/src/components/ExecutorDrawer.tsx`: form del brief (8 campos, title_stem requerido), vista del job en vivo (badge, chips, progreso, artefacto, gate 2 aprobar/rechazar con comentario). Route: inline. Commit: f59281b
- **T4** (S5) — `frontend/src/executor-artifact.tsx`: renderer defensivo de `product_jsonb` (spec/content/warnings/errors/provenance) con degradación honesta (errores visibles, sin fabricar). Route: inline. Commit: f59281b
- **T5** (S4,S5) — Wiring `App.tsx`: estado executor, `submitExecutor`, `submitExecutorDecision`, poll effect espejando research, `restoreLatestExecutor` al seleccionar conversación (badge aditivo), limpieza en borrado/logout/nueva conversación. Route: inline. Commit: c84c672 (slice boundary: +633/−4 en T5–T6+CSS together)
- **T6** (S5) — `ChatView.tsx`: botón «Ejecutor» en header + cues de estado (generando/listo para revisión/aprobado/rechchado/error) con shortcut «Revisar artefacto»; sección `executor-*` en `App.css` reusando tokens existentes. Route: inline. Commit: c84c672
- **T7** (S5) — Regresión frontend: `npm run build` (tsc + vite) → EXIT_CODE=0 (30 módulos, 741ms, job-24). RDD assess por slice: f59281b medium/reviewDue false; c84c672 medium/reviewDue false (plan: writerSelfVerification, sin verifier independiente). Cierre del feature doc. Route: inline. Commit: docs

## Log

**L1** (autorización y arranque F3): «Vamos con F2 y F3». Decisiones F3 cerradas: «Mockups primero (gentle-design)» y «Features separadas». F2 CERRADA (T1–T7 en `feat/executor-backend`; regresión backend final 413 passed; RDD assess medium/reviewDue false). F3 arranca en rama apilada `feat/executor-frontend`. Handoff del explorador de superficie frontend recibido (patrón research: `api.ts`, `App.tsx`, `research-job.ts`, `research-report.tsx`, `ResearchDrawer`, `ResearchProgress`; gaps: brief form, artifact review, gate buttons, statuses propios).

**L2** (design system sync + mockups): sync read-only desde `frontend/src/index.css` + `frontend/src/App.css` → `design/system.md` + `design/system.html` (tokens: paleta oscura 13 colores, Inter, radius 10/14px, shadow, motion badge-pulse/progress-spin; sin Tailwind). Mockups `design/executor-flow/`: 01 panel lateral, 02 revisión completa, 03 split documento+decisiones. Pendiente: revisión del usuario.

**L3** (dirección elegida): el usuario eligió **01 · Panel lateral** (`design/executor-flow/01-panel-lateral.html`) para la implementación de F3; las direcciones 02 y 03 quedan como alternativas. Arranca la implementación T2–T7 espejando el patrón research (drawer + estado + gate de decisión).

**L4** (implementación T2–T7 y cierre): T2–T4 commiteados juntos en `f59281b` (+678: executor-job.ts 251 líneas, executor-artifact.tsx 140, ExecutorDrawer.tsx 284 — boundary registrado por exceder ~400). T5–T6+CSS en `c84c672` (+633/−4: App.tsx +183, ChatView.tsx +51, App.css +403 — boundary registrado). Verificación: `npm run build` EXIT_CODE=0 (tsc -b + vite, 30 módulos, 741ms; job-24). RDD assess por slice: ambos medium (reason: executable_change App.css), `reviewDue: false` under_budget, plan writerSelfVerification sin verifier independiente. Decisión de UX: el drawer se cierra al enviar (como research); el chat muestra el cue de estado y el shortcut «Revisar artefacto» cuando hay `review_required`. Badge del sidebar aditivo para executor (solo agrega, nunca limpia el de research). F3 CERRADA; push/PR de la pila F1→F2→F3 queda como decisión del usuario.