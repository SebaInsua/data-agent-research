-- Migration: 003_create_research_executions_table.sql
-- Purpose: Create research_executions registry table for durable execution tracking
-- Schema ownership: Agent-owned; proposed schema name: agent
-- Versioning: Versioned psql script (no Alembic); deployment responsibility per contract v1.0
-- One-time atomic additive migration: executed within explicit transaction;
--   fails visibly if table already exists (no silent accept or destructive DROP).

-- Proposed schema name: 'agent'
-- Physical schema namespace confirmed at deployment time; this migration creates it if absent.

BEGIN;

CREATE SCHEMA IF NOT EXISTS agent;

-- One-time creation: will fail with error if table already exists (visible failure mode).
-- This is not a safe re-run script; intended for single execution during deployment.
CREATE TABLE agent.research_executions (
    -- Primary key: public correlation identity
    execution_id UUID PRIMARY KEY,

    -- Backend identifiers for reconciliation
    job_id UUID NOT NULL,
    attempt_id UUID NOT NULL,

    -- Idempotency and request tracking
    idempotency_key_digest CHAR(64) NOT NULL,
    request_body JSONB,
    request_digest CHAR(64) NOT NULL,

    -- Execution state machine
    state TEXT NOT NULL CHECK (state IN ('accepted','running','cancellation_requested','succeeded','failed','cancelled')),

    -- Result storage (nullable until terminal completion)
    result_body JSONB,

    -- Terminal error tracking (retained post-purge for tombstones)
    error_code CHAR(32),

    -- Sensitive terminal error body (purged post-retention)
    error_body JSONB,

    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    ended_at TIMESTAMPTZ,
    deadline_at TIMESTAMPTZ NOT NULL,
    cancellation_requested_at TIMESTAMPTZ,
    cancelled_at TIMESTAMPTZ,
    expiry_at TIMESTAMPTZ,

    -- Lease coordination (60s lease / 15s heartbeat per contract v1.0)
    lease_token UUID,
    lease_expires_at TIMESTAMPTZ,
    heartbeat_at TIMESTAMPTZ,

    -- Tombstone flag for compact idempotency records post-retention expiry
    is_tombstone BOOLEAN NOT NULL DEFAULT FALSE
);

-- Indexes per approved design Section 3 (one-time ordinary indexes; CONCURRENTLY invalid in transactions)
CREATE UNIQUE INDEX idx_research_executions_job_attempt 
    ON agent.research_executions (job_id, attempt_id);

CREATE UNIQUE INDEX idx_research_executions_idempotency_key_digest 
    ON agent.research_executions (idempotency_key_digest);

CREATE INDEX idx_research_executions_request_digest 
    ON agent.research_executions (request_digest);

CREATE INDEX idx_research_executions_state 
    ON agent.research_executions (state);

CREATE INDEX idx_research_executions_error_code 
    ON agent.research_executions (error_code);

CREATE INDEX idx_research_executions_expiry_at 
    ON agent.research_executions (expiry_at)
    WHERE state IN ('succeeded','failed','cancelled');

COMMIT;
