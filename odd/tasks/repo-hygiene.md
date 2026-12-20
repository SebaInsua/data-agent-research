# repo-hygiene

Backlog P items from `odd/tasks/research-quality.md` (repo hygiene for v1.1). This tracker covers the non-decisional items P4–P8; P1–P3 need human decisions (see Log).

## Specs (verbatim from backlog)

- **S1 (P4)**: "Root `docker-compose.yml` missing (only `agent/searxng-compose.yml` exists)."
- **S2 (P5)**: "advisory R2-001: dedupe in `agent/app/services/trailsearch_adapter.py` (l.39-45)."
- **S3 (P6)**: "dead code cleanup: `get_terms`/`build_pattern` in `worker.py` (latent bug `"nfd"` instead of `"NFD"`)."
- **S4 (P7)**: "align `get_research_area`: returns `industry_or_research|business_strategy|general`, mismatched with the `demand/competitors/problems` areas used elsewhere."

## Tasks

- T1 | S3, S4 | dead-code-removal | resolved | Removed `get_terms`, `build_pattern` (dead; latent "nfd" bug and invalid ` OR ` regex join die with it) and `get_research_area` (dead — zero callers in tracked code/tests; deviation: removed instead of aligned because nothing consumes it). Commit: `a6fe3af`. Suite 228/34/0 green after.
- T2 | S2 | adapter-dedupe-cleanup | resolved | Advisory R2-001 verified stale: within-query dedupe lives in `_parse_search_response`, cross-query in `search()`. Removed the vestigial `seen_urls` threading (`_search_single` now returns results only). Behavior unchanged; suite green. Commit: `e9a7ff0`.
- T3 | S1 | root-compose | resolved | New root `docker-compose.yml` using `include:` of `agent/searxng-compose.yml` (no duplication; backend/agent have no Dockerfiles and run natively — documented in the file). Commit: `cd3899c`.
- T4 | P8 | live-probe | resolved-partial | SearXNG live (8080/8081 → 200). Adapter probe with 2 real queries returned 10 deduped results with `commercial` structure present. `geographic_ratio > 0` / confidence confirmation DEFERRED: requires backend + full agent run (backend not running in this environment).
- T5 | P3 | junk-removal | resolved | ~58 scratch/debug files deleted (agent/debug_*, agent/test_* scratch, run_*, inspect_*, integration_test*, outputs .txt, agent/output/, agent/task_log/, temptest_email.csv). Kept: agent/scripts/, agent/data-agent/, agent/trailsearch-install/, root tests/, app/, memory/, model-router/, .pi/ infra (not classified junk).
- T6 | P3 | backup-move | resolved | 11 backup/buggy copies moved to `backup/<original-path>` (worker backups, trailsearch/search_provider backups, hotmort_mock_v2, RECONSTRUCTED store, research_job_fixed, 2 qwen .bak). Verified zero imports before moving; `backup/` left untracked (local archive).
- T7 | P1, P2 | wip-deferred | resolved | Per user decision: hermes-worker WIP (~488 modified lines) and README.md stay uncommitted; no plan written this cycle.
- T8 | docs | docs-commit | resolved | odd/tasks/*.md backlog+trackers, QWEN.md, AUDIT_FINDINGS.md, IMPLEMENTATION_PLAN.md, PHASES/T5 summaries, docs/ committed as `031c181`.

## Log

- **L1**: Program authorization "Segui hasta resolver todos" (2026-12-20); step 4. P1/P2/P3 pending human decisions: P1 README+WORKER_FILTER_FIX tracking; P2 hermes-worker WIP (~488 modified lines, needs plan); P3 ~105 untracked files (junk/debug ~50, backups ~11, real WIP/docs the rest).
- **L2** (2026-12-20): User decisions received via questionnaire — delete all classified junk; move backups to backup/; leave hermes WIP + README uncommitted; commit docs. Executed: T5–T8 above. Untracked reduced 108 → 20 (remaining are legit WIP/infra outside approved scope). WORKER_FILTER_FIX.md now tracked via docs/ commit (P1 partially addressed by docs commit; README reference trim not done).