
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
            SELECT id, user_id, title, created_at, updated_at
            FROM conversations
            WHERE user_id = %s
            ORDER BY updated_at DESC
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
            SELECT id, user_id, title, created_at, updated_at
            FROM conversations
            WHERE id = %s AND user_id = %s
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