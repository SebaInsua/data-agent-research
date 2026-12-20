# candidate-history

Scored candidate history and approve/reject feedback loop (backlog B8+B6 from `odd/tasks/research-quality.md`). Builds on sellability-scoring (candidates in report blob) and the backend job lifecycle.

## Specs

- **S1**: "B8 — Scored candidate history: store scored candidates across research runs (builds on `research_executions`) to compare and track trends; the deepen-research button already points this way." (verbatim, backlog B8)
- **S2**: "B6 — Feedback loop on approve/reject: persist the existing approve/reject endpoint decisions and re-weight the evaluator from them (rejected cases teach which niches/query templates fail)." (verbatim, backlog B6)

## Verified environment facts (explorer map + parent checks, 2026-12-20)

- Backend tests runnable here: `cd backend && python -m pytest tests` collects 168; test_research_job_migration.py + test_research_job_repository.py pass (55).
- `research_decisions` table exists (backend migrations/002:166-196) with `create_research_decision` + prechecks (repository:1110-1184) but NO HTTP route calls it — only tests.
- Approve/reject: `PATCH /research-jobs/{job_id}/status` (routes/research_jobs.py:252) → CAS update on `research_jobs.status` (repository:231-274); accepted statuses approved/rejected from review_required (schemas/research_job.py:107).
- Report ingestion: poller → `sync_research_job_with_agent` → `atomic_finalize_attempt_result` (repository:851) writes `research_artifact_versions.report_jsonb` (immutable trigger); candidates already travel inside the result blob (report.py).
- Agent store: `agent.research_executions` (migrations/003 + 004); no candidate rows. Next migrations: agent/migrations/005_* and/or backend/migrations/004_*.
- `research_job_fixed.py` is a parallel schema copy NOT imported by routes/service (dirt; P-block candidate).

## Design (orchestrator, 2026-12-20)

T1 (B8): new backend table `research_candidates` (backend/migrations/004_add_research_candidates.sql): job_id FK research_jobs, execution_id, marketplace, title_stem, price, currency, sales_count, reviews_count, sellability, validated_marketplaces, multi_marketplace_validated, evidence_urls_jsonb, created_at; unique (job_id, marketplace, title_stem) upsert-safe. Repository `store_research_candidates(job_id, execution_id, candidates)`; hook in `atomic_finalize_attempt_result` (or sync service) reading report["candidates"]; additive — report blob unchanged. Tests: migration + repository + finalize integration.
T2 (B6a): wire `create_research_decision` into the status endpoint: when PATCH /status accepts approved/rejected, also persist a research_decisions row (reuse existing repository function + its prechecks; keep CAS semantics; 409/422 mapping unchanged). Tests: routes + repository decision persistence.
T3 (B6b): evaluator re-weight from decisions: continuation request gains optional additive `prior_decisions` (list of {decision, niche/market hints}); agent planner/evaluator reads them from state when present and adjusts (rejected → deprioritize matching niches/query templates; deterministic, documented). Agent-side contract additive only. Tests: agent continuation payload + evaluator adjustment.

Order: T1 → T2 → T3 sequentially in one writer (dependent deliveries), backend first then agent. Branch feat/candidate-history chained from demand-signals HEAD.

## Tasks

- T1 | S1 | candidate-persistence | resolved | backend migration 004 + repository upsert `store_research_candidates` + best-effort finalize hook + tests. Route: single writer. Commit: `9d5c405`. Deviation accepted: job_id is UUID (research_jobs.id), not bigint as spec'd; fail-if-exists dialect per spec.
- T2 | S2 | decision-wiring | resolved | create_research_decision wired into PATCH /status post-CAS (precheck accepts job_status == decision); status update never rolled back on persistence failure. Route: same writer. Commit: `9d5c405`.
- T3 | S2 | evaluator-reweight | resolved | prior_decisions wire (backend continuation, limit 20 cap 50, newest-first) → main.py ALLOWLIST → state.py declaration → evaluator ×0.7 per rejected matching market, clamp 0-10, additive clause; end-to-end graph test. Route: same writer. Commit: `fe9fc9b`. Backend suite 184 passed; agent suite 228 passed / 34 skipped / 0 failed.

## Log

- **L1**: Program authorization "Segui hasta resolver todos" (2026-12-20); step 3 of the backlog program. Explorer map of backend lifecycle incorporated above.
- **L2** (2026-12-20): T1+T2 committed as `9d5c405` (904 lines, 8 files, ~620 tests); T3 committed as `fe9fc9b` (375 lines, 4 files). Slice boundary: 3369 authored changed lines in 14 commits since main; delivery shape is a human decision at publish time. Accepted deviations: UUID job_id; fail-if-exists migration 004; precheck relaxation; non-transactional decision persistence; soft-fail candidate persistence. Migration 004 needs manual psql application (out of scope). RDD assess on `fe9fc9b` vs `9d5c405`: risk medium, reviewDue false (under_budget), writerSelfVerification stands, no verifier.