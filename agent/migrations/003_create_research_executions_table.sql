-- Migration 003: Create research_executions table for durable execution registry
-- Per contract v1.0 S3 specification; versioned agent-owned psql script (no Alembic)

-- Schema creation
CREATE SCHEMA IF NOT EXISTS agent;

-- Main table with all columns per design spec
CREATE TABLE IF NOT EXISTS agent.research_executions (
    -- Primary identity fields (UUID binary for storage efficiency)
    execution_id      UUID        PRIMARY KEY,
    job_id            UUID        NOT NULL,
    attempt_id        UUID        NOT NULL,
    
    -- Idempotency and request tracking
    idempotency_key_digest VARCHAR(64) NOT NULL,  -- SHA-256 hex of Idempotency-Key header
    request_body      JSONB     DEFAULT NULL,      -- Canonical POST request (nullified at tombstone)
    request_digest    VARCHAR(64),                 -- SHA-256 hex of canonical request body
    
    -- State tracking per contract v1.0 Section 3
    state             VARCHAR(32) NOT NULL DEFAULT 'accepted',  -- accepted|running|succeeded|failed|cancelled|cancellation_requested
    error_code        VARCHAR(32),                 -- For terminal failed/cancelled states
    error_body        TEXT,                        -- Error details (nullified at tombstone)
    
    -- Timing fields per design S6 retention policy
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at        TIMESTAMPTZ,
    ended_at          TIMESTAMPTZ,
    deadline_at       TIMESTAMPTZ NOT NULL,        -- Absolute deadline for execution (max 30m from POST)
    expiry_at         TIMESTAMPTZ,                 -- 7 days post-terminal; null until terminal state reached
    
    -- Lease management per design S7 (for worker loops)
    lease_token       UUID,                        -- Fencing token for lease claims (null if not claimed)
    lease_expires_at  TIMESTAMPTZ,                 -- Expiry time of current lease
    heartbeat_at      TIMESTAMPTZ,                 -- Last heartbeat timestamp
    
    -- Tombstone tracking per design S6 retention policy
    is_tombstone      BOOLEAN DEFAULT FALSE        -- True after expiry; bodies nullified
    
    -- Indexes (added below for clarity)
);

-- Indexes as per approved design Section 3
CREATE INDEX IF NOT EXISTS idx_research_executions_job_attempt ON agent.research_executions(job_id, attempt_id);
CREATE INDEX IF NOT EXISTS idx_research_executions_deadline_at ON agent.research_executions(deadline_at);
CREATE INDEX IF NOT EXISTS idx_research_executions_state ON agent.research_executions(state);
CREATE INDEX IF NOT EXISTS idx_research_executions_expiry_at ON agent.research_executions(expiry_at);

CREATE UNIQUE INDEX IF NOT EXISTS idx_research_executions_idempotency_key_digest ON agent.research_executions(idempotency_key_digest);

-- Grant permissions (assuming deployment user)
GRANT SELECT, INSERT, UPDATE ON agent.research_executions TO data_agent;
