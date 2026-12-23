# Feature: ui-research-product-tabs

Redesign the frontend layout: research stays in the chat, but artifacts/products move out of the chat into a dedicated **Productos** tab. When a product is ready, the tab splits in half: embedded PDF viewer on one side, an agent chat on the other that answers questions and actually applies changes to the product.

## Status

- **Design**: directions in `design/research-product-tabs/` (see Log L2).
- **Design approved by user (L5)**; implementation COMPLETE (L7): frontend unit `da35f25`, backend unit `d4c0f74` on `feat/ui-research-product-tabs`; backend regression 478 passed (baseline 454 + 24 new); live smoke green. Remaining: user's push decision and browser UX check.

## Specs

- **S1** — User (verbatim): «en el front ahora en el mismo chat esta todo junto y no me gusta la division, quiero que rediseñes las investigaciones por un lado». Research lives on its own side; research chat keeps the conversation flow.
- **S2** — User (verbatim): «que en ese mismo chat envies a realizar el artifact pero que el artefacto no aparezca en el mismo chat si no que haya otra pestaña/seccion dentro de la misma pagina para los productos». The executor is still triggered from the research chat, but the artifact/product never renders in that chat; a separate tab/section inside the same page holds products.
- **S3** — User (verbatim): «mi idea es que una vez que esta el producto realizado aparezca la mitad de la pestaña el producto y la otra mitad un chat para hablar con un agente y poder preguntarle o mismo decirle si quiero cambiar algo y que lo haga». Product-ready state = 50/50 split: product on one half, agent chat on the other.
- **S4** — User (decision, verbatim option label): «Chat real que modifica el producto» — the agent applies changes (rewrites sections/regenerates) and they are reflected in the product, not just advice.
- **S5** — User (decision, verbatim option label): «Visor de PDF embebido» — the real PDF (from `GET /executor-jobs/{job_id}/product`) shown in an embedded viewer with download.
- **S6** — User (decision, verbatim option label): «Tabs arriba» — «Investigaciones» / «Productos» tabs at the top of the page.

Agent decisions (recorded here, user may override):
- **D1**: gate-2 review (approve/reject) moves from the chat/drawer into the Productos section — products appear there as «en revisión», «aprobado», «en progreso».
- **D2**: agent-applied changes create a new `executor_artifact_versions` row (existing versioning) and the viewer shows the latest version; gate-2 re-approval after an edit is deferred (v1 applies directly).
- **D3 (revised)**: the product chat keeps messages client-side per product in v1 (React state); server-side persistence is deferred because it would need a new migration, and migrations are applied manually by the human (RUNBOOK).

## Tasks

| ID | Spec | Route | Commit |
|----|------|-------|--------|
| T1 | S1-S6 | design — artboards for the new layout in `design/research-product-tabs/` | 459ccbb |
| T2 | S1,S6 | frontend — top tabs «Investigaciones»/«Productos»; research chat keeps conversation + research panels, loses executor/product panels | da35f25 |
| T3 | S2,D1 | frontend — Productos section: product list with statuses; gate-2 approve/reject moved here from ExecutorDrawer/chat | da35f25 |
| T4 | S3,S5 | frontend — product split view: embedded PDF viewer (blob fetch with auth) + download | da35f25 |
| T5 | S3,S4,D3 | backend — product chat endpoint (client-side messages v1, artifact context) | d4c0f74 |
| T6 | S4,D2 | backend — change pipeline: agent edit -> new artifact version -> PDF renders latest | d4c0f74 |
| T7 | S4,S5 | frontend — wire product chat to T5/T6; viewer refreshes on new version | da35f25 |
| T8 | all | verification — frontend build, backend regression, live flow check | — (see L7) |

## Log

- **L1 (user, verbatim)**: «Okey no me acordaba, entonces lo que necesito es lo siguiente, en el front ahora en el mismo chat esta todo junto y no me gusta la division, quiero que rediseñes las investigaciones por un lado, que en ese mismo chat envies a realizar el artifact pero que el artefacto no aparezca en el mismo chat si no que haya otra pestaña/seccion dentro de la misma pagina para los productos, mi idea es que una vez que esta el producto realizado aparezca la mitad de la pestaña el producto y la otra mitad un chat para hablar con un agente y poder preguntarle o mismo decirle si quiero cambiar algo y que lo haga, de momento tengo esos requerimientos, cualquier duda preguntame»
- **L2 (work)**: frontend mapped (explorer): single-page app, no router; `App.tsx` (~660 lines) holds all state; `ChatView.tsx` renders research + executor + product panels interleaved in one chat stream; drawers overlay for brief/gate-2; `GET /executor-jobs/{id}/product` exists in backend but is never called by the frontend; `POST /chat` is the existing conversational endpoint; styling = plain global CSS (`index.css` tokens + `App.css`). Design directions written to `design/research-product-tabs/` (01-split-exacto.html, 02-productos-cards.html, 03-foco-producto.html).
- **L3 (user, decisions via questionnaire)**: «Chat real que modifica el producto» (S4); «Visor de PDF embebido» (S5); «Tabs arriba» (S6).
- **L4 (user, verbatim)**: «Perfecto me encanta el diseño, te pido tambien si le cambias el diseño visual tipos el tema y los colores, quiero una tonalidad verde marino con beige y intenta hacerlo un poco mas interactivo ponele mas onda» — layout approved; visual restyle to verde marino + beige with real interactivity. All three artboards rewritten in place with the new palette and working interactions (composer replies, PDF page navigation, gate-2 approve/reject state changes, split-view overlay, toasts); `prefers-reduced-motion` respected.
- **L5 (user, verbatim)**: «Me gusta, implementalo asi de momento, no te olvides de agregar igualmente las funciones para eliminar la conversacion la papelera etc» — design approved, implementation authorized; the redesign MUST keep all existing conversation management (delete conversation, trash/papelera with restore and permanent delete) working. Agent revision: D3 changed to client-side messages for v1 (no migration).
- **L6 (work)**: frontend worker (my033jgw-2-no5p) completed T2/T3/T4/T7-UI + palette: build exit 0, lint exit 0, `Sidebar.tsx` untouched (L5 flows intact), new components ProductsTab/ProductSplitView/ProductChat + product.ts. Committed on `feat/ui-research-product-tabs`: `459ccbb` (docs: feature doc + artboards) and `da35f25` (frontend unit, ~738 changed lines + 4 new files). Slice boundary note: cumulative authored diff vs `origin/main` spans 56 commits (54 pre-existing); delivery shape is decided at publish time, not here. Backend worker (my033jh1-3-pohn) running T5/T6.
- **L7 (work)**: backend worker (my033jh1-3-pohn) completed T5/T6 + freshness: new `POST /executor-jobs/{job_id}/product-chat` (owner-scoped, 400/401/404/409/500), change pipeline validates fenced-JSON artifact against the assemble_product shape and inserts a new `executor_artifact_versions` row (no migration, no agent-side change — reuses the backend's LangGraph `app.state.graph`); `GET .../product` now renders the LATEST version (new repo fn `get_latest_executor_artifact_version`). Tests: 24 new + related 110 focused passed; full regression 478 passed (baseline 454 + 24). Committed `d4c0f74`. Incident: the long-running backend process (job-2) predated the new code (product-chat answered 404); stopped it and restarted as job-6 (`uvicorn app.main:app --port 8000`); live smoke after restart: health OK, product-chat unauth -> 401 (route + auth gate live), frontend 200, agent healthy. Known v1 degradations (accepted): artifacts > 24000 chars serialized are question-only with honest refusal of changes; ephemeral checkpointer threads accumulate one chain per turn.