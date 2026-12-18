-- Migration 004: Add contract v1.0 columns missing from migration 003
-- Root cause of stuck execution 8882dacf-b634-48b2-9c52-7ef3f8fdab63:
-- the store's finalize() writes result_body on success and the cancellation
-- path writes cancellation_requested_at, but neither column was created by
-- migration 003, so every finalize failed with:
--   column "result_body" of relation "research_executions" does not exist
-- Additive, nullable, reversible (DROP COLUMN); no data transformation.

ALTER TABLE agent.research_executions
    ADD COLUMN IF NOT EXISTS result_body JSONB DEFAULT NULL;

ALTER TABLE agent.research_executions
    ADD COLUMN IF NOT EXISTS cancellation_requested_at TIMESTAMPTZ;