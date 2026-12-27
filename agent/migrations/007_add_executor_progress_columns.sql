-- Migration 007: Executor real-time progress columns (S3/T3).
--
-- Adds current_node and node_updated_at to agent.executor_executions so the
-- worker can persist the active graph node and the API can expose progress in
-- real time (mirror of migration 006 for research_executions; the executor GET
-- replaces nothing — it simply gains the progress fields alongside timestamps).
--
-- Additive and reversible; nullable columns; no data transformation.

ALTER TABLE agent.executor_executions
    ADD COLUMN IF NOT EXISTS current_node VARCHAR(64);

ALTER TABLE agent.executor_executions
    ADD COLUMN IF NOT EXISTS node_updated_at TIMESTAMPTZ;