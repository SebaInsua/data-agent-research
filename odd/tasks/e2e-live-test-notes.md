# E2E live test notes — 2026-12-24

Operational run of the local stack: stack bring-up → throwaway auth → live research job →
executor job (still running at handoff). No source/config edits were made.

## Stack status (observed)

| Service | URL | Health answer | Log (Git Bash `$TEMP`, = `C:\Users\sebas\AppData\Local\Temp\gphmZsSV\ga4OBxgy\`) |
| --- | --- | --- | --- |
| Backend | http://localhost:8000 | 200 `{"status":"ok","application":"OfficeFlow AI"}` | `e2e-backend.log` |
| Agent | http://localhost:8001 | 200 `{"service":"agent","status":"healthy"}` | `e2e-agent.log` |
| Frontend | http://localhost:5173 | 200 (Vite v8.4.0) | `e2e-frontend.log` |
| Postgres (app DB) | localhost:5432 | LISTENING (pre-existing, untouched) | — |
| SearXNG | :8081 (runbook) / :8080 (compose file) | **DOWN** — Docker daemon not running | — |

How they were started (all detached with `nohup ... & disown`, per RUNBOOK.md):
- Backend: `cd backend && PYTHONIOENCODING=utf-8 .venv/Scripts/uvicorn.exe app.main:app --host 127.0.0.1 --port 8000`
- Agent: `cd agent && PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe run_dev.py`
  (RUNBOOK.md: raw uvicorn fails on Windows — psycopg needs the SelectorEventLoop; port 8001 hardcoded in `run_dev.py`)
- Frontend: `cd frontend && npm run dev`

## Docker / SearXNG

`docker compose up -d` failed: `failed to connect to the docker API at
npipe:////./pipe/dockerDesktopLinuxEngine ... the daemon is running: open //./pipe/dockerDesktopLinuxEngine:
The system cannot find the file specified` (Docker Desktop not running). Not attempted to be fixed —
search degraded gracefully (see below). Note: `agent/searxng-compose.yml` maps searxng to
`8080:8080`, while RUNBOOK.md documents the tuned container on `8081` (`agent-searxng-1`) because
`:8080` is the Strata model server. If the compose stack is ever brought up, resolve that collision
and re-apply the tuned `settings.yml` after a recreate.

## LLM reachability (probed without credentials)

- **Research LLM (Ollama)**: effective config from `agent/app/core/config.py` defaults:
  `OLLAMA_URL=http://192.168.0.116:11434/api/chat`, model `qwen3.5-9b:32k`.
  `curl http://192.168.0.116:11434/api/tags` → **UNREACHABLE** (http_code=000 after 10s timeout).
- **Executor LLM (Strata)**: `EXECUTOR_LLM_BASE_URL=http://127.0.0.1:8080/v1`,
  model `qwen4-35b-a3b-gsq-rco-iq3_xxs`. `curl http://127.0.0.1:8080/v1/models` → **REACHABLE**,
  model present with status `loaded` (context 131072).

## Test account

Registered via `POST /auth/register` + `POST /auth/login` (throwaway, generated for this test):
- Email: `e2e-326c7fc290@testhost.dev` (password intentionally not recorded here; min 8 chars enforced)
- Note: the task's suggested `@test.local` domain is rejected by pydantic `EmailStr`
  ("special-use or reserved name"), so a neutral domain was used.
- Bearer token kept at `$TEMP/e2e_token.txt` (scratch, outside the repo).

## Research job — SETTLED

- Job id: `f365ab61-96a8-4e1d-8e13-5054f1de78c9` (conversation `97b1e81a-4ecb-4a53-8ae0-431acde5dfcf`)
- Submitted with `objective` = «Guía práctica de panadería casera para principiantes: masas,
  amasado, horneado y conservación», `language=es`, `research_type=market_validation`;
  `market`/`target_segment` derived from the topic (schema has no free `topic` field:
  market 2..200, target_segment 2..200, objective 5..1000).
- **Final status: `review_required`** after ~1 minute (attempt 1 `succeeded`), artifact version 1,
  `report_status=completed_with_warnings`. `resource_request.items` = `[]` (no HITL pause).
- Report: 8 evidence items, 0 candidates, 5 limitations (competition/problems coverage gaps,
  3 search errors). Executive summary: «Investigación preliminar con 8 evidencias. Existen
  limitaciones que requieren revisión.»
- Degraded inputs are visible: all TrailSearch (SearXNG) queries failed with
  "All connection attempts failed" (SearXNG down); research still settled via fallback evidence.
- Full status payload cached at `$TEMP/e2e_research_final.json`.

## Executor job — STILL EXECUTING at handoff (not settled)

- Job id: `9fd41fb7-6cd7-44ab-b0a8-42afb5118fc0` (same conversation)
- Brief: the agent's own `executor_brief` from the research report, with
  `concept.title_stem` filled from the delegated topic (the agent emitted it empty, which
  `brief_loader` rejects; everything else kept as the agent produced it).
- **Status at 20:57:44 (~18.3 min after attempt start 20:39:26): `executing`**, attempt 1 `running`,
  no error_message, no errors/warnings in the agent log for this execution.
  Polling cap (~12 min, extended to ~18 min trying to catch the executor's documented 15-min
  deadline settle) was exceeded → reported as-is, completion NOT fabricated.
- Agent execution id: `4753a209-9a45-433b-8846-24730237e20b`
  (backend lazy-sync polls `GET /v1/executor-executions/{id}`; the endpoint itself needs the
  agent's own bearer credential, which lives in backend/.env — not read).
- Once settled, the artifact will be at: `GET /executor-jobs/{job_id}` → `result`
  (`executor_artifact_versions` row, `product_jsonb`); sellable PDF via
  `GET /executor-jobs/{job_id}/product`; ZIP bundle via `GET /executor-jobs/{job_id}/product-bundle`.
- To re-poll: `curl -H "Authorization: Bearer <token from $TEMP/e2e_token.txt>"
  http://localhost:8000/executor-jobs/9fd41fb7-6cd7-44ab-b0a8-42afb5118fc0` until
  status ∈ {review_required, approved, rejected, failed, cancelled}.

## Errors / blocks

1. Docker daemon down → SearXNG unavailable → research ran degraded (completed_with_warnings).
2. Ollama (research LLM, remote PC 192.168.0.116) unreachable → research still settled with warnings.
3. Executor job exceeded the polling cap while still `executing` — no failure observed, but no
   artifact yet; product visual review must wait for the job to settle.
4. Scratch outside the repo (do not commit): `$TEMP/e2e_token.txt`, `$TEMP/e2e_conversation.txt`,
   `$TEMP/e2e_research_job.txt`, `$TEMP/e2e_executor_job.txt`, `$TEMP/e2e_research_final.json`,
   `$TEMP/e2e_executor_final.json`, and the three service logs above.

Services were left running at handoff (backend, agent, frontend). Pre-existing dirty files in the
working tree were not touched.

---

# Follow-up (21:00–21:40) — credential recovery + executor job wait

## 1. API access recovery

- The original account's password is **unrecoverable**: it was generated in-process during
  registration and never echoed or persisted; the token file `$TEMP/e2e_token.txt` was later
  deleted from temp (verified absent).
- Per instructions, a NEW throwaway account was registered: **`e2e-89e35080d0@testhost.dev`**
  (register 201, login 200, token 188 chars, exp ~30 days). Token/email saved to
  `C:/Users/sebas/AppData/Local/Temp/e2e-parent/token.txt` and `email.txt`.
- The parent's own `poll.sh` (run 21:07) registered `e2e-022558f0@testhost.dev` and also got the
  same 404 — both throwaway accounts are non-owners.
- **Blocker**: `GET /executor-jobs/9fd41fb7-…` is owner-scoped via conversation binding; job
  `9fd41fb7` belongs to the original account (`e2e-326c7fc290@testhost.dev`, user
  `9bc31ef0-…`), whose credentials cannot be recovered. Any non-owner token → 404
  `No se encontró la conversación o no pertenece al usuario.`

## 2. Executor job 9fd41fb7 — settled on the AGENT side, stalled on the BACKEND side

Read-only DB diagnostics (runbook-sanctioned `get_settings()` pattern, no `.env` read):

- Backend DB: `executor_jobs` = **`executing`**, `current_version` NULL, updated_at 20:39:26;
  **0 rows** in `executor_artifact_versions`.
- Agent DB (`agent.executor_executions`): execution `4753a209-…` = **`succeeded`**, ended
  **21:05:58**, `result_body` present, `error_code` NULL. Its `deadline_at` was 20:54:24 (expired),
  yet it still succeeded with a result.
- Root cause of the stall: the backend's background poller stopped hitting the agent at **~21:02**
  (agent log's final access line), **3 minutes before** the execution succeeded. The backend never
  persisted the result. The only remaining finalization trigger is lazy sync on an owner-scoped GET,
  which needs the unrecoverable original token.
- Agent log capture: zero non-access log lines exist for this execution (the executor graph logs
  nothing per node); last agent log write 21:02.

## 3. Product artifact — extracted (read-only)

- The product exists ONLY in `agent.executor_executions.result_body` (expiry ~7 days post-terminal,
  i.e. ~2027-01-01). Backend `/product` and `/product-bundle` routes would 409 for anyone because
  there is no backend artifact row.
- Extracted read-only to `C:/Users/sebas/AppData/Local/Temp/e2e-parent/product-result.json`
  (173,287 bytes): `spec.title` = «Guía práctica de panadería casera para principiantes: masas,
  amasado, horneado y conservación», 22 content sections, `errors: []`, 5 warnings (carried from the
  degraded research), media_plan + bonus_plan (checklist) present.
- `job-final.json` in the same directory holds the full evidence envelope (explicitly NOT an API
  response).

## 4. Open decision (parent)

The backend job cannot be finalized through the API without one of:
1. A human DB ownership fix (rebind the job's conversation to a recoverable account, e.g.
   `e2e-89e35080d0@testhost.dev` / user `c7a05714-…`) — an owner GET then triggers lazy sync and
   finalizes the job (artifact row + PDF/bundle routes).
2. A fresh end-to-end run (research + executor) under a recoverable account — new work.
3. Accept the extracted JSON artifact (`product-result.json`) for review and leave the backend job
   stalled; note the agent-side result expires ~2027-01-01.

Services all remained running at the end of the follow-up (backend PID 18384, agent PID 8880,
frontend PID 2356).

---

# Run 2 (21:50–22:15) — fresh end-to-end under the recoverable account

Account: `e2e-89e35080d0@testhost.dev` (token reused from `e2e-parent/token.txt`; register 201 /
login 200 happened in the earlier follow-up). Old stalled job `9fd41fb7-…` was left untouched;
no DB mutations were performed.

## Research job

- Conversation: `5ce6cc7e-0b86-4dc7-9919-25c0e0aabd71` ("E2E run 2 - guia fotografia digital")
- Topic: «Guía práctica de fotografía digital para principiantes: exposición, composición, luz y
  edición básica» (distinct from run 1's bakery topic, per parent request for comparability)
- Research job: `ef6558eb-7676-4ab0-878b-91cc7494ad01` → settled `review_required` in ~24 s
  (attempt 1 succeeded; version 1)
- **report_status: `completed`** (vs run 1's `completed_with_warnings`), 47 evidence items,
  1 candidate, 1 limitation, `resource_request.items=[]` — search quality markedly better than
  run 1 (47 vs 8 evidence) even with SearXNG still down (Docker daemon off)
- Deviation: `executor_brief.concept.title_stem` came back as contaminated junk
  (`"fotografia principiante ailin boleggi ho"`), not empty; per the run-1 pattern it was
  replaced with the topic string before creating the executor job

## Executor job

- Executor job: `c477b0d6-7259-415d-a700-0c3c0807bd68` → `executing` 21:51:33
- Agent execution id: `70e2a363-f17f-4fde-a5d7-7374edf3fb2d` → attempt 1 `succeeded`
  22:13:53 (~22.3 min), error none
- Finalized `review_required`, artifact `8d536c43-a75c-49f0-9d9b-787b9e773922` version 1,
  report_status `completed_with_warnings` (1 warning: scores measure research quality, not
  commercial demand); product: 20 content sections, `errors: []`, title = topic string
- **Finalization path (evidence-based)**: the backend's bounded poller performed the final persist.
  Agent log shows backend GETs of the execution until exactly 22:13:53.38 (completion instant) and
  NO agent call after the owner GET at 22:13:56 — so the owner GET read an already-finalized row;
  the lazy-sync-on-owner-GET trigger was not what persisted it. The job still settled correctly
  because the poller's last sync caught the succeeded execution (~22.3 min poller life, consistent
  with run 1's ~23 min).

## Product confirmation (owner-scoped, no body downloads)

- `GET /executor-jobs/c477b0d6-…/product`: **200**, content-length **1,231,909**,
  `application/pdf`, filename derived from the topic (HEAD returns 405 — method not allowed;
  body was closed without download)
- `GET /executor-jobs/c477b0d6-…/product-bundle-files`: manifest saved to
  `e2e-parent/bundle-manifest-2.json` — **13 files**: `producto.pdf` (1.23 MB), 10 section images,
  `bonuses/checklist.pdf` (3,209 B), `README.txt` (414 B)
- Final job JSON: `e2e-parent/job-final-2.json`

## Comparison vs run 1

| | Run 1 (bakery) | Run 2 (photography) |
| --- | --- | --- |
| Research report_status | completed_with_warnings (5 limitations) | completed (1 limitation) |
| Evidence / candidates | 8 / 0 | 47 / 1 |
| title_stem | empty → filled from topic | junk → replaced with topic |
| Executor duration | ~26 min (succeeded but backend never persisted) | ~22.3 min (persisted, finalized) |
| Product warnings | 5 | 1 |
| Artifact | only in agent DB (poller missed it) | backend artifact v1 + PDF + bundle |

Services remained running at the end of run 2 (backend :8000, agent :8001, frontend :5173).