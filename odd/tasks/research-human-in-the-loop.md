# Research human-in-the-loop (resource_request)

Estado: **Autorizado e IMPLEMENTADO + VERIFICADO** (usuario, 2026-12-24, verbatim en L2; commits T1 `22f4c4b`, T2 `9b81e89`, T3 `113ee4f`; suites backend 569 / agent research 256 / frontend build+lint green). Es la Idea 1 de `odd/tasks/research-quality-augmentation.md` (PROPUESTA 2026-12-23). La Idea 2 (experimento GPT-6 Luna para síntesis) queda **fuera** de esta feature.

## Specs

- **S1** — Captura de propuesta (2026-12-23; el mensaje original no está disponible, la propuesta lo registra): el agente de research deja de intentar llenar todos los vacíos solo y emite un **`resource_request` estructurado**: lista concreta de qué falta (qué + por qué + formato sugerido). El usuario reúne ese material y se lo devuelve. El material se pide **en texto** (pegado; el flujo con zip queda diferido). **Sin OCR en el pipeline.** Flujo: research emite `resource_request` → usuario aporta material → un paso de ingesta/complemento lo integra y regenera el informe. Dos fases (pausa/resume o job de complemento). MVP: arrancar con texto pegado antes del flujo con zip.
- **S2** — Usuario (2026-12-24, verbatim): «Quiero que implementes el 1 idea 1, 2 completo y 3 completo» → autoriza la Idea 1 completa.

## Design decisions (resueltas al autorizar)

- Mecanismo: **pausa/resume vía el estado `needs_clarification` que ya existe end-to-end** en el backend (`RESEARCH_JOB_STATUSES` en `backend/app/repositories/research_job_repository.py:46`; transición `needs_clarification→researching/cancelled` en `:92-107`; nada en el flujo de research lo usa hoy) + **job de complemento** que lleva el texto del usuario (modelo sobre la continuación `previous_job_id`, `backend/app/services/research_job_service.py:131`) y regenera el informe (`atomic_finalize_attempt_result`, `backend/app/repositories/research_job_repository.py:852`).
- El agente emite `resource_request` desde el grafo de research cuando hay vacíos significativos: lista `{items: [{what, why, suggested_format}]}`. Lista vacía → flujo normal intacto.
- Resume: el usuario pega texto; el backend acepta el material y despacha una research execution de complemento con el material en el payload; el informe se regenera integrándolo.
- Sin OCR; flujo con zip diferido.

## Tasks

- **T1** (S1, S2) — *Agent*: el grafo de research emite `resource_request` estructurado (etapa evaluator/report) cuando hay vacíos significativos; shape `{items: [{what, why, suggested_format}]}`; tests. Route: agent. Commit: `22f4c4b`
- **T2** (S1, S2) — *Backend*: el sync mapea `resource_request` → job `needs_clarification`; ruta/job de complemento que acepta texto del usuario (continuación `previous_job_id`) y regenera el informe; tests. Route: backend. Commit: `9b81e89`
- **T3** (S1, S2) — *Frontend*: ResearchDrawer muestra los ítems del request + textarea para pegar material → dispara el complemento; build. Route: frontend. Commit: `113ee4f` (ítems alcanzables vía `result.report_jsonb.resource_request.items`; parse defensivo, artefactos viejos degradan a mensaje genérico)

## Where things live (grounding, explorer 2026-12-24)

- Job create/run: `backend/app/api/routes/research_jobs.py:62`, `backend/app/services/research_job_service.py:131` (dispatch + polling `:558`), sync `:337`.
- Agent execution: `agent/app/api/routes/research.py:88`, grafo `agent/app/graph/research/graph.py:15` (planner→worker→aggregator→evaluator→report→END; sin nodo de interrupt humano).
- Limitaciones hoy: `agent/app/nodes/research/report.py:212-218` (`evidence`, `limitations`), `evaluator.py:210-432`, `aggregator.py:31-64`; backend las lee en `_build_prior_research` (`research_job_service.py:100-140`).
- Chat research: `frontend/src/App.tsx:414` → `POST /chat` (`backend/app/api/routes/chat.py:15`); drawer `frontend/src/components/ResearchDrawer.tsx`.

## Log

- **L1** (2026-12-23): Idea 1 capturada en `odd/tasks/research-quality-augmentation.md` (PROPUESTA, no autorizada).
- **L2** (usuario, 2026-12-24, verbatim): «Quiero que implementes el 1 idea 1, 2 completo y 3 completo» → Idea 1 autorizada completa (T1–T3).