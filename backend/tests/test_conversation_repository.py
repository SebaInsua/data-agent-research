"""Fake-pool tests for the conversation lifecycle repository additions (T2).

Covers: additive schema (folders table FK + deleted_at), non-deleted listing
with message_count, field update, soft delete, trash listing, restore,
permanent delete (resolving dependent jobs/research rows), empty trash.
"""

from contextlib import contextmanager
from uuid import uuid4

import pytest

from app.repositories.conversation_repository import (
    create_tables,
    delete_conversation_permanently,
    empty_trash,
    get_conversation,
    get_conversations,
    get_conversation_any,
    get_trashed_conversations,
    restore_conversation,
    soft_delete_conversation,
    update_conversation,
)


class FakeCursor:
    def __init__(self, one=None, rows=None, rowcount=1):
        self._one = one
        self._rows = rows if rows is not None else ([one] if one is not None else [])
        self.rowcount = rowcount

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._rows


class ScriptedConnection:
    """Fake connection returning scripted results in execute order.

    Only SELECT and UPDATE queries consume scripted results; other writes
    get an empty cursor with the default rowcount.
    """

    def __init__(self, results=None):
        self._results = list(results or [])
        self.executed = []

    def execute(self, query, params=None):
        self.executed.append((query, params))
        head = query.strip().split(" ", 1)[0].upper()
        if head in ("SELECT", "UPDATE") and self._results:
            result = self._results.pop(0)
        else:
            result = {}
        if isinstance(result, FakeCursor):
            return result
        if isinstance(result, dict):
            return FakeCursor(
                one=result.get("one"),
                rows=result.get("rows"),
                rowcount=result.get("rowcount", 1),
            )
        return FakeCursor(one=result)


class FakePool:
    def __init__(self, connection):
        self._connection = connection

    @contextmanager
    def connection(self):
        yield self._connection


def test_create_tables_adds_folder_and_soft_delete_columns_idempotently():
    connection = ScriptedConnection()

    create_tables(FakePool(connection))

    alter_queries = [q for q, _ in connection.executed if "ALTER TABLE conversations" in q]
    assert len(alter_queries) == 2
    folder_alter = next(q for q in alter_queries if "folder_id" in q)
    assert "ADD COLUMN IF NOT EXISTS folder_id UUID" in folder_alter
    assert "REFERENCES folders(id) ON DELETE SET NULL" in folder_alter
    deleted_alter = next(q for q in alter_queries if "deleted_at" in q)
    assert "ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ" in deleted_alter


def test_get_conversations_excludes_deleted_and_includes_message_count():
    user_id = uuid4()
    row = {"id": uuid4(), "title": "T", "folder_id": None, "message_count": 3}
    connection = ScriptedConnection([{"one": row, "rows": [row]}])

    result = get_conversations(FakePool(connection), user_id)

    assert result == [row]
    query, params = connection.executed[0]
    assert "deleted_at IS NULL" in query
    assert "message_count" in query
    assert "FROM messages" in query
    assert params == (user_id,)


def test_get_conversation_excludes_deleted():
    conversation_id, user_id = uuid4(), uuid4()
    row = {"id": conversation_id}
    connection = ScriptedConnection([{"one": row}])

    result = get_conversation(FakePool(connection), conversation_id, user_id)

    assert result == row
    query, params = connection.executed[0]
    assert "deleted_at IS NULL" in query
    assert params == (conversation_id, user_id)


def test_update_conversation_sets_only_provided_fields():
    conversation_id, user_id, folder_id = uuid4(), uuid4(), uuid4()
    row = {"id": conversation_id, "title": "Nuevo título", "folder_id": folder_id}
    connection = ScriptedConnection([{"one": row}])

    result = update_conversation(
        FakePool(connection), conversation_id, user_id,
        {"title": "Nuevo título", "folder_id": folder_id},
    )

    assert result == row
    query, params = connection.executed[0]
    assert "UPDATE conversations" in query
    assert "title = %s" in query
    assert "folder_id = %s" in query
    assert "updated_at = NOW()" in query
    assert "deleted_at IS NULL" in query
    assert params == ("Nuevo título", folder_id, conversation_id, user_id)


def test_update_conversation_can_unfile_explicit_null_folder():
    conversation_id, user_id = uuid4(), uuid4()
    row = {"id": conversation_id, "folder_id": None}
    connection = ScriptedConnection([{"one": row}])

    result = update_conversation(
        FakePool(connection), conversation_id, user_id, {"folder_id": None}
    )

    assert result == row
    query, params = connection.executed[0]
    assert "folder_id = %s" in query
    assert params == (None, conversation_id, user_id)


def test_update_conversation_requires_at_least_one_field():
    with pytest.raises(ValueError, match="al menos un campo"):
        update_conversation(FakePool(ScriptedConnection()), uuid4(), uuid4(), {})


def test_update_conversation_rejects_unknown_fields():
    with pytest.raises(ValueError, match="Campos no actualizables"):
        update_conversation(
            FakePool(ScriptedConnection()), uuid4(), uuid4(), {"user_id": uuid4()}
        )


def test_update_conversation_returns_none_when_not_found():
    connection = ScriptedConnection([{"one": None}])

    result = update_conversation(
        FakePool(connection), uuid4(), uuid4(), {"title": "X"}
    )

    assert result is None


def test_soft_delete_sets_deleted_at_only_for_live_conversations():
    conversation_id, user_id = uuid4(), uuid4()
    connection = ScriptedConnection([{"rowcount": 1}])

    result = soft_delete_conversation(FakePool(connection), conversation_id, user_id)

    assert result is True
    query, params = connection.executed[0]
    assert "SET deleted_at = NOW()" in query
    assert "deleted_at IS NULL" in query
    assert params == (conversation_id, user_id)


def test_soft_delete_returns_false_when_missing_or_already_deleted():
    connection = ScriptedConnection([{"rowcount": 0}])

    result = soft_delete_conversation(FakePool(connection), uuid4(), uuid4())

    assert result is False


def test_get_trashed_conversations_lists_deleted_with_deleted_at():
    user_id = uuid4()
    row = {"id": uuid4(), "title": "T", "deleted_at": "2026-01-01T00:00:00Z"}
    connection = ScriptedConnection([{"one": row, "rows": [row]}])

    result = get_trashed_conversations(FakePool(connection), user_id)

    assert result == [row]
    query, params = connection.executed[0]
    assert "deleted_at IS NOT NULL" in query
    assert "deleted_at" in query
    assert params == (user_id,)


def test_restore_clears_deleted_at_and_preserves_folder():
    conversation_id, user_id = uuid4(), uuid4()
    row = {"id": conversation_id, "folder_id": uuid4(), "deleted_at": None}
    connection = ScriptedConnection([{"one": row}])

    result = restore_conversation(FakePool(connection), conversation_id, user_id)

    assert result == row
    query, params = connection.executed[0]
    assert "SET deleted_at = NULL" in query
    assert "deleted_at IS NOT NULL" in query
    # folder_id is preserved: the update must not touch it.
    assert "folder_id =" not in query
    assert params == (conversation_id, user_id)


def test_restore_returns_none_when_not_in_trash():
    connection = ScriptedConnection([{"one": None}])

    result = restore_conversation(FakePool(connection), uuid4(), uuid4())

    assert result is None


def _scripted_to_regclass(tables_present=True):
    return [
        {"one": {"to_regclass": table if tables_present else None}}
        for table in (
            "research_candidates",
            "research_validation_outcomes",
            "research_decisions",
            "research_artifact_versions",
            "research_job_attempts",
            "research_jobs",
        )
    ]


def _scripted_permanent_delete(connection_id, tables_present=True):
    return [{"one": {"id": connection_id}}] + _scripted_to_regclass(tables_present)


def test_delete_conversation_permanently_resolves_dependent_rows():
    conversation_id, user_id = uuid4(), uuid4()
    connection = ScriptedConnection(_scripted_permanent_delete(conversation_id))

    result = delete_conversation_permanently(
        FakePool(connection), conversation_id, user_id
    )

    assert result is True
    queries = [" ".join(q.split()) for q, _ in connection.executed]

    assert any("SELECT id FROM conversations" in q for q in queries)
    # Research children must be resolved before research_jobs (RESTRICT FKs).
    for child in (
        "research_candidates",
        "research_validation_outcomes",
        "research_decisions",
        "research_artifact_versions",
        "research_job_attempts",
    ):
        assert any(
            f"DELETE FROM {child} WHERE job_id IN"
            " (SELECT id FROM research_jobs WHERE conversation_id = %s)" in q
            for q in queries
        ), f"missing dependent delete for {child}"
    assert any("DELETE FROM research_jobs WHERE conversation_id = %s" in q for q in queries)
    assert any("DELETE FROM jobs WHERE conversation_id = %s" in q for q in queries)
    assert any("DELETE FROM messages WHERE conversation_id = %s" in q for q in queries)
    assert any(
        "DELETE FROM conversations WHERE id = %s AND user_id = %s" in q
        for q in queries
    )


def test_delete_conversation_permanently_skips_missing_research_tables():
    conversation_id, user_id = uuid4(), uuid4()
    connection = ScriptedConnection(
        _scripted_permanent_delete(conversation_id, tables_present=False)
    )

    result = delete_conversation_permanently(
        FakePool(connection), conversation_id, user_id
    )

    assert result is True
    queries = [" ".join(q.split()) for q, _ in connection.executed]
    assert not any("DELETE FROM research_" in q for q in queries)
    assert any("DELETE FROM conversations" in q for q in queries)


def test_delete_conversation_permanently_returns_false_when_not_owned():
    connection = ScriptedConnection([{"one": None}])

    result = delete_conversation_permanently(
        FakePool(connection), uuid4(), uuid4()
    )

    assert result is False
    queries = [" ".join(q.split()) for q, _ in connection.executed]
    assert not any("DELETE FROM" in q for q in queries)


def test_empty_trash_permanently_deletes_every_trashed_conversation():
    user_id = uuid4()
    id_a, id_b = uuid4(), uuid4()
    results = [{"rows": [{"id": id_a}, {"id": id_b}]}]
    for _ in range(2):
        results.extend(_scripted_to_regclass())
    connection = ScriptedConnection(results)

    count = empty_trash(FakePool(connection), user_id)

    assert count == 2
    queries = [" ".join(q.split()) for q, _ in connection.executed]
    assert any("deleted_at IS NOT NULL" in q for q in queries)
    assert sum("DELETE FROM conversations WHERE id = %s AND user_id = %s" in q for q in queries) == 2


def test_empty_trash_returns_zero_when_trash_is_empty():
    connection = ScriptedConnection([{"rows": []}])

    count = empty_trash(FakePool(connection), uuid4())

    assert count == 0


def test_get_conversation_any_ignores_deleted_flag():
    conversation_id, user_id = uuid4(), uuid4()
    row = {"id": conversation_id, "deleted_at": "2026-01-01T00:00:00Z"}
    connection = ScriptedConnection([{"one": row}])

    result = get_conversation_any(FakePool(connection), conversation_id, user_id)

    assert result == row
    query, _ = connection.executed[0]
    assert "deleted_at IS NULL" not in query