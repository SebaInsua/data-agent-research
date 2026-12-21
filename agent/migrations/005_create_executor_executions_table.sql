-- Migration 005: Create executor_executions table for the executor stage registry.
-- Mirror of 003 (research_executions) adapted to the executor stage.
-- Initial state is 'queued' (executor contract: queued -> running -> succeeded/failed).

-- Schema creation
CREATE SCHEMA IF NOT EXISTS agent;

-- Main table with all columns per executor design
CREATE TABLE IF NOT EXISTS agent.executor_executions (
    -- Primary identity fields (UUID binary for storage efficiency)
    execution_id      UUID        PRIMARY KEY,
    job_id            UUID        NOT NULL,
    attempt_id        UUID        NOT NULL,

    -- Idempotency and request tracking
    idempotency_key_digest VARCHAR(64) NOT NULL,  -- SHA-256 hex of Idempotency-Key header
    request_body      JSONB     DEFAULT NULL,      -- Canonical executor_brief (nullified at tombstone)
    request_digest    VARCHAR(64),                 -- SHA-256 hex of canonical request body

    -- State tracking (executor contract): queued|running|succeeded|failed|cancelled|cancellation_requested
    state             VARCHAR(32) NOT NULL DEFAULT 'queued',
    error_code        VARCHAR(32),                 -- For terminal failed/cancelled states
    error_body        TEXT,                        -- Error details (nullified at tombstone)
    result_body       JSONB     DEFAULT NULL,      -- Product artifact on success (nullified at tombstone)

    -- Timing fields
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at        TIMESTAMPTZ,
    ended_at          TIMESTAMPTZ,
    deadline_at       TIMESTAMPTZ NOT NULL,
    expiry_at         TIMESTAMPTZ,                 -- 7 days post-terminal; null until terminal

    -- Lease management (worker loops)
    lease_token       UUID,                        -- Fencing token for lease claims
    lease_expires_at  TIMESTAMPTZ,
    heartbeat_at      TIMESTAMPTZ,
    cancellation_requested_at TIMESTAMPTZ,

    -- Tombstone tracking
    is_tombstone      BOOLEAN DEFAULT FALSE
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_executor_executions_job_attempt ON agent.executor_executions(job_id, attempt_id);
CREATE INDEX IF NOT EXISTS idx_executor_executions_deadline_at ON agent.executor_executions(deadline_at);
CREATE INDEX IF NOT EXISTS idx_executor_executions_state ON agent.executor_executions(state);
CREATE INDEX IF NOT EXISTS idx_executor_executions_expiry_at ON agent.executor_executions(expiry_at);

CREATE UNIQUE INDEX IF NOT EXISTS idx_executor_executions_idempotency_key_digest ON agent.executor_executions(idempotency_key_digest);

-- Grant permissions (assuming deployment user)
GRANT SELECT, INSERT, UPDATE ON agent.executor_executions TO data_agent;