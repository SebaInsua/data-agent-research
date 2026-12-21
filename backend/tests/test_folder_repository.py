"""Fake-pool tests for the folders repository (T1 / S2).

Follows the repository test pattern from test_job_repository.py: no live
database, SQL shape and parameters asserted through a scripted fake pool.
"""

from contextlib import contextmanager
from uuid import uuid4

import pytest

from app.repositories.folder_repository import (
    create_folder,
    create_folders_table,
    delete_folder,
    get_folder,
    list_folders,
    rename_folder,
)


class FakeCursor:
    def __init__(self, row=None, rowcount=1):
        self._row = row
        self.rowcount = rowcount

    def fetchone(self):
        return self._row

    def fetchall(self):
        return [self._row] if self._row is not None else []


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


def test_create_folders_table_creates_table_with_user_cascade_fk():
    connection = FakeConnection()

    create_folders_table(FakePool(connection))

    assert len(connection.executed) == 2
    ddl = connection.executed[0][0]
    assert "CREATE TABLE IF NOT EXISTS folders" in ddl
    assert "id UUID PRIMARY KEY" in ddl
    assert "user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE" in ddl
    assert "name VARCHAR(255) NOT NULL" in ddl
    assert "created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()" in ddl
    assert "updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()" in ddl
    assert "CREATE INDEX IF NOT EXISTS idx_folders_user_id" in connection.executed[1][0]


def test_create_folder_inserts_and_returns_record():
    folder_id, user_id = uuid4(), uuid4()
    expected = {
        "id": folder_id,
        "user_id": user_id,
        "name": "Proyecto A",
    }
    connection = FakeConnection(FakeCursor(row=expected))

    result = create_folder(FakePool(connection), folder_id, user_id, "Proyecto A")

    assert result == expected
    query, params = connection.executed[0]
    assert "INSERT INTO folders" in query
    assert params == (folder_id, user_id, "Proyecto A")


def test_list_folders_is_user_scoped_and_ordered():
    user_id = uuid4()
    rows = [{"id": uuid4(), "user_id": user_id, "name": "A"}]
    connection = FakeConnection(FakeCursor(row=rows[0]))

    result = list_folders(FakePool(connection), user_id)

    assert result == rows
    query, params = connection.executed[0]
    assert "WHERE user_id = %s" in query
    assert "ORDER BY created_at ASC" in query
    assert params == (user_id,)


def test_get_folder_checks_user_ownership():
    folder_id, user_id = uuid4(), uuid4()
    expected = {"id": folder_id, "user_id": user_id, "name": "A"}
    connection = FakeConnection(FakeCursor(row=expected))

    result = get_folder(FakePool(connection), folder_id, user_id)

    assert result == expected
    query, params = connection.executed[0]
    assert "WHERE id = %s AND user_id = %s" in query
    assert params == (folder_id, user_id)


def test_rename_folder_updates_name_and_timestamp():
    folder_id, user_id = uuid4(), uuid4()
    expected = {"id": folder_id, "name": "Renombrada"}
    connection = FakeConnection(FakeCursor(row=expected))

    result = rename_folder(FakePool(connection), folder_id, user_id, "Renombrada")

    assert result == expected
    query, params = connection.executed[0]
    assert "UPDATE folders" in query
    assert "updated_at = NOW()" in query
    assert params == ("Renombrada", folder_id, user_id)


def test_rename_folder_returns_none_when_not_found():
    connection = FakeConnection(FakeCursor(row=None))

    result = rename_folder(FakePool(connection), uuid4(), uuid4(), "X")

    assert result is None


def test_delete_folder_removes_only_the_folder_row():
    folder_id, user_id = uuid4(), uuid4()
    connection = FakeConnection(FakeCursor(rowcount=1))

    result = delete_folder(FakePool(connection), folder_id, user_id)

    assert result is True
    query, params = connection.executed[0]
    assert "DELETE FROM folders" in query
    # Deleting a folder must NEVER delete conversations: the FK
    # ON DELETE SET NULL on conversations.folder_id un-files them.
    assert "DELETE FROM conversations" not in query
    assert params == (folder_id, user_id)


def test_delete_folder_returns_false_when_not_found():
    connection = FakeConnection(FakeCursor(rowcount=0))

    result = delete_folder(FakePool(connection), uuid4(), uuid4())

    assert result is False