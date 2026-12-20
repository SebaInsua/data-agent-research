# Honest provenance scoring (Fase 3 / R5)

Feed real Gumroad numbers into sellability scoring and mark each candidate's data provenance (real / derived / unavailable), separating observed fact from inference.

## Specs

- **S1** — user: "agrega use data connectors para lo ultimo y empeza con la fase 3"; action plan v3 Fase 3: "Integrate real numbers into scoring with honest provenance (touches R5): null → real, confidence set by source". The Gumroad connector emits, in `source_metadata`, a `commercial` dict `{marketplace: "Gumroad", price, currency, sales_count: None, reviews_count: rating_count}` so `build_candidates` ingests real Gumroad data. `sales_count` stays `None` (Gumroad exposes no sales count — never fabricate); `rating_count` maps to `reviews_count`.
- **S2** — R5: "separate observed fact from inference; confidence set by the connector, not a default"; Fase 0 acceptance: candidates with "confidence + provenance marked (real vs derived vs degraded)". Every ranked candidate carries `provenance: {price, sales_count, reviews_count, marketplace}` with values `real` (connector-sourced, `source_type == "gumroad"`), `derived` (snippet-extracted), or `unavailable` (None).
- **S3** — anti-bloat / additive-only: the sellability formula is unchanged; `Candidate.provenance` is a defaulted additive schema field; existing golden values for non-connector evidence still hold.

## Tasks

- **T1** (S1): `agent/app/services/research/connectors/gumroad.py` emit `commercial` sub-dict + test. Commit: `e71bd70` ✅
- **T2** (S2, S3): `agent/app/nodes/research/candidate_scoring.py` provenance tracking + `agent/app/schemas/research.py` `Candidate.provenance` + tests. Commit: `e71bd70` ✅
- **T3** (S1–S3): full suite green (270/34/0), no formula/golden regression. Commit: `e71bd70` ✅ — live-validated: 4 real Gumroad candidates carry honest provenance (`price`/`reviews_count`/`marketplace` real, `sales_count` unavailable).

## Log

- **L1** (user, verbatim): "Perfecto, agrega use data connectors para lo ultimo y empeza con la fase 3"
- **L2** (explorer plan, grounded): scoring numbers are heuristic snippet extractions (`commercial_extraction.py` regex over SearXNG snippets); Gumroad evidence lacks `commercial`/`marketplace` so `build_candidates` skips it; minimal additive plan = Gumroad `commercial` sub-dict + per-candidate provenance markers, formula unchanged.