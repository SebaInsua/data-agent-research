# Local Dev Runbook

How to bring up the full local stack for manual testing on Windows (Git Bash + Docker Desktop).
Verified 2026-12-20. Read this file and follow it in order — no investigation needed.

## Services overview

| Service        | URL                        | How it runs                                  |
| -------------- | -------------------------- | -------------------------------------------- |
| Frontend       | http://localhost:5173      | Vite dev server (`npm run dev`)              |
| Backend API    | http://localhost:8000      | uvicorn `app.main:app`                       |
| Agent API      | http://localhost:8001      | **`python run_dev.py`** (see step 4 — raw uvicorn fails on Windows) |
| SearXNG        | http://localhost:8081      | Docker container `agent-searxng-1`           |
| Postgres (app) | localhost:5432             | Local Windows service, DB `data_agent`       |
| Postgres (test)| 127.0.0.1:5433             | Docker `data-agent-test-postgres-01`, DB `test_research` |

Start order: Docker → Postgres → SearXNG → backend → agent → frontend.

## Step 0 — Docker Desktop

If Docker is not running, start Docker Desktop (see `iniciar-docker.sh` for the PowerShell
sequence) and wait until `docker version` responds.

## Step 1 — Postgres

Two listeners coexist; both must be up:

- **App DB (agent + backend)**: local Windows service listening on `:5432`. The agent reads
  `DATABASE_URL` from `agent/.env` (via `app.core.config.get_settings()`, pydantic `BaseSettings`,
  `env_file=BASE_DIR/.env`). Current value points at `localhost:5432/data_agent`.
- **Test DB**: docker container `data-agent-test-postgres-01` on `127.0.0.1:5433`
  (DB `test_research`; used only with `APP_ENV=testing` + `DATA_AGENT_TEST_DATABASE_URL`).

Verify:

```bash
netstat -ano | findstr LISTENING | findstr ":5432 :5433"
docker ps --format "{{.Names}}\t{{.Status}}"   # postgres + searxng containers Up
```

Migrations in `migrations/` are applied **manually by the human** with `psql.exe` + `$env:DATABASE_URL`.
Never run them automatically.

## Step 2 — SearXNG

Container `agent-searxng-1` serves search on **port 8081** (`0.0.0.0:8081->8080/tcp`).

```bash
docker start agent-searxng-1   # if not running
curl -s "http://localhost:8081/search?q=test&format=json" | head -c 80
```

Notes:

- **`:8080` is NOT SearXNG** — it is the Strata model server (`serve.server --engine strata`).
  The adapter (`agent/app/services/research/trailsearch_adapter.py`) uses `http://localhost:8081`
  (override: `TRAILSEARCH_SEARXNG_URL`).
- Engine config lives inside the container at `/etc/searxng/settings.yml` (docker volume).
  `wikipedia` and `mojito` are **disabled** there (2026-12-20): they returned unrelated junk
  (Gmail/sign-in pages, Reddit/Xbox) and contaminated the merged result set. `google`,
  `duckduckgo` and `qwant` are **disabled** (2026-12-21, feature searxng-evidence-quality T2):
  they returned 0 results for every probed query (complex and simple) — consistently
  rate-limited from this host — so disabling them stops SearXNG waiting on their timeouts.
  Healthy engines observed: bing (without `language=es`), brave, startpage, mojeek. The adapter
  sends only `q` + `format=json` (no `language`), so the bing+`language=es` → 0 issue does not
  affect the real flow. Irrelevant results that survive the engines are filtered by the research
  adapter's relevance filter (quoted-subject overlap).
- Config changes: edit a copy, `docker cp` it in, `docker restart agent-searxng-1`. Keep a backup.
  The config lives in the container, so a fresh `docker compose up` (recreate) resets it; re-apply
  the tuned `settings.yml` after a recreate.

## Step 3 — Backend API (:8000)

```bash
cd backend && PYTHONIOENCODING=utf-8 .venv/Scripts/uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

- Config from `backend/.env`; `DATA_AGENT_URL` default is `http://localhost:8001`
  (`backend/app/core/config.py:14`) — the backend dispatches research jobs to the agent.
- Health: `curl -s http://localhost:8000/health` → `{"status":"ok","application":"OfficeFlow AI"}`.

## Step 4 — Agent API (:8001) — MUST use run_dev.py

```bash
cd agent && PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe run_dev.py
```

Port 8001 is hardcoded in `run_dev.py`. **Do not launch with raw uvicorn**:

- uvicorn >= 0.36 forces `ProactorEventLoop` on Windows, and psycopg async cannot run on it.
  Symptom: startup dies with `psycopg_pool.PoolTimeout: pool initialization incomplete after 10 sec`
  (real error: `InterfaceError - Psycopg cannot use the 'ProactorEventLoop'`).
- `run_dev.py` sets `WindowsSelectorEventLoopPolicy` and drives `Server.serve()` with its own
  `asyncio.run()`, so the selector policy applies.
- Health: `curl -s http://localhost:8001/health` → `{"service":"agent","status":"healthy"}`.

## Step 5 — Frontend (:5173)

```bash
cd frontend && npm run dev
```

- Open **http://localhost:5173**. Vite binds to `[::1]:5173` (IPv6); `curl http://127.0.0.1:5173`
  fails with 000 while `http://localhost:5173` returns 200 — that is normal, not a crash.
- API base: `VITE_API_URL` env, default `http://localhost:8000` (`frontend/src/App.tsx:8`).

## Web search providers (opt-in Tavily/Exa)

The research agent searches SearXNG+bing by default. Tavily and Exa can be added as
extra providers (feature `evidence-sources-v2`) behind opt-in flags with a monthly
query budget; SearXNG remains the fallback. Put the keys in `agent/.env` (never commit):

```bash
TAVILY_API_KEY=<tu clave de Tavily>  # Tavily dashboard
EXA_API_KEY=<tu clave de Exa>       # Exa dashboard
RESEARCH_USE_TAVILY=true       # opt-in flag (default: off)
RESEARCH_USE_EXA=true          # opt-in flag (default: off)
# Optional budget overrides (defaults: 900 queries/month per provider):
# RESEARCH_TAVILY_MONTHLY_BUDGET=900
# RESEARCH_EXA_MONTHLY_BUDGET=900
# RESEARCH_SEARCH_BUDGET_FILE=agent/data/search_budget.json
```

Usage is counted per month in `agent/data/search_budget.json`; when a provider's
budget is exhausted it is skipped and the search falls back to SearXNG only.
Restart the agent after changing these flags (no hot-reload).

## Social listening (HN Algolia + Reddit)

The research agent collects social-demand evidence via real-data connectors
(feature `evidence-sources-v2`). Hacker News needs no key and runs by default;
Reddit is opt-in via OAuth app credentials.

- **Hacker News (Algolia API)** — free, no key, runs automatically when
  `use_data_connectors` is true. Note: HN is an English/tech community, so
  Spanish niche queries often return zero stories (reported as "no signal").
- **Reddit** — opt-in. Create a Reddit app (https://www.reddit.com/prefs/apps),
  then put the credentials in `agent/.env` (never commit):

```bash
REDDIT_ENABLED=true          # opt-in flag (default: off)
REDDIT_CLIENT_ID=<tu client id de Reddit>
REDDIT_CLIENT_SECRET=<tu client secret de Reddit>
```

Without these, the Reddit connector is disabled and contributes no evidence
(intentional, not a failure). Restart the agent after changing these (no hot-reload).

## Full health check (one command)

```bash
curl -s http://localhost:8000/health; echo; \
curl -s http://localhost:8001/health; echo; \
curl -s -o /dev/null -w "frontend %{http_code}\n" http://localhost:5173/; \
curl -s -o /dev/null -w "searxng %{http_code}\n" "http://localhost:8081/search?q=test&format=json"
```

Expected: backend `{"status":"ok",...}`, agent `{"service":"agent","status":"healthy"}`,
frontend `200`, searxng `200`.

## Manual test flow

Open http://localhost:5173, fill the research form (market, target segment, objective, geography),
submit. The form now clears only after a successful POST (R2-002 fix). Search results come from
SearXNG (relevant engines only), Trends signals from pytrends (installed, 4.9.2, in
`agent/requirements.txt`), and validation outcomes persist via migration 005.

## Common pitfalls

- **Agent PoolTimeout with a reachable DB** → you launched raw uvicorn; use `run_dev.py` (step 4).
- **frontend curl 000 on 127.0.0.1** → IPv6 bind; use `localhost` (step 5).
- **Junk search results** → check SearXNG engine config (step 2); probe engine-by-engine with
  `&engines=<name>` to isolate.
- **`UnicodeEncodeError: 'charmap' codec` printing non-ASCII** → prefix commands with
  `PYTHONIOENCODING=utf-8`.
- **Git Bash path mangling with `docker exec`** → use `docker exec <c> sh -c "..."` or
  `MSYS_NO_PATHCONV=1`; bash `/tmp` maps to `C:\Users\<user>\AppData\Local\Temp\<session>\`.
- **Do not read `.env*` files** (agent/backend) — security policy blocks them. Diagnose via the
  app's own `get_settings()` and print the DSN with the password masked.

## Teardown

Stop the three background servers (backend, agent, frontend). Leave the Postgres service and the
SearXNG container running (they are shared infrastructure).