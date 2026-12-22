"""Static SQL contract tests for the executor jobs migration (006).

These tests parse the migration file text and assert its DDL structure.
They never connect to a database and never execute SQL; they mirror the
approach of test_research_job_migration.py so the executor schema is a
faithful, domain-adjusted mirror of the research schema.
"""

from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
MIGRATION_PATH = PROJECT_ROOT / "backend" / "migrations" / "006_create_executor_jobs.sql"


def read_migration_sql() -> str:
    assert MIGRATION_PATH.exists(), f"Migration file missing: {MIGRATION_PATH}"
    return MIGRATION_PATH.read_text(encoding="utf-8")


def extract_table_section(sql: str, table_name: str) -> str:
    """Return the CREATE TABLE IF NOT EXISTS block for the given table."""
    marker = f"CREATE TABLE IF NOT EXISTS {table_name} ("
    idx = sql.find(marker)
    assert idx != -1, f"Missing CREATE TABLE for {table_name}"
    depth = 0
    end = idx
    for pos in range(idx, len(sql)):
        ch = sql[pos]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                end = pos
                break
    return sql[idx : end + 1]


def test_transaction_envelope_and_manual_invocation():
    sql = read_migration_sql()
    assert "BEGIN;" in sql
    assert "COMMIT;" in sql
    # Manual invocation guidance with ON_ERROR_STOP, never invent DB name.
    assert "ON_ERROR_STOP" in sql
    assert "BACKEND_DATABASE_URL" in sql


def test_four_executor_tables_present():
    sql = read_migration_sql()
    for table in (
        "executor_jobs",
        "executor_job_attempts",
        "executor_artifact_versions",
        "executor_decisions",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table} (" in sql, f"Missing table {table}"


def test_executor_jobs_schema():
    sql = read_migration_sql()
    section = extract_table_section(sql, "executor_jobs")
    # Conversation link with RESTRICT.
    assert "conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE RESTRICT" in section
    # Request JSONB nonempty object CHECK.
    assert "request_json    JSONB NOT NULL" in section
    assert "jsonb_typeof(request_json) = 'object'" in section
    assert "request_json <> '{}'::jsonb" in section
    # 8-state status enum (no needs_clarification; executing replaces researching).
    for status in (
        "submitted",
        "executing",
        "review_required",
        "approved",
        "rejected",
        "failed",
        "reconciliation_required",
        "cancelled",
    ):
        assert f"'{status}'" in section, f"Missing job status {status}"
    assert "needs_clarification" not in section
    assert "researching" not in section
    # current_version positive-or-null CHECK.
    assert "current_version INTEGER CHECK (current_version IS NULL OR current_version > 0)" in section


def test_executor_job_attempts_schema():
    sql = read_migration_sql()
    section = extract_table_section(sql, "executor_job_attempts")
    assert "job_id          UUID NOT NULL REFERENCES executor_jobs(id) ON DELETE RESTRICT" in section
    assert "attempt_no      INTEGER NOT NULL CHECK (attempt_no > 0)" in section
    # Unique agent execution id (mirror of agent_research_id).
    assert "agent_execution_id VARCHAR(255) NOT NULL UNIQUE" in section
    # Composite unique anchor for the artifact FK.
    assert "CONSTRAINT uk_executor_attempts_job_id UNIQUE (job_id, id)" in section
    # 64-hex request digest.
    assert "request_digest  VARCHAR(64) NOT NULL" in section
    assert "request_digest ~ '^[0-9a-fA-F]{64}$'" in section
    # Attempt status enum mirrors research.
    for status in ("prepared", "running", "outcome_unknown", "succeeded", "failed"):
        assert f"'{status}'" in section, f"Missing attempt status {status}"
    # One attempt_no per job.
    assert "idx_executor_attempts_job_attempt" in sql
    assert "ON executor_job_attempts(job_id, attempt_no)" in sql


def test_executor_artifact_versions_schema():
    sql = read_migration_sql()
    section = extract_table_section(sql, "executor_artifact_versions")
    assert "job_id              UUID NOT NULL REFERENCES executor_jobs(id) ON DELETE RESTRICT" in section
    # Composite FK ensuring the attempt belongs to the same job.
    assert "FOREIGN KEY (job_id, attempt_id)" in section
    assert "REFERENCES executor_job_attempts(job_id, id)" in section
    # Composite unique anchor for the decision FK.
    assert "CONSTRAINT uk_executor_artifacts_job_id UNIQUE (job_id, id)" in section
    assert "version             INTEGER NOT NULL CHECK (version > 0)" in section
    assert "schema_version      VARCHAR(100) NOT NULL" in section
    # product_jsonb (faithful name for the executor's product).
    assert "product_jsonb       JSONB NOT NULL" in section
    assert "jsonb_typeof(product_jsonb) = 'object'" in section
    assert "product_jsonb <> '{}'::jsonb" in section
    assert "content_digest      VARCHAR(64) NOT NULL" in section
    # One version per job.
    assert "idx_executor_artifacts_job_version" in sql
    assert "ON executor_artifact_versions(job_id, version)" in sql


def test_executor_artifact_report_status_enum():
    sql = read_migration_sql()
    section = extract_table_section(sql, "executor_artifact_versions")
    # Executor artifact has no evidence-sufficiency state.
    assert "'completed'" in section
    assert "'completed_with_warnings'" in section
    assert "insufficient_evidence" not in section


def test_executor_decisions_schema():
    sql = read_migration_sql()
    section = extract_table_section(sql, "executor_decisions")
    assert "job_id              UUID NOT NULL REFERENCES executor_jobs(id) ON DELETE RESTRICT" in section
    # Composite FK ensuring the decision's job matches the artifact's job.
    assert "FOREIGN KEY (job_id, artifact_version_id)" in section
    assert "REFERENCES executor_artifact_versions(job_id, id)" in section
    assert "decision            VARCHAR(20) NOT NULL CHECK (decision IN ('approved', 'rejected'))" in section
    assert "actor_user_id       UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT" in section
    assert "artifact_version_id UUID NOT NULL" in section
    assert "idempotency_key     UUID NOT NULL UNIQUE" in section
    # One decision per artifact version.
    assert "idx_executor_decisions_artifact" in sql
    assert "ON executor_decisions(artifact_version_id)" in sql


def test_append_only_artifact_triggers():
    sql = read_migration_sql()
    # Namespaced blocker function for the executor domain.
    assert "CREATE FUNCTION executorflow_block_artifact_modifications()" in sql
    assert "RETURNS TRIGGER" in sql
    assert "RAISE EXCEPTION" in sql
    assert "LANGUAGE plpgsql" in sql
    # Update and delete triggers on the artifact table.
    assert "CREATE TRIGGER trg_block_artifact_update" in sql
    assert "BEFORE UPDATE ON executor_artifact_versions" in sql
    assert "CREATE TRIGGER trg_block_artifact_delete" in sql
    assert "BEFORE DELETE ON executor_artifact_versions" in sql
    assert "EXECUTE FUNCTION executorflow_block_artifact_modifications()" in sql


def test_no_legacy_table_modifications():
    sql = read_migration_sql()
    # The migration must not touch legacy or research tables.
    for legacy in ("jobs", "conversations", "files", "messages"):
        assert f"ALTER TABLE {legacy}" not in sql
        assert f"DROP TABLE {legacy}" not in sql
    for research in ("research_jobs", "research_job_attempts", "research_artifact_versions", "research_decisions"):
        assert f"CREATE TABLE IF NOT EXISTS {research} (" not in sql
        assert f"ALTER TABLE {research}" not in sql
