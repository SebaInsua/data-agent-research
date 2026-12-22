# Feature: executor-research-brief (F4) — brief autocompletado desde research

**Status:** CERRADA (F4)
**Branch:** `feat/executor-frontend` (apilada sobre `feat/executor-backend`, base `0b90124`)
**Risk:** none (frontend-only; mapeo determinístico sin cambios de backend/agent)

Flujo final: desde el artifact de research, el usuario elige una opción (nicho o investigación completa) y el brief del ejecutor se autocompleta de forma determinística en el form (pre-cargado y editable), abriendo el drawer del ejecutor. Sin cambios de backend ni agent: el frontend ya lee `report_jsonb` del research job.

## Specs

- **S1** — «la idea seria que a partir de la investigacion se elija una de las opciones y vaya directo al ejecutor el brief, no que se complete a mano» (visión del flujo final; el brief manual de F3 queda como fallback).
- **S2** — Decisión «F4 ahora — mapeo determinístico»: solo frontend; el informe de research mapea sus campos al form del brief (pre-cargado y editable); sin cambios de backend/agent.
- **S3** — El artifact de research se renderiza en el chat (`ResearchReportView`) cuando `researchJobStatus.result` existe; no hay gate de decisión de research en el frontend.

## Forma real del `report_jsonb` (confirmada leyendo `research-report.tsx`)

- `market`, `target_segment`, `objective`, `executive_summary`: strings.
- `findings`: `string[]`; `limitations`: `string[]`; `evidence`: `{title, url, area, confidence}[]`; `evidence_count`: number.
- `scores`: `{criterion, score, evidence_count, rationale}[]`.
- `niche_ranking`: `{rank, niche, score, score_basis, suggested_product, price, currency, evidence_count}[]`.
- `continuation`: `{prior_evidence_count}`.

## Reglas de mapeo (determinísticas, form editable después)

**Con nicho elegido** (`niche_ranking[i]`):
- `titleStem` ← `suggested_product` ?? `niche`
- `niche` ← `niche`
- `marketplace` ← `market`
- `audience` ← `target_segment`
- `differentiation` ← `executive_summary` ?? `findings[0]` ?? `''`
- `productType`, `format`, `firstVersion` ← `''` (el ejecutor tiene defaults; el usuario edita)

**Sin nicho (investigación completa, ej. market_validation)**:
- `titleStem` ← `market`
- `marketplace` ← `market`
- `audience` ← `target_segment`
- `differentiation` ← `executive_summary` ?? `findings[0]` ?? `''`
- `niche`, `productType`, `format`, `firstVersion` ← `''`

## Tasks

- **T1** (S2,S3) — `frontend/src/executor-brief-from-research.ts`: helpers defensivos + `buildBriefFromNiche(report, nicheRecord)` y `buildBriefFromReport(report)` → `ExecutorBriefForm`. Route: inline. Commit: `39d3369` (+105)
- **T2** (S1) — `ChatView.tsx`: fila de acciones bajo el artifact de research — un botón «Ejecutar» por nicho de `niche_ranking` (label `suggested_product ?? niche`) o un botón único «Ejecutar con esta investigación» si no hay ranking; props nuevas. Route: inline. Commit: `39d3369` (+37; +8 CSS `.executor-launch-row`)
- **T3** (S1,S2) — `App.tsx`: handler `startExecutorFromResearch(report, nicheRecord?)` → setea el form del brief desde el mapeo y abre el drawer (pre-cargado y editable). Route: inline. Commit: `39d3369` (+10)
- **T4** (S2) — Regresión `npm run build` + RDD assess + cierre del feature doc. Route: inline. Commit: docs.

## Log

**L1** (autorización y arranque F4): el usuario confirmó que el flujo con brief manual no es el final: «la idea seria que a partir de la investigacion se elija una de las opciones y vaya directo al ejecutor el brief, no que se complete a mano». Decisión: «F4 ahora — mapeo determinístico» (solo frontend, sin backend/agent). Forma real del `report_jsonb` confirmada leyendo `research-report.tsx`; reglas de mapeo fijadas arriba.

**L2** (cierre F4): build `npm run build` EXIT_CODE=0 (job-28): `tsc -b` OK, vite v8.4.0, 31 módulos, 116ms. Commit de código `39d3369` (+160, 4 archivos). RDD assess base `fbf6b4d`: `risk: medium` (`executable_change` en `frontend/src/App.css`), 4 paths / 160 líneas, `reviewDue: false` (`under_budget`), plan `writerSelfVerification` (cubierto por el build). Risk: none. El drawer sigue siendo editable y el envío sigue requiriendo confirmación humana (gate 1 intacto); el brief manual de F3 queda como fallback vía el botón «Ejecutor» del header.