
from uuid import UUID, uuid4

from psycopg_pool import ConnectionPool


def create_tables(pool: ConnectionPool) -> None:
    with pool.connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id UUID PRIMARY KEY,
                user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title VARCHAR(255) NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_conversations_user_id
            ON conversations(user_id);
        """)

        # Additive schema (folders + soft delete). Requires the folders table,
        # which main.py creates before this function runs.
        connection.execute("""
            ALTER TABLE conversations
            ADD COLUMN IF NOT EXISTS folder_id UUID
                REFERENCES folders(id) ON DELETE SET NULL;
        """)

        connection.execute("""
            ALTER TABLE conversations
            ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ NULL;
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id UUID PRIMARY KEY,
                conversation_id UUID NOT NULL
                    REFERENCES conversations(id)
                    ON DELETE CASCADE,
                role VARCHAR(20) NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id, created_at);
        """)


def create_conversation(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID,
    title: str
) -> dict:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO conversations (id, user_id, title)
            VALUES (%s, %s, %s)
            RETURNING id, user_id, title, created_at, updated_at
            """,
            (conversation_id, user_id, title)
        )
        return dict(cursor.fetchone())


def get_conversations(
    pool: ConnectionPool,
    user_id: UUID
) -> list[dict]:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT c.id, c.user_id, c.title, c.folder_id,
                   c.created_at, c.updated_at,
                   (SELECT COUNT(*) FROM messages m
                    WHERE m.conversation_id = c.id) AS message_count
            FROM conversations c
            WHERE c.user_id = %s AND c.deleted_at IS NULL
            ORDER BY c.updated_at DESC
            """,
            (user_id,)
        )
        return [dict(row) for row in cursor.fetchall()]


def get_conversation(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID
) -> dict | None:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT c.id, c.user_id, c.title, c.folder_id,
                   c.created_at, c.updated_at,
                   (SELECT COUNT(*) FROM messages m
                    WHERE m.conversation_id = c.id) AS message_count
            FROM conversations c
            WHERE c.id = %s AND c.user_id = %s AND c.deleted_at IS NULL
            """,
            (conversation_id, user_id)
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def get_conversation_any(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID
) -> dict | None:
    """Obtiene la conversación ignorando el borrado suave (para restore)."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT c.id, c.user_id, c.title, c.folder_id,
                   c.created_at, c.updated_at, c.deleted_at,
                   (SELECT COUNT(*) FROM messages m
                    WHERE m.conversation_id = c.id) AS message_count
            FROM conversations c
            WHERE c.id = %s AND c.user_id = %s
            """,
            (conversation_id, user_id)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

def save_message(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID,
    role: str,
    content: str
) -> bool:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO messages (
                id,
                conversation_id,
                role,
                content
            )
            SELECT %s, c.id, %s, %s
            FROM conversations c
            WHERE c.id = %s AND c.user_id = %s
            """,
            (
                uuid4(),
                role,
                content,
                conversation_id,
                user_id
            )
        )

        if cursor.rowcount == 0:
            return False

        connection.execute(
            """
            UPDATE conversations
            SET updated_at = NOW()
            WHERE id = %s AND user_id = %s
            """,
            (conversation_id, user_id)
        )

        return True


def get_messages(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID
) -> list[dict]:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT m.id, m.conversation_id, m.role, m.content, m.created_at
            FROM messages m
            INNER JOIN conversations c
                ON c.id = m.conversation_id
            WHERE c.id = %s AND c.user_id = %s
            ORDER BY m.created_at ASC
            """,
            (conversation_id, user_id)
        )
        return [dict(row) for row in cursor.fetchall()]

def update_conversation_title(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID,
    title: str
) -> bool:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE conversations
            SET title = %s, updated_at = NOW()
            WHERE id = %s AND user_id = %s
            """,
            (title, conversation_id, user_id)
        )

        return cursor.rowcount > 0

def conversation_exists(
    pool: ConnectionPool,
    conversation_id: UUID
) -> bool:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM conversations
                WHERE id = %s
            )
            """,
            (conversation_id,)
        )

        return cursor.fetchone()["exists"]


UPDATABLE_CONVERSATION_FIELDS = ("title", "folder_id")

_CONVERSATION_RETURNING_SQL = """
            RETURNING c.id, c.user_id, c.title, c.folder_id,
                      c.created_at, c.updated_at,
                      (SELECT COUNT(*) FROM messages m
                       WHERE m.conversation_id = c.id) AS message_count
"""


def update_conversation(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID,
    fields: dict
) -> dict | None:
    """Actualiza campos permitidos (title, folder_id) de una conversación viva.

    folder_id puede ser None explícito (= sin carpeta). Solo se escriben los
    campos presentes en `fields`.
    """
    if not fields:
        raise ValueError("update_conversation requiere al menos un campo a actualizar")

    unknown = sorted(set(fields) - set(UPDATABLE_CONVERSATION_FIELDS))
    if unknown:
        raise ValueError(f"Campos no actualizables: {unknown}")

    assignments = ", ".join(f"{column} = %s" for column in fields)

    with pool.connection() as connection:
        cursor = connection.execute(
            f"""
            UPDATE conversations c
            SET {assignments}, updated_at = NOW()
            WHERE c.id = %s AND c.user_id = %s AND c.deleted_at IS NULL
            {_CONVERSATION_RETURNING_SQL}
            """,
            (*fields.values(), conversation_id, user_id)
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def soft_delete_conversation(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID
) -> bool:
    """Borrado suave: marca deleted_at. Nunca borra filas."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE conversations
            SET deleted_at = NOW()
            WHERE id = %s AND user_id = %s AND deleted_at IS NULL
            """,
            (conversation_id, user_id)
        )
        return cursor.rowcount > 0


def get_trashed_conversations(
    pool: ConnectionPool,
    user_id: UUID
) -> list[dict]:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT c.id, c.user_id, c.title, c.folder_id,
                   c.created_at, c.updated_at, c.deleted_at,
                   (SELECT COUNT(*) FROM messages m
                    WHERE m.conversation_id = c.id) AS message_count
            FROM conversations c
            WHERE c.user_id = %s AND c.deleted_at IS NOT NULL
            ORDER BY c.deleted_at DESC
            """,
            (user_id,)
        )
        return [dict(row) for row in cursor.fetchall()]


def restore_conversation(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID
) -> dict | None:
    """Restaura una conversación de la papelera. folder_id se preserva."""
    with pool.connection() as connection:
        cursor = connection.execute(
            f"""
            UPDATE conversations c
            SET deleted_at = NULL, updated_at = NOW()
            WHERE c.id = %s AND c.user_id = %s AND c.deleted_at IS NOT NULL
            {_CONVERSATION_RETURNING_SQL}
            """,
            (conversation_id, user_id)
        )
        row = cursor.fetchone()
        return dict(row) if row else None


# Tablas dependientes (FK RESTRICT hacia research_jobs) que deben resolverse
# antes de borrar una conversación de forma permanente. Se ordena de hijos a
# padres; research_jobs va al final. Las tablas de research se crean por
# migración, por lo que se verifican con to_regclass antes de borrar.
_RESEARCH_DEPENDENT_TABLES = (
    "research_candidates",
    "research_validation_outcomes",
    "research_decisions",
    "research_artifact_versions",
    "research_job_attempts",
    "research_jobs",
)


def _resolve_dependent_rows(connection, conversation_id: UUID) -> None:
    for table in _RESEARCH_DEPENDENT_TABLES:
        row = connection.execute("SELECT to_regclass(%s)", (table,)).fetchone()
        if row is None or not row["to_regclass"]:
            continue
        if table == "research_jobs":
            connection.execute(
                "DELETE FROM research_jobs WHERE conversation_id = %s",
                (conversation_id,)
            )
        else:
            connection.execute(
                f"DELETE FROM {table} WHERE job_id IN "
                "(SELECT id FROM research_jobs WHERE conversation_id = %s)",
                (conversation_id,)
            )


def _hard_delete_conversation(connection, conversation_id: UUID, user_id: UUID) -> bool:
    """Borrado permanente dentro de una transacción ya abierta.

    Resuelve filas dependientes (research_* y jobs) y borra mensajes y la
    propia conversación.
    """
    _resolve_dependent_rows(connection, conversation_id)

    connection.execute(
        "DELETE FROM jobs WHERE conversation_id = %s",
        (conversation_id,)
    )
    connection.execute(
        "DELETE FROM messages WHERE conversation_id = %s",
        (conversation_id,)
    )
    connection.execute(
        """
        DELETE FROM conversations
        WHERE id = %s AND user_id = %s
        """,
        (conversation_id, user_id)
    )
    return True


def delete_conversation_permanently(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID
) -> bool:
    """Borrado permanente: mensajes, jobs y filas de research dependientes."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id FROM conversations
            WHERE id = %s AND user_id = %s
            """,
            (conversation_id, user_id)
        )
        if cursor.fetchone() is None:
            return False
        return _hard_delete_conversation(connection, conversation_id, user_id)


def empty_trash(
    pool: ConnectionPool,
    user_id: UUID
) -> int:
    """Borrado permanente de todas las conversaciones eliminadas del usuario."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id FROM conversations
            WHERE user_id = %s AND deleted_at IS NOT NULL
            """,
            (user_id,)
        )
        rows = [dict(row) for row in cursor.fetchall()]

        count = 0
        for row in rows:
            if _hard_delete_conversation(connection, row["id"], user_id):
                count += 1
        return count