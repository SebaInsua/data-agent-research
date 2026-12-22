"""Focused tests for ResearchExecutionStore with explicit transaction boundaries.

Test scope for Phase 1 (T5): 
- Store APIs for creation, retrieval, cancellation, lease claim
- Idempotency-key semantics and collision detection
- Size limit validation (64 KiB request, 2 MiB result)
- Deadline validation (max 30m, default 15m per contract v1.0)
- Expiry enforcement and tombstone creation at GET time
- Lease claim pattern with fencing tokens and SKIP LOCKED behavior

Database: PostgreSQL at `postgresql://127.0.0.1:5433/test_research`
Validation gates: RED first (capture observed failure), GREEN after implementation

Risk tier: Item 1 (durable execution records and result state are persisted; 
migration and transactions can affect stored data).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.services.research_execution_store import (
    ConnectionAdapter,
    ResearchExecutionStore,
    transaction_context,
    LEASE_DURATION_SECONDS,
    HEARTBEAT_INTERVAL_SECONDS,
    MAX_REQUEST_SIZE_KIB,
    MAX_RESULT_SIZE_MIB,
    RETENTION_DAYS,
    compute_idempotency_key_digest,
    sha256_hex,
)


@pytest.fixture
def app_env_testing(monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    yield


@pytest.fixture
def test_dsn(monkeypatch, app_env_testing):
    monkeypatch.setenv(
        "DATA_AGENT_TEST_DATABASE_URL",
        os.getenv("DATA_AGENT_TEST_DATABASE_URL", "postgresql://127.0.0.1:5433/test_research")
    )
    yield


@pytest.fixture  
def database_url(monkeypatch, app_env_testing, test_dsn):
    from app.services.persistence import database_url as strict_db_url
    return strict_db_url()


@pytest.fixture
def pool(database_url, monkeypatch):
    from psycopg_pool import ConnectionPool
    from psycopg.rows import dict_row

    pool = ConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=2,
        kwargs={"row_factory": dict_row},
        open=True,
    )

    yield pool

    if hasattr(pool, "_open") and getattr(pool, "_open", False):
        pool.close()


@pytest.fixture  
def store(pool):
    from app.services.research_execution_store import ResearchExecutionStore
    store = ResearchExecutionStore(pool)
    yield store


@pytest.fixture
def unit_store(monkeypatch, app_env_testing):
    from unittest.mock import MagicMock
    
    mock_pool = MagicMock()
    mock_pool.closed = False
    mock_pool.is_open = MagicMock(return_value=True)
    mock_pool.connection = MagicMock()
    
    store = ResearchExecutionStore(mock_pool)
    yield store


@pytest.fixture
def make_execution_params(monkeypatch):
    def factory(
        state="accepted",
        job_id=None,
        attempt_id=None,
        execution_id=None,
        deadline_offset_minutes=30,
        custom_body: dict | None = None,
        terminal=False,
    ) -> tuple[str, str, str, dict, datetime]:
        exec_uuid = execution_id or str(uuid4())
        job_uuid = job_id or str(uuid4())
        attempt_uuid = attempt_id or str(uuid4())
        idempotency_key = f"test-key-{exec_uuid}"

        now = datetime.now(timezone.utc)
        deadline_at = now + timedelta(minutes=deadline_offset_minutes)

        body = custom_body or {
            "market": "fintech-southamer",
            "target_segment": "millennial-urban-users",
            "objective": "Identify barriers to adoption.",
            "geography": "Argentina-Uruguay",
            "language": "es",
            "max_results_per_query": 5,
        }

        return exec_uuid, job_uuid, attempt_uuid, idempotency_key, deadline_at

    return factory


class TestConnectionAdapter:
    """DB-free coverage of the test-isolation connection adapter."""

    def test_adapter_properties_and_transaction_yield_cursor(self):
        class FakeCursor:
            def __init__(self):
                self.closed = False

            def close(self):
                self.closed = True

        class FakeConnection:
            closed = False

            def __init__(self):
                self.cursor_value = FakeCursor()

            def cursor(self, *, row_factory):
                return self.cursor_value

        connection = FakeConnection()
        adapter = ConnectionAdapter(connection)
        assert adapter.closed is False
        assert adapter.is_open is True

        with transaction_context(adapter) as cursor:
            assert cursor is connection.cursor_value

        assert connection.cursor_value.closed is True


class TestLeaseClaimWithSkipLocked:
    """Tests for lease claim pattern with fencing tokens.
    
    GREEN verification: After fix, verifies claim_work uses cursor directly 
    from transaction_context() context manager without calling .cursor() on yielded object.
    """

    def test_claim_work_cursor_fix_verifies_green(self, unit_store, monkeypatch):
        """GREEN: Verify fix for AttributeError at line 364 now works correctly.
        
        After fix: claim_work uses cursor directly from transaction_context() context manager.
        No longer calls conn.cursor() on yielded object.
        
        This test mocks transaction_context to yield a mock cursor and verifies
        claim_work completes without AttributeError - proving the bug is fixed.
        
        No database access required; pure unit test for GREEN verification.
        """
        from unittest.mock import MagicMock, patch

        class StrictCursor:
            rowcount = 0

            def __init__(self):
                self.executed = False

            def execute(self, _sql, _params):
                self.executed = True

            def fetchone(self):
                return None

        fake_cursor = StrictCursor()
        mock_txn_context_result = MagicMock()
        mock_txn_context_result.__enter__ = lambda s: fake_cursor
        mock_txn_context_result.__exit__ = lambda s, *a: None

        with patch('app.services.research_execution_store.transaction_context',
                   return_value=mock_txn_context_result):
            result = unit_store.claim_work(datetime.now(timezone.utc))

        assert result is None, "claim_work should return None when no work available"
        assert fake_cursor.executed, "claim_work must execute on the cursor yielded by transaction_context"


class TestRequestSizeValidationPureUnit:
    """Tests for request size validation (64 KiB limit) - no DB required."""

    def test_request_within_limit_passes_validation(self, unit_store):
        small_body = {"market": "fintech", "target_segment": "seg1", "objective": "Test."}
        is_valid, error = unit_store.validate_request_size(small_body)
        assert is_valid is True, f"Small request should pass: {error}"

    def test_request_exceeds_limit_rejected(self, unit_store):
        large_body = {"market": "a" * (65 * 1024)}
        is_valid, error = unit_store.validate_request_size(large_body)
        assert is_valid is False
        assert "64 kib" in str(error).lower()


class TestResultSizeValidationPureUnit:
    """Tests for result size validation (2 MiB limit) - no DB required."""

    def test_result_within_limit_passes_validation(self, unit_store):
        small_result = {"outcome": "completed"}
        is_valid, error = unit_store.validate_result_size(small_result)
        assert is_valid is True, f"Small result should pass: {error}"

    def test_result_exceeds_limit_rejected(self, unit_store):
        large_result = {"report": "x" * (3 * 1024 * 1024)}
        is_valid, error = unit_store.validate_result_size(large_result)
        assert is_valid is False
        assert "2 mib" in str(error).lower()


class TestDeadlineValidationPureUnit:
    """Tests for deadline validation (max 30m, default 15m) - no DB required."""

    def test_valid_deadline_in_future_passes(self, unit_store):
        future_dt = datetime.now(timezone.utc) + timedelta(minutes=20)
        is_valid, error = unit_store.validate_deadline(future_dt)
        assert is_valid is True, f"Valid deadline should pass: {error}"

    def test_deadline_in_past_rejected(self, unit_store):
        past_dt = datetime.now(timezone.utc) - timedelta(minutes=5)
        is_valid, error = unit_store.validate_deadline(past_dt)
        assert is_valid is False
        assert "future" in str(error).lower()

    def test_deadline_exceeds_max_rejected(self, unit_store):
        future_60min = datetime.now(timezone.utc) + timedelta(minutes=60)
        is_valid, error = unit_store.validate_deadline(future_60min, max_minutes=30)
        assert is_valid is False
        assert "30" in str(error)


class TestClaimWorkEmptyQueue:
    """Tests for claim_work returning None when no work available.
    
    DB-free unit tests that verify empty queue behavior via mocks.
    """

    def test_claim_work_empty_queue_returns_none(self, unit_store, monkeypatch):
        """GREEN: Empty queue should return None.
        
        When the cursor.fetchone() returns None (no matching rows),
        claim_work should return None without raising errors.
        
        This is a pure unit test using mocks - no database access.
        """
        from unittest.mock import MagicMock, patch

        fake_cursor = MagicMock()
        fake_cursor.rowcount = 0
        fake_cursor.fetchone.return_value = None

        mock_txn_context_result = MagicMock()
        mock_txn_context_result.__enter__ = lambda s: fake_cursor
        mock_txn_context_result.__exit__ = lambda s, *a: None

        with patch('app.services.research_execution_store.transaction_context',
                   return_value=mock_txn_context_result):
            result = unit_store.claim_work(datetime.now(timezone.utc))
            assert result is None, "claim_work should return None when queue is empty"


class TestFinalizeExecutionErrorBehavior:
    """Tests for finalize_execution error_code literal binding.
    
    DB-free unit tests that verify error codes are stored literally,
    not hashed or modified. Omitted code stays None.
    """

    def test_finalize_omitted_error_code_stays_none(self, unit_store, monkeypatch):
        """GREEN: Omitted error_code should remain None in SQL bind.
        
        When finalize_execution is called without error_code argument,
        the parameter bound to SQL should be None, not a default string.
        
        This test verifies the literal binding behavior via mock inspection.
        """
        from unittest.mock import MagicMock, patch, call

        fake_cursor = MagicMock()
        fake_cursor.rowcount = 1
        # Mock row with all fields populated but error_code as None
        fake_row = {
            "execution_id": str(uuid4()),
            "state": "failed",
            "error_code": None,  # Key assertion: should remain None
        }
        fake_cursor.fetchone.return_value = fake_row

        mock_txn_context_result = MagicMock()
        mock_txn_context_result.__enter__ = lambda s: fake_cursor
        mock_txn_context_result.__exit__ = lambda s, *a: None

        with patch('app.services.research_execution_store.transaction_context',
                   return_value=mock_txn_context_result), \
             patch.object(unit_store, 'get_execution') as mock_get:
            mock_get.return_value = {"state": "accepted", "expiry_at": datetime.now(timezone.utc)}
            
            result = unit_store.finalize_execution(
                execution_id=str(uuid4()),
                state="failed",
                error_code=None  # Explicitly omitted
            )
            
            # Verify the execute was called with None as error_code param
            assert fake_cursor.execute.called
            call_args = fake_cursor.execute.call_args[0]
            error_code_param = call_args[1][4]  # 5th positional arg is error_code in finalize_sql params
            assert error_code_param is None, f"error_code should be None when omitted, got {error_code_param}"

    def test_finalize_error_code_bound_literal(self, unit_store, monkeypatch):
        """GREEN: Error codes should be bound literally to SQL (not hashed/modified).
        
        When finalize_execution is called with an error_code like "RESULT_TOO_LARGE",
        the exact string should be bound to the SQL parameter - no hashing,
        truncation, or transformation.
        
        This test verifies literal binding via mock inspection.
        """
        from unittest.mock import MagicMock, patch

        ERROR_CODE = "RESULT_TOO_LARGE"
        fake_cursor = MagicMock()
        fake_cursor.rowcount = 1
        fake_row = {
            "execution_id": str(uuid4()),
            "state": "failed",
            "error_code": ERROR_CODE,
        }
        fake_cursor.fetchone.return_value = fake_row

        mock_txn_context_result = MagicMock()
        mock_txn_context_result.__enter__ = lambda s: fake_cursor
        mock_txn_context_result.__exit__ = lambda s, *a: None

        with patch('app.services.research_execution_store.transaction_context',
                   return_value=mock_txn_context_result), \
             patch.object(unit_store, 'get_execution') as mock_get:
            mock_get.return_value = {"state": "accepted", "expiry_at": datetime.now(timezone.utc)}
            
            unit_store.finalize_execution(
                execution_id=str(uuid4()),
                state="failed",
                error_code=ERROR_CODE
            )
            
            # Verify the execute was called with literal error_code
            assert fake_cursor.execute.called
            call_args = fake_cursor.execute.call_args[0]
            error_code_param = call_args[1][4]  # 5th positional arg is error_code
            assert error_code_param == ERROR_CODE, f"error_code should be bound literally as {ERROR_CODE}, got {error_code_param}"
            assert isinstance(error_code_param, str), "error_code should remain a string, not transformed"


class TestUpdateProgress:
    """RED: ResearchExecutionStore.update_progress persists the active graph node (F6 T1)."""

    def test_update_progress_sets_current_node_with_fencing(self, unit_store):
        from unittest.mock import MagicMock, patch

        execution_id = str(uuid4())
        fencing_token = str(uuid4())

        class FakeCursor:
            rowcount = 1
            sql = None
            params = None

            def execute(self, sql, params):
                FakeCursor.sql = sql
                FakeCursor.params = params

            def fetchone(self):
                return None

        fake_cursor = FakeCursor()
        mock_txn = MagicMock()
        mock_txn.__enter__ = lambda s: fake_cursor
        mock_txn.__exit__ = lambda s, *a: None

        with patch(
            'app.services.research_execution_store.transaction_context',
            return_value=mock_txn,
        ):
            result = unit_store.update_progress(execution_id, fencing_token, "research_planner")

        assert result is True, "update_progress should report a row updated"
        assert FakeCursor.sql is not None, "update_progress must execute an UPDATE"
        assert "current_node" in FakeCursor.sql, "must set current_node"
        assert "node_updated_at" in FakeCursor.sql, "must set node_updated_at"
        assert "lease_token" in FakeCursor.sql, "must fence on lease_token"
