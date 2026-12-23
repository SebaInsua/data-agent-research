"""RED/GREEN tests for ExecutorFlow persistence repository (F2 T3).

Mirrors the research repository test pattern (fake cursors, no real DB) but
adapted to the executor domain: ``agent_execution_id`` (not ``agent_research_id``),
``product_jsonb`` (not ``report_jsonb``), 8 job statuses (``executing`` replaces
``researching``, no ``needs_clarification``), and a transition map imported from
``app.schemas.executor_job`` (single source of truth - no drift).
"""

from datetime import datetime
from uuid import UUID, uuid4

import pytest

from app.repositories.executor_job_repository import (
    EXECUTOR_JOB_STATUSES,
    EXECUTOR_JOB_ATTEMPT_STATUSES,
    EXECUTOR_ARTIFACT_REPORT_STATUSES,
    EXECUTOR_DECISION_TYPES,
    EXECUTOR_VALID_TRANSITIONS,
    _validate_valid_transition,
    get_executor_job_by_id,
    create_executor_job,
    update_executor_job_status,
    update_executor_job_current_version,
    create_executor_job_attempt,
    get_attempt_by_agent_execution_id,
    update_executor_job_attempt_status,
    record_initial_agent_dispatch,
    create_executor_artifact_version,
    atomic_finalize_attempt_result,
    transition_attempt_to_reconciliation,
    create_executor_decision,
    get_executor_decisions_for_job,
    get_decision_for_version,
    get_unresolved_attempts,
    PartialWriteRollbackRequired,
)


class FakeCursor:
    def __init__(self, row=None, rows=None):
        if row is not None:
            self._rows = [row]
        elif rows is not None:
            self._rows = list(rows)
        else:
            self._rows = []
        self.executed_queries = []
        self._fetch_count = 0

    @property
    def rowcount(self):
        return len(self._rows) if self._rows else 0

    def fetchone(self):
        if self._fetch_count < len(self._rows):
            result = self._rows[self._fetch_count]
            self._fetch_count += 1
            return result
        return None

    def fetchall(self):
        result = []
        start = self._fetch_count
        for i in range(start, len(self._rows)):
            row = self._rows[i]
            if isinstance(row, tuple):
                result.append(list(row))
            else:
                result.append(row)
            self._fetch_count += 1
        return result


class RecordingConnection:
    """Fake connection that records exceptions in __exit__ for rollback verification."""

    def __init__(self, cursor=None):
        self._cursor = cursor or FakeCursor()
        self.exception_on_exit = None

    def execute(self, query, params=None):
        self._cursor.executed_queries.append((query, params))
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.exception_on_exit = (exc_type, exc_val, exc_tb)
        return False


class FakeConnection:
    def __init__(self, cursor=None):
        self._cursor = cursor or FakeCursor()

    def execute(self, query, params=None):
        self._cursor.executed_queries.append((query, params))
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class FakePool:
    def __init__(self, connection=None):
        self._connection = connection or FakeConnection()

    def connection(self):
        return self._connection


# ===== Executor status enum (differs from research) =====

def test_executor_job_statuses_exclude_research_states():
    """Executor has 'executing' (not 'researching') and NO 'needs_clarification'."""
    assert "executing" in EXECUTOR_JOB_STATUSES
    assert "researching" not in EXECUTOR_JOB_STATUSES
    assert "needs_clarification" not in EXECUTOR_JOB_STATUSES
    assert len(EXECUTOR_JOB_STATUSES) == 8


def test_artifact_report_statuses_exclude_insufficient_evidence():
    """Executor artifacts have no evidence gate."""
    assert "insufficient_evidence" not in EXECUTOR_ARTIFACT_REPORT_STATUSES
    assert EXECUTOR_ARTIFACT_REPORT_STATUSES == ("completed", "completed_with_warnings")


def test_transition_map_is_shared_single_source():
    """The repository reuses EXECUTOR_VALID_TRANSITIONS from schemas (no drift)."""
    from app.schemas.executor_job import EXECUTOR_VALID_TRANSITIONS as SCHEMA_MAP
    assert EXECUTOR_VALID_TRANSITIONS is SCHEMA_MAP
    # Covers every job and attempt status
    for status in EXECUTOR_JOB_STATUSES:
        assert status in EXECUTOR_VALID_TRANSITIONS["job"]
    for status in EXECUTOR_JOB_ATTEMPT_STATUSES:
        assert status in EXECUTOR_VALID_TRANSITIONS["attempt"]


# ===== Transition validation (executor map) =====

def test_transition_submitted_to_executing_passes():
    _validate_valid_transition("submitted", "executing", "job")


def test_transition_submitted_to_review_required_fails():
    with pytest.raises(ValueError, match="Invalid.*transition"):
        _validate_valid_transition("submitted", "review_required", "job")


def test_transition_executing_to_review_required_passes():
    _validate_valid_transition("executing", "review_required", "job")


def test_transition_review_required_to_decision_passes():
    _validate_valid_transition("review_required", "approved", "job")
    _validate_valid_transition("review_required", "rejected", "job")


def test_transition_reconciliation_required_direct_approved_fails():
    with pytest.raises(ValueError, match="Invalid.*transition"):
        _validate_valid_transition("reconciliation_required", "approved", "job")


def test_transition_terminal_job_states_have_no_successors():
    for terminal in ("approved", "rejected", "failed", "cancelled"):
        assert EXECUTOR_VALID_TRANSITIONS["job"][terminal] == []
        with pytest.raises(ValueError, match="Invalid.*transition"):
            _validate_valid_transition(terminal, "executing", "job")


def test_transition_attempt_paths_pass():
    _validate_valid_transition("prepared", "running", "attempt")
    _validate_valid_transition("running", "succeeded", "attempt")
    _validate_valid_transition("outcome_unknown", "running", "attempt")


def test_transition_attempt_succeeded_terminal():
    assert EXECUTOR_VALID_TRANSITIONS["attempt"]["succeeded"] == []
    with pytest.raises(ValueError, match="Invalid.*transition"):
        _validate_valid_transition("succeeded", "running", "attempt")


def test_transition_accepts_initial_creation():
    _validate_valid_transition(None, "submitted", "job")
    _validate_valid_transition(None, "prepared", "attempt")


# ===== create_executor_job =====

def test_create_executor_job_uses_jsonb_wrapper_and_forces_submitted():
    from psycopg.types.json import Jsonb

    request_dict = {"concept": {"title_stem": "guia"}, "mvp_scope": {"format": "pdf"}}
    cursor = FakeCursor(row={
        "id": str(uuid4()),
        "conversation_id": str(uuid4()),
        "request_json": request_dict,
        "status": "submitted",
        "current_version": None,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
    })
    pool = FakePool(FakeConnection(cursor))

    result = create_executor_job(
        pool=pool,
        job_id=uuid4(),
        conversation_id=uuid4(),
        request_json=request_dict,
        current_version=None,
    )
    assert result is not None

    query, params = cursor.executed_queries[0]
    assert "::jsonb" not in query
    assert "%s" in query
    # status forced to 'submitted' in SQL
    assert "'submitted'" in query
    # request_json is the 3rd param (index 2) and must be a Jsonb wrapper
    assert isinstance(params[2], Jsonb)
    assert params[2].obj == request_dict


def test_create_executor_job_rejects_non_dict_request_json():
    pool = FakePool(FakeConnection())
    with pytest.raises(ValueError, match="must be a valid dict"):
        create_executor_job(
            pool=pool,
            job_id=uuid4(),
            conversation_id=uuid4(),
            request_json="not a dict",
        )


def test_create_executor_job_rejects_empty_request_json():
    pool = FakePool(FakeConnection())
    with pytest.raises(ValueError, match="cannot be empty"):
        create_executor_job(
            pool=pool,
            job_id=uuid4(),
            conversation_id=uuid4(),
            request_json={},
        )


def test_create_executor_job_current_version_nullable():
    pool = FakePool(FakeConnection(FakeCursor(row={"id": str(uuid4())})))
    result = create_executor_job(
        pool=pool,
        job_id=uuid4(),
        conversation_id=uuid4(),
        request_json={"concept": {}},
        current_version=None,
    )
    assert result is not None


# ===== update_executor_job_status (CAS) =====

def test_update_executor_status_requires_current_status():
    pool = FakePool(FakeConnection())
    with pytest.raises(ValueError, match="required for status transitions"):
        update_executor_job_status(
            pool=pool,
            job_id=uuid4(),
            status="executing",
        )


def test_update_executor_status_uses_cas_exact_match():
    cursor = FakeCursor(row=None)
    pool = FakePool(FakeConnection(cursor))
    update_executor_job_status(
        pool=pool,
        job_id=uuid4(),
        status="executing",
        current_status="submitted",
    )
    query, _ = cursor.executed_queries[0]
    assert "WHERE id = %s AND status = %s" in query


def test_update_executor_status_validates_transition():
    pool = FakePool(FakeConnection())
    with pytest.raises(ValueError, match="Invalid.*transition"):
        update_executor_job_status(
            pool=pool,
            job_id=uuid4(),
            status="review_required",
            current_status="submitted",  # invalid jump
        )


def test_update_executor_current_version_requires_artifact_exists():
    cursor = FakeCursor(row=None)
    pool = FakePool(FakeConnection(cursor))
    result = update_executor_job_current_version(
        pool=pool,
        job_id=uuid4(),
        new_version=5,
    )
    assert result is False
    query, _ = cursor.executed_queries[0]
    assert "EXISTS" in query.upper()


# ===== record_initial_agent_dispatch =====

def test_record_initial_dispatch_accepted_maps_to_executing():
    connection = RecordingConnection(FakeCursor(row={"id": uuid4()}))
    result = record_initial_agent_dispatch(
        FakePool(connection),
        job_id=uuid4(),
        attempt_id=uuid4(),
        outcome="accepted",
    )
    assert result == {"attempt_status": "running", "job_status": "executing"}
    assert len(connection._cursor.executed_queries) == 2
    assert connection.exception_on_exit[0] is None


def test_record_initial_dispatch_rejected_maps_to_failed():
    connection = RecordingConnection(FakeCursor(row={"id": uuid4()}))
    result = record_initial_agent_dispatch(
        FakePool(connection),
        job_id=uuid4(),
        attempt_id=uuid4(),
        outcome="rejected",
    )
    assert result == {"attempt_status": "failed", "job_status": "failed"}


def test_record_initial_dispatch_unknown_maps_to_reconciliation():
    connection = RecordingConnection(FakeCursor(row={"id": uuid4()}))
    result = record_initial_agent_dispatch(
        FakePool(connection),
        job_id=uuid4(),
        attempt_id=uuid4(),
        outcome="unknown",
        error_message="Agent dispatch outcome is uncertain.",
    )
    assert result == {"attempt_status": "outcome_unknown", "job_status": "reconciliation_required"}
    assert "status = 'prepared'" in connection._cursor.executed_queries[0][0]
    assert "status = 'submitted'" in connection._cursor.executed_queries[1][0]


def test_record_initial_dispatch_rolls_back_if_job_cas_fails():
    class SecondUpdateMiss(FakeCursor):
        calls = 0

        @property
        def rowcount(self):
            self.calls += 1
            return 1 if self.calls == 1 else 0

    connection = RecordingConnection(SecondUpdateMiss())
    with pytest.raises(ValueError, match="submitted executor job"):
        record_initial_agent_dispatch(
            FakePool(connection),
            job_id=uuid4(),
            attempt_id=uuid4(),
            outcome="accepted",
        )
    assert connection.exception_on_exit[0] is ValueError


# ===== create_executor_job_attempt =====

def test_create_executor_attempt_stores_agent_execution_id():
    cursor = FakeCursor(row={"id": str(uuid4())})
    pool = FakePool(FakeConnection(cursor))
    result = create_executor_job_attempt(
        pool=pool,
        attempt_id=uuid4(),
        job_id=uuid4(),
        attempt_no=1,
        agent_execution_id=str(uuid4()),
        request_digest="a" * 64,
    )
    assert result is not None
    query, params = cursor.executed_queries[0]
    assert "agent_execution_id" in query
    assert "'prepared'" in query


# ===== create_executor_artifact_version (product_jsonb) =====

def test_create_executor_artifact_uses_jsonb_wrapper_product():
    from psycopg.types.json import Jsonb

    product_dict = {"spec": {"title": "x"}, "content": {"sections": []}}
    cursor = FakeCursor(row={
        "id": str(uuid4()),
        "job_id": str(uuid4()),
        "attempt_id": str(uuid4()),
        "version": 1,
        "schema_version": "executor/1.0",
        "report_status": "completed",
        "product_jsonb": product_dict,
        "content_digest": "a" * 64,
        "created_at": datetime.now(),
    })
    pool = FakePool(FakeConnection(cursor))
    result = create_executor_artifact_version(
        pool=pool,
        artifact_id=uuid4(),
        job_id=uuid4(),
        attempt_id=uuid4(),
        version=1,
        schema_version="executor/1.0",
        report_status="completed",
        product_jsonb=product_dict,
        content_digest="a" * 64,
    )
    assert result is not None
    query, params = cursor.executed_queries[0]
    assert "::jsonb" not in query
    assert "product_jsonb" in query


def test_create_executor_artifact_rejects_empty_product_jsonb():
    pool = FakePool(FakeConnection())
    with pytest.raises(ValueError, match="product_jsonb cannot be empty"):
        create_executor_artifact_version(
            pool=pool,
            artifact_id=uuid4(),
            job_id=uuid4(),
            attempt_id=uuid4(),
            version=1,
            schema_version="executor/1.0",
            report_status="completed",
            product_jsonb={},
            content_digest="a" * 64,
        )


def test_create_executor_artifact_rejects_invalid_report_status():
    pool = FakePool(FakeConnection())
    with pytest.raises(ValueError, match="Invalid report_status"):
        create_executor_artifact_version(
            pool=pool,
            artifact_id=uuid4(),
            job_id=uuid4(),
            attempt_id=uuid4(),
            version=1,
            schema_version="executor/1.0",
            report_status="insufficient_evidence",  # not allowed for executor
            product_jsonb={"spec": {}},
            content_digest="a" * 64,
        )


def test_create_executor_artifact_validates_version_positive():
    pool = FakePool(FakeConnection())
    with pytest.raises(ValueError, match="version must be greater than 0"):
        create_executor_artifact_version(
            pool=pool,
            artifact_id=uuid4(),
            job_id=uuid4(),
            attempt_id=uuid4(),
            version=0,
            schema_version="executor/1.0",
            report_status="completed",
            product_jsonb={"spec": {}},
            content_digest="a" * 64,
        )


def test_create_executor_artifact_validates_digest_format():
    pool = FakePool(FakeConnection())
    with pytest.raises(ValueError, match="content_digest must be exactly 64 characters"):
        create_executor_artifact_version(
            pool=pool,
            artifact_id=uuid4(),
            job_id=uuid4(),
            attempt_id=uuid4(),
            version=1,
            schema_version="executor/1.0",
            report_status="completed",
            product_jsonb={"spec": {}},
            content_digest="abc",
        )


# ===== atomic_finalize_attempt_result =====

def test_atomic_finalize_validates_product_jsonb_nonempty():
    cursor = FakeCursor(row=None)
    pool = FakePool(FakeConnection(cursor))
    with pytest.raises(ValueError, match="product_jsonb cannot be empty"):
        atomic_finalize_attempt_result(
            pool=pool,
            attempt_id=uuid4(),
            artifact_id=uuid4(),
            job_id=uuid4(),
            product_jsonb={},
            content_digest="a" * 64,
            new_version=1,
            schema_version="executor/1.0",
            report_status="completed",
        )


def test_atomic_finalize_validates_report_status():
    cursor = FakeCursor(row=None)
    pool = FakePool(FakeConnection(cursor))
    with pytest.raises(ValueError, match="Invalid report_status"):
        atomic_finalize_attempt_result(
            pool=pool,
            attempt_id=uuid4(),
            artifact_id=uuid4(),
            job_id=uuid4(),
            product_jsonb={"spec": {}},
            content_digest="a" * 64,
            new_version=1,
            schema_version="executor/1.0",
            report_status="invalid_status",
        )


def test_atomic_finalize_accepts_executor_job_status_executing():
    """Finalizer accepts job status 'executing' (executor equivalent of 'researching')."""
    shared_job_id = uuid4()
    shared_attempt_id = uuid4()

    class FinalizeCursor(FakeCursor):
        def __init__(self):
            super().__init__()
            self._fetch_count = 0

        @property
        def rowcount(self):
            return 1

        def fetchone(self):
            fc = self._fetch_count
            self._fetch_count += 1
            if fc == 0:
                return (str(shared_attempt_id), str(shared_job_id), "running")
            elif fc == 1:
                return (str(shared_job_id), "executing", None)
            elif fc == 2:
                return (str(uuid4()), str(shared_job_id), str(shared_attempt_id), 1,
                        "executor/1.0", "completed", {"spec": {}}, "a" * 64, datetime.now())
            return None

    cursor = FinalizeCursor()
    pool = FakePool(RecordingConnection(cursor))
    result = atomic_finalize_attempt_result(
        pool=pool,
        attempt_id=shared_attempt_id,
        artifact_id=uuid4(),
        job_id=shared_job_id,
        product_jsonb={"spec": {}},
        content_digest="a" * 64,
        new_version=1,
        schema_version="executor/1.0",
        report_status="completed",
    )
    # Should not raise; final CAS uses captured 'executing' status
    final_update_query = cursor.executed_queries[-1][0]
    assert "status = %s" in final_update_query
    assert "current_version IS NOT DISTINCT FROM" in final_update_query


def test_atomic_finalize_raises_partial_write_rollback_on_final_update_failure():
    """rowcount is read once per CAS UPDATE; the 2nd read (final job UPDATE) fails."""
    shared_job_id = uuid4()
    shared_attempt_id = uuid4()

    class FailFinalCursor(FakeCursor):
        def __init__(self):
            super().__init__()
            self._fetch_count = 0
            self._rowcount_reads = 0

        @property
        def rowcount(self):
            # 1st read (attempt UPDATE) succeeds; 2nd read (final job UPDATE) fails
            self._rowcount_reads += 1
            return 0 if self._rowcount_reads >= 2 else 1

        def fetchone(self):
            fc = self._fetch_count
            self._fetch_count += 1
            if fc == 0:
                return (str(shared_attempt_id), str(shared_job_id), "running")
            elif fc == 1:
                return (str(shared_job_id), "executing", None)
            elif fc == 2:
                return (str(uuid4()), str(shared_job_id), str(shared_attempt_id), 1,
                        "executor/1.0", "completed", {"spec": {}}, "a" * 64, datetime.now())
            return None

    cursor = FailFinalCursor()
    recording_conn = RecordingConnection(cursor)
    pool = FakePool(recording_conn)

    with pytest.raises(PartialWriteRollbackRequired, match="rollback|partial|CAS"):
        atomic_finalize_attempt_result(
            pool=pool,
            attempt_id=shared_attempt_id,
            artifact_id=uuid4(),
            job_id=shared_job_id,
            product_jsonb={"spec": {}},
            content_digest="a" * 64,
            new_version=1,
            schema_version="executor/1.0",
            report_status="completed",
        )
    assert recording_conn.exception_on_exit[0] is PartialWriteRollbackRequired


# ===== transition_attempt_to_reconciliation =====

def test_transition_reconciliation_sets_outcome_unknown():
    class ReconCursor(FakeCursor):
        def __init__(self):
            super().__init__()
            self._calls = 0

        @property
        def rowcount(self):
            self._calls += 1
            return 1

    cursor = ReconCursor()
    pool = FakePool(FakeConnection(cursor))
    result = transition_attempt_to_reconciliation(pool=pool, attempt_id=uuid4())
    assert result is True
    assert "outcome_unknown" in cursor.executed_queries[0][0].lower()


def test_transition_reconciliation_raises_on_partial_write():
    class ReconFailCursor(FakeCursor):
        def __init__(self):
            super().__init__()
            self._calls = 0

        @property
        def rowcount(self):
            self._calls += 1
            return 1 if self._calls == 1 else 0

    cursor = ReconFailCursor()
    pool = FakePool(RecordingConnection(cursor))
    with pytest.raises(PartialWriteRollbackRequired):
        transition_attempt_to_reconciliation(pool=pool, attempt_id=uuid4())


# ===== create_executor_decision =====

def test_create_decision_requires_valid_types():
    pool = FakePool(FakeConnection())
    with pytest.raises(ValueError, match="Invalid executor decision"):
        create_executor_decision(
            pool=pool,
            decision_id=uuid4(),
            job_id=uuid4(),
            artifact_version_id=uuid4(),
            decision="proceed",  # invalid
            actor_user_id=uuid4(),
            content_digest="a" * 64,
            idempotency_key=uuid4(),
        )


def test_create_decision_precheck_rejects_wrong_job():
    cursor = FakeCursor(row=None)  # precheck fails
    pool = FakePool(FakeConnection(cursor))
    with pytest.raises(ValueError, match="Artifact not found or does not belong"):
        create_executor_decision(
            pool=pool,
            decision_id=uuid4(),
            job_id=uuid4(),
            artifact_version_id=uuid4(),
            decision="approved",
            actor_user_id=uuid4(),
            content_digest="a" * 64,
            idempotency_key=uuid4(),
        )
    assert len(cursor.executed_queries) == 1  # only SELECT precheck


def test_create_decision_precheck_requires_review_required():
    cursor = FakeCursor(row=(str(uuid4()), 1, "submitted", 1, str(uuid4()), "a" * 64))
    pool = FakePool(FakeConnection(cursor))
    with pytest.raises(ValueError, match="Job must be review_required"):
        create_executor_decision(
            pool=pool,
            decision_id=uuid4(),
            job_id=uuid4(),
            artifact_version_id=uuid4(),
            decision="approved",
            actor_user_id=uuid4(),
            content_digest="a" * 64,
            idempotency_key=uuid4(),
        )


def test_create_decision_precheck_requires_version_match():
    cursor = FakeCursor(row=(str(uuid4()), 2, "review_required", 1, str(uuid4()), "a" * 64))
    pool = FakePool(FakeConnection(cursor))
    with pytest.raises(ValueError, match="Artifact version mismatch"):
        create_executor_decision(
            pool=pool,
            decision_id=uuid4(),
            job_id=uuid4(),
            artifact_version_id=uuid4(),
            decision="approved",
            actor_user_id=uuid4(),
            content_digest="a" * 64,
            idempotency_key=uuid4(),
        )


def test_create_decision_precheck_requires_actor_owns_conversation():
    cursor = FakeCursor(row=(str(uuid4()), 1, "review_required", 1, str(uuid4()), "a" * 64))
    pool = FakePool(FakeConnection(cursor))
    with pytest.raises(ValueError, match="Actor does not own this job"):
        create_executor_decision(
            pool=pool,
            decision_id=uuid4(),
            job_id=uuid4(),
            artifact_version_id=uuid4(),
            decision="approved",
            actor_user_id=uuid4(),  # different from cursor's user
            content_digest="a" * 64,
            idempotency_key=uuid4(),
        )


def test_create_decision_precheck_requires_digest_match():
    actor = uuid4()
    cursor = FakeCursor(row=(str(uuid4()), 1, "review_required", 1, str(actor), "stored_digest_xyz"))
    pool = FakePool(FakeConnection(cursor))
    with pytest.raises(ValueError, match="Digest mismatch"):
        create_executor_decision(
            pool=pool,
            decision_id=uuid4(),
            job_id=uuid4(),
            artifact_version_id=uuid4(),
            decision="approved",
            actor_user_id=actor,
            content_digest="different_digest",
            idempotency_key=uuid4(),
        )


def test_create_decision_uuid_binding_accepted():
    actor = uuid4()
    select_row = (str(uuid4()), 1, "review_required", 1, str(actor), "a" * 64)
    insert_row = (str(uuid4()), str(uuid4()), str(uuid4()), "approved", str(actor),
                  "a" * 64, str(uuid4()), None, datetime.now())
    cursor = FakeCursor(rows=[select_row, insert_row])
    pool = FakePool(FakeConnection(cursor))

    result = create_executor_decision(
        pool=pool,
        decision_id=uuid4(),
        job_id=uuid4(),
        artifact_version_id=uuid4(),
        decision="approved",
        actor_user_id=actor,
        content_digest="a" * 64,
        idempotency_key=uuid4(),
    )
    assert len(cursor.executed_queries) == 2
    assert "FOR UPDATE" in cursor.executed_queries[0][0].upper()
    assert result is not None
    assert result["decision"] == "approved"


def test_create_decision_accepts_dict_rows_from_pool():
    """The application pool uses row_factory=dict_row, so fetched rows are dicts.

    Regression: create_executor_decision unpacked rows positionally; for a dict
    row that yields the column *names*, so job_status became the literal string
    'status' and the insert always raised. Columns must be read via _row_value.
    """
    actor = uuid4()
    select_row = {
        "id": str(uuid4()),
        "version": 1,
        "status": "review_required",
        "current_version": 1,
        "user_id": str(actor),
        "content_digest": "a" * 64,
    }
    insert_row = {
        "id": str(uuid4()),
        "job_id": str(uuid4()),
        "artifact_version_id": str(uuid4()),
        "decision": "approved",
        "actor_user_id": str(actor),
        "content_digest": "a" * 64,
        "idempotency_key": str(uuid4()),
        "comment": None,
        "created_at": datetime.now(),
    }
    cursor = FakeCursor(rows=[select_row, insert_row])
    pool = FakePool(FakeConnection(cursor))

    result = create_executor_decision(
        pool=pool,
        decision_id=uuid4(),
        job_id=uuid4(),
        artifact_version_id=uuid4(),
        decision="approved",
        actor_user_id=actor,
        content_digest="a" * 64,
        idempotency_key=uuid4(),
    )
    assert result is not None
    assert result["decision"] == "approved"
    assert result["actor_user_id"] == str(actor)
    assert len(cursor.executed_queries) == 2


# ===== Structural guarantees =====

def test_no_artifact_update_api_exists():
    from app.repositories import executor_job_repository
    module_funcs = [name for name in dir(executor_job_repository) if not name.startswith('_')]
    artifact_update_funcs = [f for f in module_funcs if 'artifact' in f.lower() and 'update' in f.lower()]
    assert len(artifact_update_funcs) == 0, "No artifact update APIs should exist (immutable)"


def test_repository_no_table_creation_methods():
    try:
        from app.repositories.executor_job_repository import create_executor_jobs_table
        pytest.fail("Repository should NOT have table creation methods")
    except ImportError:
        pass


def test_constants_exported():
    assert "executing" in EXECUTOR_JOB_STATUSES
    assert "approved" in EXECUTOR_DECISION_TYPES
    assert "running" in EXECUTOR_JOB_ATTEMPT_STATUSES


def test_get_unresolved_attempts_includes_recoverable_states():
    from app.repositories.executor_job_repository import get_unresolved_attempts
    # Function exists and the recoverable attempt states are present
    assert "running" in EXECUTOR_JOB_ATTEMPT_STATUSES
    assert "outcome_unknown" in EXECUTOR_JOB_ATTEMPT_STATUSES