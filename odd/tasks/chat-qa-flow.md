# chat-qa-flow — chat Q&A + UI fixes

Post-redesign feedback fixes: chat input becomes Q&A via the existing `/chat` endpoint (no forced file attachment), export button usable, folder-create button discoverable. Image paste deferred (backend rejects non-CSV/XLSX; needs a vision feature).

## Specs

- S1 (user, verbatim): «el boton de Exportar.md no me deja apretarlo». The export button must be usable: not hidden on small screens, clear state when there is nothing to export.
- S2 (user, verbatim): «despues no veo un boton para crear una carpeta, yo agregaria un simbolo de + en donde dice sin carpeta para poder crearla». Folder creation must have a visible, discoverable affordance (a styled **+**).
- S3 (user, verbatim): «en este momento si yo mando un mensaje me pide adjuntar al menos un archivo para enviar una tarea, eso creo que quedo de la funcionalidad anterior al proyecto, hay que cambiarlo necesito poder hacerle preguntas puntuales sobre la investigacion y que me pueda responder». Chat input sends Q&A messages through `POST /chat` (backend persists user+assistant messages and runs the agent graph); no file requirement. The CSV/XLSX task flow (`/jobs`) stays reachable only when files are attached (opt-in), preserving the previous feature without forcing it.
- S4 (user, verbatim): «tambien me gustaria poder pegar imagenes al chat y que las reciba y analice, obviamente eso lo podemos dejar para mas adelante si es muy complejo». DEFERRED by evidence: `backend/app/services/file_service.py:18` allows only `.csv`/`.xlsx`; `/chat` accepts no attachments. Requires a new backend+agent vision feature; not in this change.

## Frozen context (from exploration, task mxwm241f-5-4kb7)

- `POST /chat` (`backend/app/api/routes/chat.py:15-27`): auth + `{message: str (min 1, non-blank), thread_id: UUID}`; creates conversation when UUID is new with title `message[:60]` (`chat_service.py`), saves user message, invokes LangGraph agent, saves assistant reply. Response: `{message_received, thread_id, status, response}` (`backend/app/schemas/chat.py`).
- Frontend never called `/chat` (zero grep matches); every send went through `/jobs` requiring `file_ids` (`App.tsx:272`, `schemas/job.py:10` min_length=1).
- Export button: disabled when `messages.length === 0` (`ChatView.tsx:61`); hidden ≤480px via `App.css:1252-1255` (`.chat-header-right .header-button:not(.accent) { display: none }`); no desktop CSS blocker.
- Folder create exists but is a faint transparent "+" (`Sidebar.tsx:231-236`, toolbar header says "Conversaciones"; `App.css:119-133` low contrast).

## Tasks

| ID | Specs | Route | Commit |
|---|---|---|---|
| T1 | S3 | inline | 4c9fa0b |
| T2 | S1 | inline | 4c9fa0b |
| T3 | S2 | inline | 4c9fa0b |
| T4 | all (verify build+lint, commit, assess) | inline | 4c9fa0b |
| T5 | S4 image paste | — | dropped (deferred: backend rejects images; needs vision feature) |

## Log

L4 (user, verbatim, password redacted for security): «Intente mandar un mensaje y dice el servicio de ia no esta disponible, mejoras de visual: el boton de escribi tu instruccion deberia estar fijo y anclarse abajo unicamente cuando baje del todo, tambien la parte de papelera y cerrar sesion deberia estar fijo. Otra consulta el boton de exportar .md que uso tendria ? Se me cerro la sesion en medio de que estaba probando cosas, te pido que me hagas un usuario con estas credenciales que me quede para siempre para entrar, email: sebonbonobon@gmail.com password: [redacted]»

L4 actions: (a) AI-service diagnosis — /chat → backend LangGraph → llm_service → Ollama http://localhost:11434 ConnectionError (Ollama not installed on this PC; explorer mxwo14hh-8-2h3w confirmed agent has no chat endpoint, research jobs are LLM-free, agent LLM also targets Ollama 192.168.0.116); fix route is a user decision (install Ollama here / point to second PC / swap to external provider). (b) Visual anchors — .chat-container height:100vh (only .messages scrolls, input fixed at bottom) + .sidebar-footer sticky; commit e04f219; build+lint clean. (c) Token TTL — decoded issued JWT confirmed effective TTL 60 min (exp-iat=3600s); config.py default raised to 43200 (30 days); backend restarted; new TTL to be verified empirically. (d) User sebonbonobon@gmail.com created: register 201 (id c42f7f8a-0206-4bc7-94ce-9d7b7d6ecfb5), login 200 with token.

L5 (user decision — Strata route): user asked whether Strata could replace Ollama ("no se puede usar strata si o si tiene que ser ollama ?"). Evidence: RUNBOOK.md:55 (:8080 = Strata model server) + docs/guia-strata-vs-tintero-qwen4.md (Strata is OpenAI-compatible). Strata runs on this PC and was tested live: POST :8080/v1/chat/completions with model qwen4-35b-a3b-gsq-rco-iq3_xxs returned a completion (~135 tok/s prompt; note: Windows curl needs ASCII-only bodies — backend requests sends UTF-8 correctly). Backend code: llm_service._normalize maps OpenAI choices/usage to the Ollama shape nodes.py expects (Ollama passthrough unchanged); commit 9ba99f6, 278 tests pass (2 new: normalization + passthrough guard). User edits backend/.env himself (policy blocks agent .env access): OLLAMA_URL=http://localhost:8080/v1/chat/completions, OLLAMA_MODEL=qwen4-35b-a3b-gsq-rco-iq3_xxs. Pending: backend restart + /chat e2e test.

L6 (e2e verification + RDD assess): user edited backend/.env (OLLAMA_URL=http://localhost:8080/v1/chat/completions, OLLAMA_MODEL=qwen4-35b-a3b-gsq-rco-iq3_xxs); backend restarted (job-5). POST /chat with a live token → HTTP 200, status completed, real Strata response through the graph ("Data research is the systematic process of collecting, analyzing, and interpreting data..."). Chat Q&A works end-to-end. RDD assess for range 4c9fa0b..HEAD (5 paths, 114 lines: layout e04f219, TTL 14dd1ce, LLM normalization 9ba99f6, docs 2c42609): risk medium, reviewDue false (under_budget); writer self-verification stands: 278 backend tests green (2 new pin both response shapes), e2e 200, TTL empirically 43200 min, frontend build+lint clean.

L3 (verification + native review, RDD on): Independent verifier (mxwma3u6-6-6eva): S1/S2/S3 covered, contract shape matches ChatRequest/ChatResponse, no regressions (4 files, +54/-19), build+lint exit 0; 1 advisory (setSelectedFiles([]) after task submit — opt-in reading, parent kept). Native review of 4c9fa0b (base 2ca4856, committed-only, untracked excluded): lineage review-3dc607156fac6e16, closed, native-approved-acknowledgement, authority burned; 2 reviewer runs (readability, reliability); 1 non-blocking advisory R3-001 (optimistic user message persists after a failed send; retry can duplicate it) — left as follow-up per review guidance. Feature COMPLETE; delivery remains a user decision.

L2 (implementation + verification): T1-T4 complete, committed 4c9fa0b on feat/researchflow-redesign. sendMessage routes chat-mode sends to POST /chat {thread_id, message} (append assistant data.response; task mode with attached files keeps /jobs). Welcome/hints updated (mode-aware). Export button: tooltip when empty, visible ≤480px (compact). Folder toolbar header → "Carpetas", styled .folder-create "+". Parent-observed: npm run build exit 0, npm run lint exit 0. S4 deferred per evidence (file_service.py:18 allows only .csv/.xlsx; /chat takes no attachments).

L1 (user, verbatim): «Bien el diseño esta correcto, el boton de Exportar.md no me deja apretarlo, despues no veo un boton para crear una carpeta, yo agregaria un simbolo de + en donde dice sin carpeta para poder crearla, despues tenemos que buscarle una funcion a la parte de escribir instruccion, en este momento si yo mando un mensaje me pide adjuntar al menos un archivo para enviar una tarea, eso creo que quedo de la funcionalidad anterior al proyecto, hay que cambiarlo necesito poder hacerle preguntas puntuales sobre la investigacion y que me pueda responder, tambien me gustaria poder pegar imagenes al chat y que las reciba y analice, obviamente eso lo podemos dejar para mas adelante si es muy complejo, revisa todo lo que te propuse y corregime si estoy equivocado con alguna de mis conclusiones o si algo no se puede hacer o si tenes alguna idea mejor podes comentarla sin problema»