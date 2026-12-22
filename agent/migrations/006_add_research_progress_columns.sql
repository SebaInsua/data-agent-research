-- Migration 006: Research real-time progress columns (F6).
--
-- Adds current_node and node_updated_at to agent.research_executions so the
-- worker can persist the active graph node and the API can expose progress in
-- real time (replacing the frontend's elapsed-time approximation).
--
-- Additive and reversible; nullable columns; no data transformation.

ALTER TABLE agent.research_executions
    ADD COLUMN IF NOT EXISTS current_node VARCHAR(64);

ALTER TABLE agent.research_executions
    ADD COLUMN IF NOT EXISTS node_updated_at TIMESTAMPTZ;