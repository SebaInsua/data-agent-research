-- Migration: 004_add_research_candidates.sql
-- Manual invocation for Backend database only. Separate from Data Agent.
-- To apply manually, first verify BACKEND_DATABASE_URL connection string,
-- then run with psql and ON_ERROR_STOP for safe execution:
--   export BACKEND_DATABASE_URL="postgresql://..."
--   psql "$BACKEND_DATABASE_URL" -v ON_ERROR_STOP=1 -f backend/migrations/004_add_research_candidates.sql
--
-- Required: User must provide BACKEND_DATABASE_URL; never invent database name.
-- Risk: item 8 (candidate history persistence, B8)
--
-- Dialect notes (mirrors migrations/002_backend_research_jobs.sql):
--   * Fail-if-exists creation: bare CREATE TABLE / CREATE INDEX (no IF NOT
--     EXISTS), matching the 003 fail-visible convention. Re-running this
--     migration fails loudly instead of silently skipping.
--   * job_id is UUID, not BIGINT: research_jobs.id is UUID (migration 002),
--     so the foreign key must target UUID. The surrogate PK stays BIGSERIAL.
--   * research_candidates rows are correlation data keyed to a finalized job;
--     ON DELETE RESTRICT prevents orphaning a job that still has candidates.

BEGIN;

-- =============================================================================
-- TABLE: research_candidates
-- Commercial candidates extracted from a job's report, persisted for
-- cross-run candidate history (B8). The report blob remains the source of
-- truth; this table is a dedupe-friendly projection.
-- =============================================================================
CREATE TABLE research_candidates (
    -- Surrogate primary key (per parent spec; job correlation lives in job_id)
    id                        BIGSERIAL PRIMARY KEY,

    -- Owning research job (UUID per research_jobs.id in migration 002)
    job_id                    UUID NOT NULL REFERENCES research_jobs(id) ON DELETE RESTRICT,

    -- Agent execution that produced the candidates (nullable correlation id)
    execution_id              TEXT,

    -- Candidate identity: unique per (job, marketplace, title stem)
    marketplace               TEXT NOT NULL,
    title_stem                TEXT NOT NULL,

    -- Commercial metrics (nullable when the report lacks them)
    price                     NUMERIC,
    currency                  TEXT,
    sales_count               INTEGER,
    reviews_count             INTEGER,

    -- Composite sellability 0-10 (report-scaled score)
    sellability               NUMERIC NOT NULL CHECK (sellability >= 0 AND sellability <= 10),

    -- Multi-marketplace validation counters (B7)
    validated_marketplaces    INTEGER NOT NULL DEFAULT 1,
    multi_marketplace_validated BOOLEAN NOT NULL DEFAULT FALSE,

    -- Sorted unique evidence URLs backing the candidate
    evidence_urls             JSONB NOT NULL DEFAULT '[]'::jsonb,

    -- Timestamps
    created_at                TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Upsert conflict target: one row per (job, marketplace, title stem)
    CONSTRAINT uk_research_candidates_unique UNIQUE (job_id, marketplace, title_stem)
);

-- Index for efficient per-job candidate lookups
CREATE INDEX idx_research_candidates_job
ON research_candidates(job_id);

COMMIT;