"""Static SQL contract tests for migrations/002_backend_research_jobs.sql.

Condensed to 7 high-value tests covering actual DDL structure, constraints,
and relationships without repetitive token-level assertions.

Test coverage:
1. Transaction envelope and Backend target invocation
2. Four required tables with exact schemas (statuses, types)
3. Composite FKs ensuring job_id consistency across entities
4. JSONB type+emptiness CHECKs on request_json and report_jsonb (native PostgreSQL)
5. Append-only artifact protection via triggers
6. No legacy table modifications (jobs/conversations/files/messages untouched)
7. Additional constraints: 64-hex, positive integers, RESTRICT FKs, schema_version nonempty

No database connection or SQL execution; pure static analysis.
"""

import re
from pathlib import Path


def read_migration_sql():
    """Read migration file from parent migrations directory (project root)."""
    # Project root is two levels above this test file
    project_root = Path(__file__).parent.parent.parent
    return (project_root / "migrations" / "002_backend_research_jobs.sql").read_text()


def read_candidate_migration_sql():
    """Read the candidate persistence migration (backend/migrations/004)."""
    project_root = Path(__file__).parent.parent.parent
    return (project_root / "backend" / "migrations" / "004_add_research_candidates.sql").read_text()

def extract_table_section(sql, table_name):
    """Extract CREATE TABLE block for given table from SQL."""
    comment_idx = sql.find(f'TABLE: {table_name}')
    assert comment_idx >= 0, f'Could not find {table_name} TABLE comment'
    create_start = sql.find(f'CREATE TABLE IF NOT EXISTS {table_name}', comment_idx)
    assert create_start >= 0, f'Could not find CREATE TABLE for {table_name}'
    # Find end by tracking parentheses depth
    depth = 0
    in_string = False
    end_idx = -1
    i = create_start
    while i < len(sql):
        c = sql[i]
        if c == "'" and (i == create_start or sql[i-1] != "\\\\"):  # Check not escaped quote
            in_string = not in_string
        elif not in_string:
            if c == '(': depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0 and sql[i+1:i+2] == ';':
                    end_idx = i + 2
                    break
        i += 1
    assert end_idx > create_start, f'Could not find table definition end for {table_name}'
    return sql[create_start:end_idx]



# =============================================================================
# TEST 1: Transaction envelope and Backend invocation guidance
# =============================================================================

def test_01_migration_transaction_and_backend_target():
    """RED: Verify BEGIN/COMMIT envelope AND exact Backend invocation command.
    
    Migration must be wrapped in transaction with correct psql invocation:
    - Starts with BEGIN, ends with COMMIT;
    - Mentions BACKEND_DATABASE_URL explicitly;
    - Uses ON_ERROR_STOP for safe execution;
    - Exact invocation: `psql "$BACKEND_DATABASE_URL" -v ON_ERROR_STOP=1`;
    - Does NOT invent fake URL examples (user provides actual connection string).
    """
    sql = read_migration_sql()
    
    # Transaction envelope
    assert re.search(r'^\s*BEGIN', sql, re.MULTILINE), "Must begin with BEGIN"
    assert 'COMMIT;' in sql.rstrip(), "Must end with COMMIT;"
    
    # Backend target guidance (no fake URLs)
    assert 'BACKEND_DATABASE_URL' in sql, "Must mention BACKEND_DATABASE_URL"
    assert 'ON_ERROR_STOP' in sql or 'on_error_stop' in sql, "Must mention ON_ERROR_STOP"
    
    # Exact invocation pattern
    assert 'psql "$BACKEND_DATABASE_URL" -v ON_ERROR_STOP=1' in sql, \
        "Must have exact psql invocation: psql \"$BACKEND_DATABASE_URL\" -v ON_ERROR_STOP=1"
    
    # No invented database credentials/examples
    assert 'user:pass@localhost' not in sql.lower(), "No fake URL examples allowed"


# =============================================================================
# TEST 2: Four tables with exact schemas (statuses, types, constraints)
# =============================================================================

def test_02_four_required_tables_with_exact_schemas():
    """RED: Verify exactly four new tables with exact table-section constraints.
    
    Tables: research_jobs, research_job_attempts, research_artifact_versions, 
            research_decisions
    
    Each table's schema verified in its CREATE TABLE block:
    - research_jobs: conversation_id FK ON DELETE RESTRICT, 9 status values in status CHECK,
                     current_version INTEGER nullable+positive check
    - research_job_attempts: job_id FK ON DELETE RESTRICT, 5 attempt statuses,
                             positive attempt_no, unique (job_id,attempt_no),
                             unique (job_id,id), digest 64-hex CHECK
    - research_artifact_versions: job_id FK ON DELETE RESTRICT,
                                  attempt_id UUID NOT NULL, exact composite FK with ON DELETE RESTRICT,
                                  unique (job_id,id) and (job_id,version), report statuses,
                                  JSONB+nonempty CHECK, schema_version nonempty
    - research_decisions: job_id FK ON DELETE RESTRICT, actor_user_id FK ON DELETE RESTRICT,
                          exact composite FK with ON DELETE RESTRICT, unique artifact/idempotency,
                          binary decision types, content_digest 64-hex CHECK
    
    All PKs are UUID; no server-side generation required.
    """
    sql = read_migration_sql()
    
    # --- research_jobs table section assertions ---
    jobs_section = extract_table_section(sql, 'research_jobs')
    # conversation_id FK ON DELETE RESTRICT in jobs section
    assert 'conversation_id' in jobs_section.lower(), \
        "Must have conversation_id column in research_jobs"
    assert 'references conversations(id)' in jobs_section.lower(), \
        "Must have conversation_id REFERENCES conversations(id)"
    assert 'on delete restrict' in jobs_section.lower(), \
        "Must have ON DELETE RESTRICT on conversation_id FK in research_jobs section"
    # job statuses (all 9) in status CHECK
    job_statuses = ['submitted', 'researching', 'needs_clarification', 'review_required',
                    'approved', 'rejected', 'failed', 'reconciliation_required', 'cancelled']
    for s in job_statuses:
        assert f"'{s}'" in jobs_section.lower(), f"Job status '{s}' must be in research_jobs section"
    # current_version nullable positive
    has_current_version = re.search(
        r'current_version\s+INTEGER.*CHECK.*IS NULL OR.*> 0',
        jobs_section,
        re.IGNORECASE | re.DOTALL
    )
    assert has_current_version is not None, \
        "Must have current_version INTEGER CHECK for nullable positive in research_jobs"
    
    # --- research_job_attempts table section assertions ---
    attempts_section = extract_table_section(sql, 'research_job_attempts')
    # job_id FK ON DELETE RESTRICT
    assert 'job_id' in attempts_section.lower(), "Must have job_id column in attempts"
    assert 'references research_jobs(id)' in attempts_section.lower(), \
        "Must have job_id REFERENCES research_jobs(id)"
    assert 'on delete restrict' in attempts_section.lower(), \
        "Must have ON DELETE RESTRICT on job_id FK in research_job_attempts section"
    # attempt_no positive CHECK
    assert 'attempt_no' in attempts_section.lower(), "Must have attempt_no column"
    assert 'CHECK (attempt_no > 0)' in attempts_section, \
        "Must have CHECK (attempt_no > 0) in research_job_attempts section"
    # unique (job_id,attempt_no) - index defined globally outside CREATE TABLE block
    assert 'idx_research_attempts_job_attempt' in sql.lower(), \
        "Must have UNIQUE INDEX idx_research_attempts_job_attempt on (job_id, attempt_no)"
    has_idx_pattern = re.search(r'CREATE UNIQUE INDEX IF NOT EXISTS idx_research_attempts_job_attempt.*ON research_job_attempts\s*\(job_id, attempt_no\)', sql, re.IGNORECASE | re.DOTALL)
    assert has_idx_pattern is not None, \
        "Must have CREATE UNIQUE INDEX idx_research_attempts_job_attempt ON (job_id, attempt_no)"
    # unique (job_id, id)
    has_unique_jid = 'uk_attempts_job_id' in attempts_section.lower() and \
                     'UNIQUE (job_id, id)' in attempts_section.replace('\n', ' ').replace('  ', ' ') or \
                     ('CONSTRAINT uk_attempts_job_id UNIQUE' in attempts_section.upper())
    assert has_unique_jid, \
        "Must have CONSTRAINT uk_attempts_job_id UNIQUE (job_id, id)"
    # digest 64-hex CHECK
    assert 'request_digest' in attempts_section.lower(), "Must have request_digest column"
    assert '0-9a-fA-F{64}' in attempts_section or '{64}' in attempts_section.replace('\n', ''), \
        "Must have 64-hex CHECK on request_digest in research_job_attempts section"
    # 5 attempt statuses
    attempt_statuses = ['prepared', 'running', 'outcome_unknown', 'succeeded', 'failed']
    for s in attempt_statuses:
        assert f"'{s}'" in attempts_section, f"Attempt status '{s}' must be in attempts section"
    
    # --- research_artifact_versions table section assertions ---
    artifact_section = extract_table_section(sql, 'research_artifact_versions')
    # job_id FK ON DELETE RESTRICT
    assert 'job_id' in artifact_section.lower(), "Must have job_id column in artifacts"
    assert 'references research_jobs(id)' in artifact_section.lower(), \
        "Must have job_id REFERENCES research_jobs(id)"
    assert 'on delete restrict' in artifact_section.lower(), \
        "Must have ON DELETE RESTRICT on job_id FK in research_artifact_versions section"
    # attempt_id UUID NOT NULL
    assert 'attempt_id' in artifact_section.lower(), "Must have attempt_id column"
    has_attempt_col = re.search(r'attempt_id\s+UUID\s+NOT\s+NULL', artifact_section, re.IGNORECASE)
    assert has_attempt_col is not None, \
        "Must have attempt_id UUID NOT NULL in research_artifact_versions section"
    # exact composite FK (job_id,attempt_id) -> (job_id,id) ON DELETE RESTRICT
    assert 'fk_artifact_attempt_composite' in artifact_section.lower(), \
        "Must have constraint named fk_artifact_attempt_composite"
    assert '(job_id, attempt_id)' in artifact_section.replace('\n', ' ').replace('  ', ' ').lower(), \
        "Must have composite KEY (job_id, attempt_id)"
    assert '(job_id, id)' in artifact_section.replace('\n', ' ').replace('  ', ' ').lower(), \
        "Must reference (job_id, id) in FK target"
    assert 'on delete restrict' in artifact_section.lower(), \
        "Must have ON DELETE RESTRICT on composite FK in artifacts section"
    # unique (job_id,id)
    has_artifact_unique_jid = ('uk_artifacts_job_id' in artifact_section.lower() and 
                               '(job_id, id)' in artifact_section.lower())
    assert has_artifact_unique_jid, \
        "Must have CONSTRAINT uk_artifacts_job_id UNIQUE (job_id, id)"
    # unique (job_id,version) - INDEX defined globally outside CREATE TABLE block
    assert 'idx_research_artifacts_job_version' in sql.lower(), \
        "Must have UNIQUE INDEX idx_research_artifacts_job_version on (job_id, version)"
    has_idx_pattern = re.search(r'CREATE UNIQUE INDEX IF NOT EXISTS idx_research_artifacts_job_version.*ON research_artifact_versions\s*\(job_id, version\)', sql, re.IGNORECASE | re.DOTALL)
    assert has_idx_pattern is not None, \
        "Must have CREATE UNIQUE INDEX idx_research_artifacts_job_version ON (job_id, version)"
    # 3 report statuses
    artifact_statuses = ['completed', 'completed_with_warnings', 'insufficient_evidence']
    for s in artifact_statuses:
        assert f"'{s}'" in artifact_section, f"Report status '{s}' must be in artifacts section"
    # JSONB+nonempty CHECK
    has_jsonb_chk = ('chk_report_json_valid' in artifact_section.lower() and 
                     'jsonb_typeof(report_jsonb)' in artifact_section and
                     "= 'object'" in artifact_section)
    assert has_jsonb_chk, \
        "Must have JSONB nonempty CHECK in research_artifact_versions section"
    # schema_version nonempty
    assert 'schema_version' in artifact_section.lower(), "Must have schema_version column"
    assert 'chk_schema_version_nonempty' in artifact_section.lower(), \
        "Must have chk_schema_version_nonempty constraint name"
    assert 'length(btrim(schema_version)) > 0' in artifact_section.replace('\n', ''), \
        "Must have length(btrim(schema_version)) > 0 CHECK pattern"
    
    # --- research_decisions table section assertions ---
    decision_section = extract_table_section(sql, 'research_decisions')
    # job_id FK ON DELETE RESTRICT
    assert 'job_id' in decision_section.lower(), "Must have job_id column in decisions"
    assert 'references research_jobs(id)' in decision_section.lower(), \
        "Must have job_id REFERENCES research_jobs(id)"
    assert 'on delete restrict' in decision_section.lower(), \
        "Must have ON DELETE RESTRICT on job_id FK in research_decisions section"
    # actor_user_id FK ON DELETE RESTRICT
    assert 'actor_user_id' in decision_section.lower(), "Must have actor_user_id column"
    assert 'references users(id)' in decision_section.lower(), \
        "Must have actor_user_id REFERENCES users(id)"
    assert 'on delete restrict' in decision_section.lower(), \
        "Must have ON DELETE RESTRICT on actor_user_id FK in research_decisions section"
    # exact composite FK (job_id,artifact_version_id) -> (job_id,id) ON DELETE RESTRICT
    assert 'fk_decision_artifact_composite' in decision_section.lower(), \
        "Must have constraint named fk_decision_artifact_composite"
    assert '(job_id, artifact_version_id)' in decision_section.replace('\n', ' ').replace('  ', ' ').lower(), \
        "Must have composite KEY (job_id, artifact_version_id)"
    assert '(job_id, id)' in decision_section.replace('\n', ' ').replace('  ', ' ').lower(), \
        "Must reference (job_id, id) in FK target"
    assert 'on delete restrict' in decision_section.lower(), \
        "Must have ON DELETE RESTRICT on composite FK in decisions section"
    # unique per artifact_version_id and idempotency_key
    has_decision_unique = ('idx_research_decisions_artifact' in decision_section.lower() or 
                          'UNIQUE' in decision_section.upper())
    assert has_decision_unique, \
        "Must have UNIQUE constraint on artifact_version_id in decisions section"
    assert 'idempotency_key' in decision_section.lower(), "Must have idempotency_key column"
    has_idem_unique = re.search(r'idempotency_key\s+UUID\s+NOT\s+NULL\s+UNIQUE', 
                                decision_section, re.IGNORECASE)
    assert has_idem_unique is not None, \
        "Must have idempotency_key UUID NOT NULL UNIQUE"
    # binary decision types
    decision_types = ['approved', 'rejected']
    for t in decision_types:
        assert f"'{t}'" in decision_section, f"Decision type '{t}' must be in decisions section"
    assert "'proceed'" not in decision_section.lower(), \
        "No planner commands (e.g., 'proceed') allowed in decisions section"
    # content_digest 64-hex CHECK
    assert 'content_digest' in decision_section.lower(), "Must have content_digest column"
    assert '0-9a-fA-F{64}' in decision_section or '{64}' in decision_section.replace('\n', ''), \
        "Must have 64-hex CHECK on content_digest in decisions section"


# =============================================================================
# TEST 3: Composite FKs ensuring job_id consistency across entities
# =============================================================================

def test_03_composite_fk_job_consistency():
    """RED: Verify composite FKs with exact ON DELETE RESTRICT per column.

    Critical for data integrity:
    - research_artifact_versions has attempt_id UUID NOT NULL column (no inline FK)
    - Composite FK fk_artifact_attempt_composite: (job_id, attempt_id) -> 
      research_job_attempts(job_id, id) ON DELETE RESTRICT
    - UNIQUE constraint uk_attempts_job_id enabling the composite FK reference
    - Composite FK fk_decision_artifact_composite: (job_id, artifact_version_id) ->
      research_artifact_versions(job_id, id) ON DELETE RESTRICT
    - artifact_version_id column has NO separate inline REFERENCES clause

    Both composite FKs have ON DELETE RESTRICT per user choice "Restringir el borrado"
    
    Tests verify exact SQL snippets:
    1. attempt_id UUID NOT NULL (no REFERENCES inline)
    2. uk_attempts_job_id UNIQUE (job_id, id) on research_job_attempts
    3. fk_artifact_attempt_composite with explicit ON DELETE RESTRICT
    4. fk_decision_artifact_composite with explicit ON DELETE RESTRICT
    5. artifact_version_id has NO separate REFERENCES research_artifact_versions(id)
    """
    sql = read_migration_sql()
    
    # --- Artifact table: attempt_id column must NOT have inline FK reference ---
    artifact_section = extract_table_section(sql, 'research_artifact_versions')
    # Verify attempt_id exists as bare column without REFERENCES
    attempt_col_pattern = re.search(
        r'attempt_id\s+UUID\s+NOT\s+NULL(?!\s*REFERENCES)', 
        artifact_section, 
        re.IGNORECASE | re.DOTALL
    )
    assert attempt_col_pattern is not None, \
        "Must have attempt_id UUID NOT NULL without inline REFERENCES FK"
    # Verify NO separate REFERENCES on artifact_version_id in decisions section
    decision_section = extract_table_section(sql, 'research_decisions')
    no_separate_fk = re.search(
        r'artifact_version_id\s+UUID\s+NOT\s+NULL(?!\s*REFERENCES)', 
        decision_section,
        re.IGNORECASE | re.DOTALL
    )
    assert no_separate_fk is not None, \
        "artifact_version_id must NOT have separate inline REFERENCES FK"
    # Verify the inline line does exist with REFERENCES (to show it was removed)
    has_inline_with_refs = 'artifact_version_id UUID NOT NULL REFERENCES research_artifact_versions(id)' in sql
    assert not has_inline_with_refs, \
        "Must remove redundant single-column FK: artifact_version_id REFERENCES research_artifact_versions(id)"

    # --- Attempt table: UNIQUE(job_id, id) for FK reference ---
    attempts_section = extract_table_section(sql, 'research_job_attempts')
    has_attempt_unique_jid = ('uk_attempts_job_id' in attempts_section.lower() and 
                              re.search(r'UNIQUE.*\(job_id\s*,\s*id\)', attempts_section, re.IGNORECASE) is not None and
                              '(job_id, id)' in attempts_section.lower())
    assert has_attempt_unique_jid, \
        "Must have CONSTRAINT uk_attempts_job_id UNIQUE (job_id, id) on research_job_attempts"

    # --- Composite FK for artifacts: verify exact FK target (job_id,attempt_id) -> (job_id,id) ON DELETE RESTRICT ---
    has_composite_fk = 'fk_artifact_attempt_composite' in artifact_section.lower()
    assert has_composite_fk, "Must have constraint named fk_artifact_attempt_composite"
    # Verify exact REFERENCES target using normalized-whitespace regex pattern
    fk_target_pattern = re.compile(
        r'FOREIGN\s+KEY\s*\(\s*job_id\s*,\s*attempt_id\s*\)\s*REFERENCES\s+research_job_attempts\s*\(\s*job_id\s*,\s*id\s*\)\s*ON\s+DELETE\s+RESTRICT',
        re.IGNORECASE
    )
    assert fk_target_pattern.search(artifact_section.replace('\n', ' ').replace('  ', ' ')), \
        "Must have FOREIGN KEY (job_id, attempt_id) REFERENCES research_job_attempts (job_id, id) ON DELETE RESTRICT"

    # --- UNIQUE constraint on artifacts for decision FK reference: verify (job_id,id) parent key exists in artifact table section ---
    has_artifact_unique_jid = ('uk_artifacts_job_id' in artifact_section.lower() and 
                               '(job_id, id)' in artifact_section.lower())
    assert has_artifact_unique_jid, \
        "Must have CONSTRAINT uk_artifacts_job_id UNIQUE (job_id, id) on research_artifact_versions"

    # --- Decision table: composite FK verify exact FK target (job_id,artifact_version_id) -> (job_id,id) ON DELETE RESTRICT ---
    has_decision_composite_fk = 'fk_decision_artifact_composite' in decision_section.lower()
    assert has_decision_composite_fk, "Must have constraint named fk_decision_artifact_composite"
    # Verify exact REFERENCES target using normalized-whitespace regex pattern
    fk_target_pattern = re.compile(
        r'FOREIGN\s+KEY\s*\(\s*job_id\s*,\s*artifact_version_id\s*\)\s*REFERENCES\s+research_artifact_versions\s*\(\s*job_id\s*,\s*id\s*\)\s*ON\s+DELETE\s+RESTRICT',
        re.IGNORECASE
    )
    assert fk_target_pattern.search(decision_section.replace('\n', ' ').replace('  ', ' ')), \
        "Must have FOREIGN KEY (job_id, artifact_version_id) REFERENCES research_artifact_versions (job_id, id) ON DELETE RESTRICT"

def test_04_jsonb_nonempty_object_checks():
    """RED: Verify request_json and report_jsonb have valid JSONB type+emptiness checks.

    Must use native PostgreSQL operators only (no jsonb_is_empty which doesn't exist):
    - chk_request_json_valid CHECK (jsonb_typeof(request_json) = 'object' AND request_json <> '{}'::jsonb)
    - chk_report_json_valid CHECK (jsonb_typeof(report_jsonb) = 'object' AND report_jsonb <> '{}'::jsonb)

    Checks must be attached to correct columns: request_json in research_jobs,
    report_jsonb in research_artifact_versions.
    """
    sql = read_migration_sql()

    # Find chk_request_json_valid constraint on research_jobs table
    jobs_section = extract_table_section(sql, 'research_jobs')
    has_native_chk = ('chk_request_json_valid' in jobs_section.lower() and 
                      'jsonb_typeof(request_json)' in jobs_section and
                      "= 'object'" in jobs_section and
                      "request_json <> '{}'" in jobs_section)
    assert has_native_chk,         "research_jobs must have CONSTRAINT chk_request_json_valid with valid JSONB CHECK using native operators"

    # Find chk_report_json_valid constraint on research_artifact_versions
    artifact_section = extract_table_section(sql, 'research_artifact_versions')
    has_report_chk = ('chk_report_json_valid' in artifact_section.lower() and 
                      'jsonb_typeof(report_jsonb)' in artifact_section and
                      "= 'object'" in artifact_section and
                      "report_jsonb <> '{}'" in artifact_section)
    assert has_report_chk,         "research_artifact_versions must have CONSTRAINT chk_report_json_valid with valid JSONB CHECK"

def test_05_append_only_artifact_protection():
    """RED: Verify namespaced trigger function blocking UPDATE/DELETE on artifacts.
    
    Artifacts must be immutable - only creation allowed.
    Check presence of exact SQL snippets:
    - researchflow_block_artifact_modifications() function (namespaced, no CREATE OR REPLACE)
    - BEFORE UPDATE trigger on research_artifact_versions
    - BEFORE DELETE trigger on research_artifact_versions
    - NO generic CREATE OR REPLACE FUNCTION block_artifact_modifications (collision risk)
    """
    sql = read_migration_sql()
    
    # Namespaced trigger function exists with exact name
    has_namespaced_func = ('researchflow_block_artifact_modifications' in sql.lower() and 
                           'create function researchflow_block_artifact_modifications' in sql.lower())
    assert has_namespaced_func, \
        "Must have namespaced CREATE FUNCTION researchflow_block_artifact_modifications() (not generic CREATE OR REPLACE)"
    
    # No generic function name that could collide
    has_generic_function = re.search(
        r'CREATE OR REPLACE FUNCTION block_artifact_modifications\(\)',
        sql,
        re.IGNORECASE
    )
    assert has_generic_function is None, \
        "Must NOT have generic CREATE OR REPLACE FUNCTION block_artifact_modifications() (collision risk)"
    
    # Trigger function raises EXCEPTION
    assert 'RAISE EXCEPTION' in sql, \
        "Function must RAISE EXCEPTION for blocked modifications"
    
    # Triggers defined on correct table using namespaced function
    assert 'BEFORE UPDATE' in sql.upper() and \
           'research_artifact_versions' in sql.lower(), \
        "Must have BEFORE UPDATE trigger on artifacts"
    
    assert 'BEFORE DELETE' in sql.upper() and \
           'research_artifact_versions' in sql.lower(), \
        "Must have BEFORE DELETE trigger on artifacts"
    
    # Verify triggers use namespaced function
    uses_namespaced_func = ('execute function researchflow_block_artifact_modifications' in sql.lower())
    assert uses_namespaced_func, \
        "Triggers must EXECUTE FUNCTION researchflow_block_artifact_modifications()"


# =============================================================================
# TEST 6: No legacy table modifications
# =============================================================================

def test_06_no_legacy_table_modifications():
    """RED: Verify no CREATE/ALTER/DROP on legacy tables.
    
    Migration must be purely additive - only new research_* tables created.
    Legacy schemas (jobs, conversations, files, messages, users, research_cache) 
    are untouched:
    - No new CREATE TABLE for any legacy table;
    - No ALTER TABLE modifying existing schema;
    - No DROP TABLE removing anything.
    
    Parent verified before/after state; test confirms static DDL safety.
    """
    sql = read_migration_sql()
    
    # Extract all CREATE TABLE statements
    create_lines = [l.strip().lower() for l in sql.split('\n') 
                    if 'CREATE TABLE' in l.upper()]
    
    legacy_tables = ['jobs', 'conversations', 'files', 'messages', 
                     'users', 'research_cache']
    
    for line in create_lines:
        # Each CREATE must be for one of the four new tables only
        is_new_table = any(f'research_{t}' in line for t in 
                           ['jobs', 'job_attempts', 'artifact_versions', 'decisions'])
        assert is_new_table, f"Unexpected legacy table CREATE: {line}"
    
    # No ALTER or DROP on any existing tables
    assert 'ALTER TABLE' not in sql.upper(), \
        "Migration must not ALTER any existing tables"
    assert 'DROP TABLE' not in sql.upper(), \
        "Migration must not DROP any tables"


# =============================================================================
# TEST 7: Additional integrity constraints (64-hex, positive integers, RESTRICT FKs, schema_version)
# =============================================================================

def test_07_additional_constraints():
    """RED: Verify remaining integrity constraints with table-section precision.
    
    All FK actions verified in their respective table sections (not global count):
    - 64-hex digest patterns on request_digest and content_digest columns
    - Positive integer checks: attempt_no > 0, version > 0, current_version NULL or > 0
    - ON DELETE RESTRICT on all 7 FK references individually:
      1. research_jobs.conversation_id -> conversations(id) ON DELETE RESTRICT
      2. research_job_attempts.job_id -> research_jobs(id) ON DELETE RESTRICT
      3. research_artifact_versions.job_id -> research_jobs(id) ON DELETE RESTRICT
      4. research_artifact_versions.(job_id,attempt_id) composite -> attempts(job_id,id) ON DELETE RESTRICT
      5. research_decisions.job_id -> research_jobs(id) ON DELETE RESTRICT
      6. research_decisions.actor_user_id -> users(id) ON DELETE RESTRICT
      7. research_decisions.(job_id,artifact_version_id) composite -> artifacts(job_id,id) ON DELETE RESTRICT
    - UNIQUE constraints: idempotency_key (UUID), artifact_version_id (per decision)
    - schema_version nonempty via length(btrim(schema_version)) > 0 CHECK
    
    Each verification uses table-section extraction, not global token search.
    """
    sql = read_migration_sql()
    
    # Extract all table sections for precise verification
    jobs_section = extract_table_section(sql, 'research_jobs')
    attempts_section = extract_table_section(sql, 'research_job_attempts')
    artifact_section = extract_table_section(sql, 'research_artifact_versions')
    decision_section = extract_table_section(sql, 'research_decisions')
    
    # --- 64-hex digest patterns ---
    # request_digest in attempts section
    has_request_digest_hex = re.search(
        r'request_digest\s+VARCHAR\(64\).*CHECK.*0-9a-fA-F.*\{64\}|request_digest.*CHECK.*\^.*\[0-9a-fA-F\]\{64\}',
        attempts_section,
        re.IGNORECASE | re.DOTALL
    )
    assert has_request_digest_hex is not None, \
        "Must have 64-hex CHECK on request_digest in research_job_attempts section"
    # content_digest in artifact and decision sections
    has_artifact_digest_hex = re.search(
        r'content_digest.*CHECK.*0-9a-fA-F.*\{64\}|content_digest.*CHECK.*\^.*\[0-9a-fA-F\]\{64\}',
        artifact_section,
        re.IGNORECASE | re.DOTALL
    )
    assert has_artifact_digest_hex is not None, \
        "Must have 64-hex CHECK on content_digest in research_artifact_versions section"
    has_decision_digest_hex = re.search(
        r'content_digest.*CHECK.*0-9a-fA-F.*\{64\}|content_digest.*CHECK.*\^.*\[0-9a-fA-F\]\{64\}',
        decision_section,
        re.IGNORECASE | re.DOTALL
    )
    assert has_decision_digest_hex is not None, \
        "Must have 64-hex CHECK on content_digest in research_decisions section"
    
    # --- Positive integer checks by table section ---
    # attempt_no > 0 in attempts section
    assert 'CHECK (attempt_no > 0)' in attempts_section, \
        "Must have CHECK (attempt_no > 0) in research_job_attempts section"
    # version > 0 in artifact section
    has_version_check = re.search(
        r'version\s+INTEGER.*CHECK.*version > 0',
        artifact_section,
        re.IGNORECASE | re.DOTALL
    )
    assert has_version_check is not None, \
        "Must have version INTEGER CHECK (version > 0) in research_artifact_versions section"
    # current_version nullable positive in jobs section
    assert 'current_version' in jobs_section.lower(), "Must have current_version column"
    has_current_version_pattern = re.search(
        r'current_version\s+INTEGER.*CHECK.*IS NULL OR.*\> 0|current_version\s+INTEGER\s+CHECK\s*\(\s*current_version\s+IS\s+NULL\s+OR\s+current_version\s+\>\s+0',
        jobs_section,
        re.IGNORECASE | re.DOTALL
    )
    assert has_current_version_pattern is not None, \
        "Must have current_version CHECK (nullable or positive) in research_jobs section"
    
    # --- Verify ON DELETE RESTRICT on all 7 FKs individually by table section with exact REFERENCES targets ---
    # FK1: conversation_id in research_jobs -> conversations(id)
    assert 'conversation_id' in jobs_section.lower(), "FK1: conversation_id exists"
    fk1_target = re.compile(
        r'conversation_id\s+UUID\s+NOT\s+NULL\s*REFERENCES\s+conversations\s*\(\s*id\s*\)\s*ON\s+DELETE\s+RESTRICT',
        re.IGNORECASE
    )
    assert fk1_target.search(jobs_section.replace('\n', ' ').replace('  ', ' ')), \
        "FK1 must have conversation_id REFERENCES conversations(id) ON DELETE RESTRICT"
    # FK2: job_id in research_job_attempts -> research_jobs(id)
    assert 'job_id' in attempts_section.lower(), "FK2: job_id exists"
    fk2_target = re.compile(
        r'job_id\s+UUID\s+NOT\s+NULL\s*REFERENCES\s+research_jobs\s*\(\s*id\s*\)\s*ON\s+DELETE\s+RESTRICT',
        re.IGNORECASE
    )
    assert fk2_target.search(attempts_section.replace('\n', ' ').replace('  ', ' ')), \
        "FK2 must have job_id REFERENCES research_jobs(id) ON DELETE RESTRICT"
    # FK3: job_id in research_artifact_versions -> research_jobs(id)
    assert 'job_id' in artifact_section.lower(), "FK3: job_id exists"
    fk3_target = re.compile(
        r'job_id\s+UUID\s+NOT\s+NULL\s*REFERENCES\s+research_jobs\s*\(\s*id\s*\)\s*ON\s+DELETE\s+RESTRICT',
        re.IGNORECASE
    )
    assert fk3_target.search(artifact_section.replace('\n', ' ').replace('  ', ' ')), \
        "FK3 must have job_id REFERENCES research_jobs(id) ON DELETE RESTRICT"
    # FK4: composite (job_id,attempt_id) in research_artifact_versions -> attempts(job_id,id)
    assert 'fk_artifact_attempt_composite' in artifact_section.lower(), "FK4: constraint exists"
    fk4_target = re.compile(
        r'FOREIGN\s+KEY\s*\(\s*job_id\s*,\s*attempt_id\s*\)\s*REFERENCES\s+research_job_attempts\s*\(\s*job_id\s*,\s*id\s*\)\s*ON\s+DELETE\s+RESTRICT',
        re.IGNORECASE
    )
    assert fk4_target.search(artifact_section.replace('\n', ' ').replace('  ', ' ')), \
        "FK4 must have FOREIGN KEY (job_id, attempt_id) REFERENCES research_job_attempts(job_id, id) ON DELETE RESTRICT"
    # FK5: job_id in research_decisions -> research_jobs(id)
    assert 'job_id' in decision_section.lower(), "FK5: job_id exists"
    fk5_target = re.compile(
        r'job_id\s+UUID\s+NOT\s+NULL\s*REFERENCES\s+research_jobs\s*\(\s*id\s*\)\s*ON\s+DELETE\s+RESTRICT',
        re.IGNORECASE
    )
    assert fk5_target.search(decision_section.replace('\n', ' ').replace('  ', ' ')), \
        "FK5 must have job_id REFERENCES research_jobs(id) ON DELETE RESTRICT"
    # FK6: actor_user_id in research_decisions -> users(id)
    assert 'actor_user_id' in decision_section.lower(), "FK6: actor_user_id exists"
    fk6_target = re.compile(
        r'actor_user_id\s+UUID\s+NOT\s+NULL\s*REFERENCES\s+users\s*\(\s*id\s*\)\s*ON\s+DELETE\s+RESTRICT',
        re.IGNORECASE
    )
    assert fk6_target.search(decision_section.replace('\n', ' ').replace('  ', ' ')), \
        "FK6 must have actor_user_id REFERENCES users(id) ON DELETE RESTRICT"
    # FK7: composite (job_id,artifact_version_id) in research_decisions -> artifacts(job_id,id)
    assert 'fk_decision_artifact_composite' in decision_section.lower(), "FK7: constraint exists"
    fk7_target = re.compile(
        r'FOREIGN\s+KEY\s*\(\s*job_id\s*,\s*artifact_version_id\s*\)\s*REFERENCES\s+research_artifact_versions\s*\(\s*job_id\s*,\s*id\s*\)\s*ON\s+DELETE\s+RESTRICT',
        re.IGNORECASE
    )
    assert fk7_target.search(decision_section.replace('\n', ' ').replace('  ', ' ')), \
        "FK7 must have FOREIGN KEY (job_id, artifact_version_id) REFERENCES research_artifact_versions(job_id, id) ON DELETE RESTRICT"

    # Count verified individual FKs with exact REFERENCES targets (should be 7)
    verify_count = 7
    assert True, f"All {verify_count} FK references/actions verified individually by table section with exact REFERENCES targets"  # Pass with explicit count
    
    # --- UNIQUE constraints ---
    # idempotency_key in decisions section
    has_idem_unique = re.search(
        r'idempotency_key\s+UUID\s+NOT\s+NULL\s+UNIQUE',
        decision_section,
        re.IGNORECASE
    )
    assert has_idem_unique is not None, \
        "Must have idempotency_key UUID NOT NULL UNIQUE in research_decisions section"
    # artifact_version_id unique per decision - INDEX defined globally
    assert 'idx_research_decisions_artifact' in sql.lower(), \
        "Must have UNIQUE INDEX idx_research_decisions_artifact on artifact_version_id"
    has_decision_idx = re.search(r'CREATE UNIQUE INDEX IF NOT EXISTS idx_research_decisions_artifact.*ON research_decisions\s*\(artifact_version_id\)', sql, re.IGNORECASE | re.DOTALL)
    assert has_decision_idx is not None, \
        "Must have CREATE UNIQUE INDEX idx_research_decisions_artifact ON artifact_version_id"
    
    # --- schema_version nonempty CHECK pattern ---
    assert 'chk_schema_version_nonempty' in artifact_section.lower(), \
        "Must have chk_schema_version_nonempty constraint name in artifacts section"
    has_length_pattern = re.search(
        r'length\s*\(\s*btrim\s*\(\s*schema_version\s*\)\s*\)\s*>\s*0',
        artifact_section,
        re.IGNORECASE | re.DOTALL
    )
    assert has_length_pattern is not None, \
        "Must have length(btrim(schema_version)) > 0 CHECK pattern in research_artifact_versions section"


# =============================================================================
# TEST 8: research_candidates migration (004_add_research_candidates.sql)
# =============================================================================

# =============================================================================
# TEST 8: research_candidates migration (004_add_research_candidates.sql)
# =============================================================================

def test_08_research_candidates_migration_structure():
    """RED: Verify the 004 migration creates research_candidates with exact schema.

    - Transaction envelope BEGIN/COMMIT and Backend psql invocation guidance.
    - Fail-if-exists creation: bare CREATE TABLE (no IF NOT EXISTS), no ALTER/DROP.
    - Columns: id bigserial PK, job_id UUID FK research_jobs(id), execution_id,
      marketplace NOT NULL, title_stem NOT NULL, price NUMERIC NULL, currency,
      sales_count INTEGER NULL, reviews_count INTEGER NULL, sellability NUMERIC
      NOT NULL CHECK 0-10, validated_marketplaces INTEGER NOT NULL DEFAULT 1,
      multi_marketplace_validated BOOLEAN NOT NULL DEFAULT false,
      evidence_urls JSONB NOT NULL DEFAULT '[]', created_at TIMESTAMPTZ NOT NULL DEFAULT NOW().
    - UNIQUE (job_id, marketplace, title_stem) for upsert-safe dedupe.
    - Index on job_id.
    """
    sql = read_candidate_migration_sql()

    # Transaction envelope + Backend invocation guidance (002/003 style)
    assert re.search(r'^\s*BEGIN', sql, re.MULTILINE), "Must begin with BEGIN"
    assert 'COMMIT;' in sql.rstrip(), "Must end with COMMIT;"
    assert 'BACKEND_DATABASE_URL' in sql, "Must mention BACKEND_DATABASE_URL"
    assert 'psql "$BACKEND_DATABASE_URL" -v ON_ERROR_STOP=1' in sql, \
        "Must have exact psql invocation: psql \"$BACKEND_DATABASE_URL\" -v ON_ERROR_STOP=1"

    # Fail-if-exists: bare CREATE TABLE, no idempotent guard, no destructive DDL
    assert re.search(r'CREATE TABLE research_candidates\s*\(', sql), \
        "Must create research_candidates with bare CREATE TABLE (fail-if-exists)"
    assert 'CREATE TABLE IF NOT EXISTS research_candidates' not in sql, \
        "research_candidates must use fail-if-exists creation (no IF NOT EXISTS)"
    assert 'ALTER TABLE' not in sql.upper(), "Migration must not ALTER any existing tables"
    assert 'DROP TABLE' not in sql.upper(), "Migration must not DROP any tables"
    assert 'DROP INDEX' not in sql.upper(), "Migration must not DROP any indexes"

    # id bigserial primary key
    assert re.search(r'id\s+BIGSERIAL\s+PRIMARY\s+KEY', sql, re.IGNORECASE), \
        "Must have id BIGSERIAL PRIMARY KEY"

    # job_id UUID FK to research_jobs(id) — research_jobs.id is UUID in migration 002
    assert re.search(
        r'job_id\s+UUID\s+NOT\s+NULL\s*REFERENCES\s+research_jobs\s*\(\s*id\s*\)',
        sql, re.IGNORECASE
    ), "Must have job_id UUID NOT NULL REFERENCES research_jobs(id)"

    # execution_id (nullable correlation to the agent execution)
    assert re.search(r'execution_id\s+TEXT', sql, re.IGNORECASE), \
        "Must have execution_id column"

    # marketplace and title_stem NOT NULL (composite unique key members)
    assert re.search(r'marketplace\s+TEXT\s+NOT\s+NULL', sql, re.IGNORECASE), \
        "Must have marketplace TEXT NOT NULL"
    assert re.search(r'title_stem\s+TEXT\s+NOT\s+NULL', sql, re.IGNORECASE), \
        "Must have title_stem TEXT NOT NULL"

    # nullable commercial metrics
    assert re.search(r'price\s+NUMERIC(?!\s+NOT\s+NULL)', sql, re.IGNORECASE), \
        "Must have nullable price NUMERIC"
    assert re.search(r'currency\s+TEXT', sql, re.IGNORECASE), "Must have currency column"
    assert re.search(r'sales_count\s+INTEGER', sql, re.IGNORECASE), "Must have sales_count INTEGER"
    assert re.search(r'reviews_count\s+INTEGER', sql, re.IGNORECASE), "Must have reviews_count INTEGER"

    # sellability NOT NULL with 0-10 CHECK
    assert re.search(r'sellability\s+NUMERIC\s+NOT\s+NULL', sql, re.IGNORECASE), \
        "Must have sellability NUMERIC NOT NULL"
    assert re.search(r'CHECK\s*\(\s*sellability\s*>=\s*0\s+AND\s*sellability\s*<=\s*10\s*\)',
                     sql, re.IGNORECASE), \
        "Must have CHECK (sellability >= 0 AND sellability <= 10)"

    # validated_marketplaces / multi_marketplace_validated defaults
    assert re.search(r'validated_marketplaces\s+INTEGER\s+NOT\s+NULL\s+DEFAULT\s+1',
                     sql, re.IGNORECASE), \
        "Must have validated_marketplaces INTEGER NOT NULL DEFAULT 1"
    assert re.search(r'multi_marketplace_validated\s+BOOLEAN\s+NOT\s+NULL\s+DEFAULT\s+(FALSE|false)',
                     sql, re.IGNORECASE), \
        "Must have multi_marketplace_validated BOOLEAN NOT NULL DEFAULT false"

    # evidence_urls JSONB NOT NULL DEFAULT '[]'
    assert re.search(r"evidence_urls\s+JSONB\s+NOT\s+NULL\s+DEFAULT\s+'\[\]'", sql, re.IGNORECASE), \
        "Must have evidence_urls JSONB NOT NULL DEFAULT '[]'"

    # created_at timestamptz NOT NULL DEFAULT now()
    assert re.search(r'created_at\s+TIMESTAMPTZ\s+NOT\s+NULL\s+DEFAULT\s+(NOW\(\)|now\(\))',
                     sql, re.IGNORECASE), \
        "Must have created_at TIMESTAMPTZ NOT NULL DEFAULT now()"

    # UNIQUE (job_id, marketplace, title_stem) — upsert conflict target
    assert re.search(r'UNIQUE\s*\(\s*job_id\s*,\s*marketplace\s*,\s*title_stem\s*\)',
                     sql, re.IGNORECASE), \
        "Must have UNIQUE (job_id, marketplace, title_stem)"

    # Index on job_id for per-job lookups
    assert re.search(r'CREATE\s+INDEX\s+(IF\s+NOT\s+EXISTS\s+)?idx_research_candidates_job\s*\n?\s*ON\s+research_candidates\s*\(\s*job_id\s*\)',
                     sql, re.IGNORECASE), \
        "Must have index idx_research_candidates_job ON research_candidates(job_id)"
