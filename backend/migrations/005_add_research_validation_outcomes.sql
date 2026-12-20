-- Migration: 005_add_research_validation_outcomes.sql
-- Manual invocation for Backend database only. Separate from Data Agent.
-- To apply manually, first verify BACKEND_DATABASE_URL connection string,
-- then run with psql and ON_ERROR_STOP for safe execution:
--   export BACKEND_DATABASE_URL="postgresql://..."
--   psql "$BACKEND_DATABASE_URL" -v ON_ERROR_STOP=1 -f backend/migrations/005_add_research_validation_outcomes.sql
--
-- Required: User must provide BACKEND_DATABASE_URL; never invent database name.
-- Risk: item R7 (validation loop persistence, T2/S4)
--
-- Dialect notes (mirrors migrations/004_add_research_candidates.sql):
--   * Fail-if-exists creation: bare CREATE TABLE / CREATE INDEX (no IF NOT
--     EXISTS), matching the 003/004 fail-visible convention. Re-running this
--     migration fails loudly instead of silently skipping.
--   * job_id is UUID, not BIGINT: research_jobs.id is UUID (migration 002),
--     so the foreign key must target UUID. The surrogate PK stays BIGSERIAL.
--   * research_validation_outcomes rows are real post-publish sales
--     observations fed back into research (R7 closed loop); ON DELETE
--     RESTRICT prevents orphaning outcomes of a job that still has them.

BEGIN;

-- =============================================================================
-- TABLE: research_validation_outcomes
-- Real post-publish sales observations keyed to (job, marketplace, title
-- stem), persisted to feed the R7 validation loop (T2/S4). One row per key;
-- re-recording the same outcome updates it via upsert. The candidates table
-- (migration 004) stays the sellability source of truth; this table carries
-- what actually happened after publication.
-- =============================================================================
CREATE TABLE research_validation_outcomes (
    -- Surrogate primary key (per parent spec; job correlation lives in job_id)
    id                        BIGSERIAL PRIMARY KEY,

    -- Owning research job (UUID per research_jobs.id in migration 002)
    job_id                    UUID NOT NULL REFERENCES research_jobs(id) ON DELETE RESTRICT,

    -- Candidate identity: unique per (job, marketplace, title stem),
    -- same key shape as research_candidates for loop correlation
    marketplace               TEXT NOT NULL,
    title_stem                TEXT NOT NULL,

    -- Observed post-publish results (nullable until observed)
    outcome_sales             INTEGER,
    outcome_revenue           NUMERIC,
    outcome_notes             TEXT,

    -- When the observation was recorded
    recorded_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Upsert conflict target: one row per (job, marketplace, title stem)
    CONSTRAINT uk_research_validation_outcomes_unique UNIQUE (job_id, marketplace, title_stem)
);

-- Index for efficient per-job outcome lookups
CREATE INDEX idx_research_validation_outcomes_job
ON research_validation_outcomes(job_id);

COMMIT;