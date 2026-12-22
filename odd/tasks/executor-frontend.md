# Feature: executor-frontend (F3) — UI del ejecutor en el frontend

**Status:** IN PROGRESS (F3)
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

- **T1** (S2,S3) — Sync del design system + mockups `design/executor-flow/` (3 direcciones) para revisión del usuario. Route: inline (design). Commit: —
- **T2** (S5) — `frontend/src/executor-job.ts`: tipos, `TERMINAL_STATUSES` propio del ejecutor, `pollExecutorJobStatus` (5s × 240, AbortSignal). Route: inline. Commit: —
- **T3** (S5) — `frontend/src/components/ExecutorDrawer.tsx`: form del brief (title_stem, marketplace, niche, format, first_version), submit deshabilitado en loading, errores vía `getErrorMessage`. Route: inline. Commit: —
- **T4** (S5) — `frontend/src/executor-artifact.tsx`: renderer defensivo de `product_jsonb` (spec/content/warnings/errors/provenance) con degradación honesta (errores visibles, sin fabricar). Route: inline. Commit: —
- **T5** (S4,S5) — Wiring `App.tsx`: estado executor, `submitExecutor`, poll effect espejando research, restore al seleccionar conversación, badges. Route: inline. Commit: —
- **T6** (S5) — `ChatView.tsx`: rama de estado executor + revisión del artefacto + botones de gate (`onDecide`) vía `POST /executor-jobs/{id}/decisions`. Route: inline. Commit: —
- **T7** (S5) — Regresión frontend: `npm run build` (tsc + vite) + verificación funcional proporcional (sin runner de tests en frontend). Cierre del feature doc. Route: inline. Commit: —

## Log

**L1** (autorización y arranque F3): «Vamos con F2 y F3». Decisiones F3 cerradas: «Mockups primero (gentle-design)» y «Features separadas». F2 CERRADA (T1–T7 en `feat/executor-backend`; regresión backend final 413 passed; RDD assess medium/reviewDue false). F3 arranca en rama apilada `feat/executor-frontend`. Handoff del explorador de superficie frontend recibido (patrón research: `api.ts`, `App.tsx`, `research-job.ts`, `research-report.tsx`, `ResearchDrawer`, `ResearchProgress`; gaps: brief form, artifact review, gate buttons, statuses propios).

**L2** (design system sync + mockups): sync read-only desde `frontend/src/index.css` + `frontend/src/App.css` → `design/system.md` + `design/system.html` (tokens: paleta oscura 13 colores, Inter, radius 10/14px, shadow, motion badge-pulse/progress-spin; sin Tailwind). Mockups `design/executor-flow/`: 01 panel lateral, 02 revisión completa, 03 split documento+decisiones. Pendiente: revisión del usuario.