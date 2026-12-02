from contextlib import contextmanager
from uuid import uuid4

import pytest

from app.repositories.job_repository import (
    create_job,
    create_jobs_table,
    get_active_job_by_conversation,
    get_job,
    update_job_status,
)


class FakeCursor:
    def __init__(self, row=None):
        self._row = row
        self.rowcount = 1

    def fetchone(self):
        return self._row


class FakeConnection:
    def __init__(self, cursor=None):
        self.cursor = cursor or FakeCursor()
        self.executed = []

    def execute(self, query, params=None):
        self.executed.append((query, params))
        return self.cursor


class FakePool:
    def __init__(self, connection):
        self._connection = connection

    @contextmanager
    def connection(self):
        yield self._connection


def test_create_jobs_table_creates_table_and_indexes():
    connection = FakeConnection()

    create_jobs_table(FakePool(connection))

    assert len(connection.executed) == 3
    assert "CREATE TABLE IF NOT EXISTS jobs" in connection.executed[0][0]
    assert "thread_id UUID NOT NULL UNIQUE" in connection.executed[0][0]
    assert "idx_jobs_one_active_per_conversation" in connection.executed[2][0]
    assert "needs_clarification" in connection.executed[2][0]


def test_create_job_inserts_and_returns_record():
    job_id, conversation_id, thread_id = uuid4(), uuid4(), uuid4()
    expected = {
        "id": job_id,
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "status": "processing",
    }
    connection = FakeConnection(FakeCursor(row=expected))

    result = create_job(
        FakePool(connection), job_id, conversation_id, thread_id
    )

    assert result == expected
    assert connection.executed[0][1] == (
        job_id, conversation_id, thread_id, "processing"
    )


def test_create_job_rejects_unknown_status():
    with pytest.raises(ValueError, match="Estado de Job no válido"):
        create_job(FakePool(FakeConnection()), uuid4(), uuid4(), uuid4(), "waiting")


def test_get_job_checks_user_ownership_through_conversation():
    job_id, user_id = uuid4(), uuid4()
    expected = {"id": job_id}
    connection = FakeConnection(FakeCursor(row=expected))

    result = get_job(FakePool(connection), job_id, user_id)

    assert result == expected
    query, params = connection.executed[0]
    assert "INNER JOIN conversations" in query
    assert "c.user_id = %s" in query
    assert params == (job_id, user_id)


def test_get_active_job_filters_active_statuses():
    conversation_id, user_id = uuid4(), uuid4()
    expected = {"conversation_id": conversation_id, "status": "needs_clarification"}
    connection = FakeConnection(FakeCursor(row=expected))

    result = get_active_job_by_conversation(
        FakePool(connection), conversation_id, user_id
    )

    assert result == expected
    query, params = connection.executed[0]
    assert "j.status IN ('processing', 'needs_clarification')" in query
    assert params == (conversation_id, user_id)


def test_update_job_status_updates_intervention_and_timestamp():
    job_id, intervention_id = uuid4(), uuid4()
    connection = FakeConnection()

    result = update_job_status(
        FakePool(connection), job_id, "needs_clarification", intervention_id
    )

    assert result is True
    query, params = connection.executed[0]
    assert "updated_at = NOW()" in query
    assert params == ("needs_clarification", intervention_id, job_id)


def test_update_job_status_rejects_unknown_status():
    with pytest.raises(ValueError, match="Estado de Job no válido"):
        update_job_status(FakePool(FakeConnection()), uuid4(), "waiting")
