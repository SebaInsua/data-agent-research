from contextlib import contextmanager
from uuid import uuid4

from app.repositories.file_repository import (
    create_file,
    create_files_table,
    get_file,
    get_files_by_user,
)


class FakeCursor:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = rows or []

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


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


def test_create_files_table_creates_table_and_index():
    connection = FakeConnection()

    create_files_table(FakePool(connection))

    assert len(connection.executed) == 2
    assert "CREATE TABLE IF NOT EXISTS files" in connection.executed[0][0]
    assert "inspection JSONB NOT NULL" in connection.executed[0][0]
    assert "CREATE INDEX IF NOT EXISTS idx_files_user_created" in connection.executed[1][0]


def test_create_file_persists_inspection_and_returns_record():
    file_id = uuid4()
    user_id = uuid4()
    expected = {
        "id": file_id,
        "user_id": user_id,
        "filename": "customers.csv",
        "extension": ".csv",
        "size": 128,
        "inspection": {"format": "csv", "rows": 4},
    }
    connection = FakeConnection(FakeCursor(row=expected))

    result = create_file(
        pool=FakePool(connection),
        file_id=file_id,
        user_id=user_id,
        filename="customers.csv",
        extension=".csv",
        size=128,
        storage_path="/storage/customers.csv",
        inspection={"format": "csv", "rows": 4},
    )

    assert result == expected
    query, params = connection.executed[0]
    assert "INSERT INTO files" in query
    assert params[:6] == (
        file_id,
        user_id,
        "customers.csv",
        ".csv",
        128,
        "/storage/customers.csv",
    )


def test_get_file_scopes_lookup_to_owner():
    file_id = uuid4()
    user_id = uuid4()
    expected = {"id": file_id, "user_id": user_id}
    connection = FakeConnection(FakeCursor(row=expected))

    result = get_file(FakePool(connection), file_id, user_id)

    assert result == expected
    query, params = connection.executed[0]
    assert "WHERE id = %s AND user_id = %s" in query
    assert params == (file_id, user_id)


def test_get_file_returns_none_when_file_does_not_belong_to_user():
    connection = FakeConnection(FakeCursor(row=None))

    result = get_file(FakePool(connection), uuid4(), uuid4())

    assert result is None


def test_get_files_by_user_returns_only_public_metadata():
    user_id = uuid4()
    rows = [{"id": uuid4(), "user_id": user_id, "filename": "customers.csv"}]
    connection = FakeConnection(FakeCursor(rows=rows))

    result = get_files_by_user(FakePool(connection), user_id)

    assert result == rows
    query, params = connection.executed[0]
    assert "WHERE user_id = %s" in query
    assert "storage_path" not in query
    assert params == (user_id,)
