# jina-evidence-enricher

**STATUS: NOT DELIVERED - built, measured, then reverted by the user (L7, L8).**
The connector worked exactly as specified, but its value proposition was falsified by
measurement: full text does not improve geographic coverage (uplift zero).

Full-page text enrichment for arbitrary web evidence via Jina Reader (free, works without an API key),
so web evidence stops being ~150-char SearXNG snippets. Opt-in flag; SearXNG stays the default path.

## Specs

S1 - new full-text connector (route: inline, commit: e0bfe49, reverted by cd6ff54)
User request: "endurece y mejora lo que puedas". Direction confirmed by the user: "Sisi segui con eso".
- New `JinaReaderProvider` connector fetching full-page text from `https://r.jina.ai/<url>` for
  arbitrary evidence URLs, with no marketplace-domain gate (unlike `page_enrichment`).
- Opt-in flag `RESEARCH_USE_JINA`, default off; default behaviour stays SearXNG-only.
- Caps: max enriched URLs (`RESEARCH_JINA_MAX_URLS`, default 8) and max kept text
  (`MAX_TEXT_CHARS`, default 6000), because one probed page returned 434k chars.
- Optional `JINA_API_KEY` sent as `Authorization: Bearer <key>`; works without a key.

S2 - merge reader text into the matching evidence (route: inline, commit: e0bfe49)
- `reader_extract` items merge in place into the evidence with the same normalized URL:
  `geo_relevance` is re-tagged (only `None` -> `target_market`, never cleared), `confidence` is
  recomputed over snippet + full text, and the full text plus provenance is stored under
  `source_metadata.reader`.
- The snippet `observation` is NOT replaced: `aggregator.py:9` dedupes on `title|observation` and
  `candidate_scoring.py:498` detects audience channels from it, so replacing it would change dedup
  and scoring behaviour nobody asked for. Every merge change is monotonic (L4).
- Enrichment must never drop evidence (R2-001: the current relevance filter already over-drops).

S3 - commercial fields from full text - DROPPED (L5)
- Deferred: the enricher targets non-marketplace URLs (blogs, directories, niche sites) where
  `page_enrichment` already returns nothing, so commercial extraction there is speculative.
  The full text is stored for provenance; filling commercial fields stays with `page_enrichment`.

S4 - no raising into the research run (route: inline, commit: e0bfe49, reverted by cd6ff54)
- Any Jina failure produces the base-class degraded provenance note; no invented numbers.

## Tasks

T1 - S1 - connector + flag + wiring - inline - commit: e0bfe49 (10 tests GREEN) - REVERTED (cd6ff54)
T2 - S2 - reader merge in the worker - inline - commit: e0bfe49 (10 tests GREEN) - REVERTED (cd6ff54)
T3 - verification: full suite + e2e - inline - DONE, then invalidated by L7:
  suite 427 passed / 34 skipped (baseline 407 + 20); e2e aaec1c5f succeeded in 14.6 min
  with 108 evidence / 79 domains / 18 candidates, 77 reader-enriched, 28/108 geo tags,
  confidence {low: 70, medium: 34, high: 4}. Post-revert suite: 407 passed / 34 skipped,
  the exact pre-feature baseline (cd6ff54).

Slice boundary when publishing: recompute with `git diff --shortstat main...HEAD` (lock
files excluded); the 34979-line / 92-commit figure was taken before the revert. Delivery
shape is a user decision.

## Log

L1 (2026-12-21, user): "endurece y mejora lo que puedas, lo que necesite de mi ayuda dejalo pendiente"
L2 (2026-12-21, user): "Sisi segui con eso" - confirms continuing with web evidence quality
(the Jina enricher / geographic coverage / relevance hardening line).
L3 (2026-12-21, discovery): the explorer mapped the pipeline and ranked Jina Reader highest value:
12/12 URLs fetched without a key, mean 70,566 chars vs ~150-char snippets, subject-term overlap
3.0/6 vs 1.5/6. The root cause of both R3-002 (junk retained) and geographic coverage 0/N is
snippet-thin evidence, so upgrading the corpus fixes all three documented weaknesses downstream.
L4 (2026-12-21, decision): the merge does NOT replace `observation`. Evidence text is consumed
 downstream (`aggregator.py:9` dedupes on `title|observation`, `candidate_scoring.py:498` scans it
 for audience channels), so replacing it would change unrequested behaviour. The merge instead
 re-tags geo relevance and recomputes confidence monotonically, keeping the snippet and storing
 the full text under `source_metadata.reader`. Consequence: R3-001/R3-002 (relevance filtering)
 are NOT fixed by this feature; they need a separate, data-tuned pass.
L5 (2026-12-21, decision): S3 dropped. Commercial extraction on arbitrary non-marketplace pages is
 speculative; `page_enrichment` already covers marketplace domains.
L6 (2026-12-21, verification): full suite 427 passed / 34 skipped (baseline 407 + 20 new), no
 regression. Agent restarted as job-23 with `RESEARCH_USE_JINA=true`; the user confirmed the flag
 is persisted in `agent/.env`.
L7 (2026-12-21, measurement - HYPOTHESIS FALSIFIED): the geographic uplift is ZERO. Probe on the
 baseline's 40 evidence URLs (job-25, 2m46s): snippets mention "Argentina" in 6/40, Jina full text
 in 6/37, 3 fetch failures, mean latency 4.2s / max 16.9s. Full text does not mention the target
 country more often than the ~150-char snippet, so geographic coverage 0/N is NOT caused by thin
 evidence text. It is a retrieval/targeting problem: the corpus for this niche is global blogs, not
 Argentina-specific sources. Corollary: the baseline's stored 0/106 is an input artifact (it ran
 with `geography=None`, and `_is_geo_relevant` returns False for None), not a quality measurement.
 Consequence for this feature: its stated value proposition does not hold. The connector still works
 as built (opt-in, default off, no evidence dropped) but buys time and provenance, not geographic
 coverage. The real fix for geographic coverage belongs in query/site targeting, not text length.
L8 (2026-12-21, user decision): revert `e0bfe49`. Code that does not buy what it promises is dead
 weight for a reviewer. Executed as `cd6ff54` (5 files, 515 deletions); the post-revert suite is
 407 passed / 34 skipped, the exact pre-feature baseline, so this line of work keeps only the pool
 hardening (`39c9f21`) on the branch. `RESEARCH_USE_JINA=true` stays in `agent/.env` and is now
 inert; the RUNBOOK section was removed (RUNBOOK is edited but never committed).
L9 (2026-12-21, user decision + root cause): the geographic penalty in `evaluator.py:245-264` is
 real and is fixed as its own change. Root cause found while scoping it: `planner.py:115` builds
 every query with `state.get("geography") or "Argentina"`, while `worker.py:183` reads the raw
 `state.get("geography")`. A request that leaves the optional field empty therefore searches
 against Argentina and then tags nothing, so the evaluator charges three unmeasured quality points
 and reports zero geographic coverage as a defect of the research. Approved fix: formula plus
 rationale - with no geography, quality is measured on confidence alone over the same 0-10 band,
 and the rationale stops claiming a coverage defect. The geo-targeted formula is unchanged.
 Consequence: `test_worker_evidence_drives_geographic_score` (`test_research_worker.py:245`)
 evaluates without geography and asserts a 1/1 coverage line; this change invalidates that premise,
 so the test must pass `geography` to keep proving that worker geo tagging feeds the evaluator.