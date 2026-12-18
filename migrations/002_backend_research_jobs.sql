-- Migration: 002_backend_research_jobs.sql
-- Manual invocation for Backend database only. Separate from Data Agent.
-- To apply manually, first verify BACKEND_DATABASE_URL connection string,
-- then run with psql and ON_ERROR_STOP for safe execution:
--   export BACKEND_DATABASE_URL="postgresql://..."
--   psql "$BACKEND_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/002_backend_research_jobs.sql
--
-- Required: User must provide BACKEND_DATABASE_URL; never invent database name.
-- Risk: item 5 (manual Backend database migration)

BEGIN;

-- =============================================================================
-- TABLE: research_jobs
-- Stores ResearchFlow AI job records linked to conversations
-- =============================================================================
CREATE TABLE IF NOT EXISTS research_jobs (
    id              UUID PRIMARY KEY,
    
    -- Link to conversation (RESTRICT: prevent deletion if job exists)
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE RESTRICT,
    
    -- Request as normalized JSONB object; CHECK enforces nonempty JSON object type
    request_json    JSONB NOT NULL,
    CONSTRAINT chk_request_json_valid CHECK (
        jsonb_typeof(request_json) = 'object' AND request_json <> '{}'::jsonb
    ),
    
    -- Current processing status (exact enum values)
    status          VARCHAR(50) NOT NULL CHECK (status IN (
        'submitted',
        'researching',
        'needs_clarification',
        'review_required',
        'approved',
        'rejected',
        'failed',
        'reconciliation_required',
        'cancelled'
    )),
    
    -- Current artifact version (nullable initially, positive when set)
    current_version INTEGER CHECK (current_version IS NULL OR current_version > 0),
    
    -- Timestamps
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Index for efficient job lookup by conversation
CREATE INDEX IF NOT EXISTS idx_research_jobs_conversation
ON research_jobs(conversation_id);

-- =============================================================================
-- TABLE: research_job_attempts
-- Individual agent attempt records per job
-- =============================================================================
CREATE TABLE IF NOT EXISTS research_job_attempts (
    id              UUID PRIMARY KEY,
    
    -- Parent job reference (RESTRICT)
    job_id          UUID NOT NULL REFERENCES research_jobs(id) ON DELETE RESTRICT,
    
    -- Attempt number within job (positive integer, unique per job)
    attempt_no      INTEGER NOT NULL CHECK (attempt_no > 0),
    
    -- Unique agent research ID globally across all jobs
    agent_research_id VARCHAR(255) NOT NULL UNIQUE,
    
    -- Composite unique key enabling FK from artifacts referencing attempt+job combo
    CONSTRAINT uk_attempts_job_id UNIQUE (job_id, id),
    
    -- 64-hex digest of request content; CHECK enforces 64-char hex format
    request_digest  VARCHAR(64) NOT NULL CHECK (request_digest ~ '^[0-9a-fA-F]{64}$'),
    
    -- Attempt status
    status          VARCHAR(30) NOT NULL CHECK (status IN (
        'prepared',
        'running',
        'outcome_unknown',
        'succeeded',
        'failed'
    )),
    
    -- Timing metadata
    started_at      TIMESTAMPTZ,
    ended_at        TIMESTAMPTZ,
    
    -- Error message (if failed)
    error_message   TEXT,
    
    -- Timestamps
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Unique composite: one attempt_no per job
CREATE UNIQUE INDEX IF NOT EXISTS idx_research_attempts_job_attempt
ON research_job_attempts(job_id, attempt_no);

-- Index for attempt lookup by job
CREATE INDEX IF NOT EXISTS idx_research_attempts_job
ON research_job_attempts(job_id);

-- =============================================================================
-- TABLE: research_artifact_versions
-- Immutable artifact versions with full report content
-- =============================================================================
CREATE TABLE IF NOT EXISTS research_artifact_versions (
    id                  UUID PRIMARY KEY,
    
    -- Parent job reference (RESTRICT)
    job_id              UUID NOT NULL REFERENCES research_jobs(id) ON DELETE RESTRICT,
    
    -- Artifact attempt reference - MUST have this column for FK to work
    attempt_id          UUID NOT NULL,
    
    -- Composite FK ensuring artifact's attempt belongs to same job as artifact's job.
    -- References (job_id, id) on attempts table; ON DELETE RESTRICT protects when artifacts exist.
    CONSTRAINT fk_artifact_attempt_composite
        FOREIGN KEY (job_id, attempt_id)
            REFERENCES research_job_attempts(job_id, id)
                ON DELETE RESTRICT,
    
    -- Composite unique key enabling decisions FK to same-job verification
    CONSTRAINT uk_artifacts_job_id UNIQUE (job_id, id),
    
    -- Version within job globally unique; positive integer CHECK below
    version             INTEGER NOT NULL CHECK (version > 0),
    
    -- Schema version for artifact structure; nonempty string enforced by CHECK
    schema_version      VARCHAR(100) NOT NULL,
    CONSTRAINT chk_schema_version_nonempty CHECK (length(btrim(schema_version)) > 0),
    
    -- Report processing status (exact enum values)
    report_status       VARCHAR(40) NOT NULL CHECK (report_status IN (
        'completed',
        'completed_with_warnings',
        'insufficient_evidence'
    )),
    
    -- Full report content as JSONB; CHECK enforces nonempty JSON object type
    report_jsonb        JSONB NOT NULL,
    CONSTRAINT chk_report_json_valid CHECK (
        jsonb_typeof(report_jsonb) = 'object' AND report_jsonb <> '{}'::jsonb
    ),
    
    -- 64-hex digest of artifact content; matching for decision verification
    content_digest      VARCHAR(64) NOT NULL CHECK (content_digest ~ '^[0-9a-fA-F]{64}$'),
    
    -- Timestamp
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Unique composite: one version per job globally across all attempts
CREATE UNIQUE INDEX IF NOT EXISTS idx_research_artifacts_job_version
ON research_artifact_versions(job_id, version);

-- Index for artifact lookup by attempt
CREATE INDEX IF NOT EXISTS idx_research_artifacts_attempt
ON research_artifact_versions(attempt_id);

-- =============================================================================
-- TABLE: research_decisions
-- Binary decisions (approved/rejected) on specific artifact versions
-- =============================================================================
CREATE TABLE IF NOT EXISTS research_decisions (
    id                  UUID PRIMARY KEY,
    
    -- Parent job reference (RESTRICT)
    job_id              UUID NOT NULL REFERENCES research_jobs(id) ON DELETE RESTRICT,
    
    -- Composite FK ensuring decision's job matches artifact's job.
    -- References (job_id, id) on artifacts table; ON DELETE RESTRICT protects when decisions exist.
    CONSTRAINT fk_decision_artifact_composite
        FOREIGN KEY (job_id, artifact_version_id)
            REFERENCES research_artifact_versions(job_id, id)
                ON DELETE RESTRICT,
    
    -- Decision type (binary: approved/rejected only, not planner commands)
    decision            VARCHAR(20) NOT NULL CHECK (decision IN ('approved', 'rejected')),
    
    -- Actor user who made the decision (RESTRICT FK to users table)
    actor_user_id       UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    
    -- One decision per exact artifact_version_id (global unique constraint)
    artifact_version_id UUID NOT NULL,
    
    -- 64-hex digest of artifact content; matching for verification
    content_digest      VARCHAR(64) NOT NULL CHECK (content_digest ~ '^[0-9a-fA-F]{64}$'),
    
    -- Unique idempotency key for this decision insert
    idempotency_key     UUID NOT NULL UNIQUE,
    
    -- Optional comment/explanation
    comment             TEXT,
    
    -- Timestamp
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- One decision per exact artifact_version_id (global unique constraint)
CREATE UNIQUE INDEX IF NOT EXISTS idx_research_decisions_artifact
ON research_decisions(artifact_version_id);

-- =============================================================================
-- APPEND-ONLY PROTECTION FOR ARTIFACTS
-- Trigger denies UPDATE and DELETE to maintain immutability
-- =============================================================================

-- Function to block modifications (namespaced to avoid collision)
CREATE FUNCTION researchflow_block_artifact_modifications()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Artifacts are immutable: UPDATE/DELETE not allowed. To create a new version, insert with incremented version.';
END;
$$ LANGUAGE plpgsql;

-- Trigger on UPDATE
CREATE TRIGGER trg_block_artifact_update
BEFORE UPDATE ON research_artifact_versions
FOR EACH ROW EXECUTE FUNCTION researchflow_block_artifact_modifications();

-- Trigger on DELETE
CREATE TRIGGER trg_block_artifact_delete
BEFORE DELETE ON research_artifact_versions
FOR EACH ROW EXECUTE FUNCTION researchflow_block_artifact_modifications();

COMMIT;
