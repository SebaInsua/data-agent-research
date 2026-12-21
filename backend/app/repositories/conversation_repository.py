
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

        # Archivar/ocultar en vez de borrar: marca la conversación archivada
        # sin tocar research_artifact_versions (inmutables por trigger).
        connection.execute("""
            ALTER TABLE conversations
            ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ NULL;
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
              AND c.archived_at IS NULL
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


def archive_conversation(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID
) -> bool:
    """Oculta una conversación de la papelera marcándola como archivada.

    No borra filas: la conversación, sus mensajes, jobs y la investigación
    asociada se conservan intactos. Los artefactos de research son
    inmutables (trigger), así que no se intenta borrarlos. Solo aplica a
    conversaciones en la papelera (deleted_at) todavía no archivadas.
    Devuelve False si no existe, no pertenece al usuario, o ya está archivada.
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE conversations
            SET archived_at = NOW()
            WHERE id = %s AND user_id = %s
              AND deleted_at IS NOT NULL
              AND archived_at IS NULL
            """,
            (conversation_id, user_id)
        )
        return cursor.rowcount > 0


def archive_trash(
    pool: ConnectionPool,
    user_id: UUID
) -> int:
    """Archiva todas las conversaciones en la papelera del usuario.

    Equivalente a 'vaciar la papelera' sin borrar datos: marca cada
    conversación como archivada y desaparece de la vista. Devuelve la
    cantidad archivada.
    """
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE conversations
            SET archived_at = NOW()
            WHERE user_id = %s
              AND deleted_at IS NOT NULL
              AND archived_at IS NULL
            """,
            (user_id,)
        )
        return cursor.rowcount