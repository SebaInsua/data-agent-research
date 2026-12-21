from uuid import UUID

from psycopg_pool import ConnectionPool


def create_folders_table(pool: ConnectionPool) -> None:
    """Crea la persistencia de carpetas de conversaciones."""
    with pool.connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS folders (
                id UUID PRIMARY KEY,
                user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name VARCHAR(255) NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_folders_user_id
            ON folders(user_id);
        """)


def create_folder(
    pool: ConnectionPool,
    folder_id: UUID,
    user_id: UUID,
    name: str
) -> dict:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO folders (id, user_id, name)
            VALUES (%s, %s, %s)
            RETURNING id, user_id, name, created_at, updated_at
            """,
            (folder_id, user_id, name)
        )
        return dict(cursor.fetchone())


def list_folders(
    pool: ConnectionPool,
    user_id: UUID
) -> list[dict]:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, user_id, name, created_at, updated_at
            FROM folders
            WHERE user_id = %s
            ORDER BY created_at ASC
            """,
            (user_id,)
        )
        return [dict(row) for row in cursor.fetchall()]


def get_folder(
    pool: ConnectionPool,
    folder_id: UUID,
    user_id: UUID
) -> dict | None:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, user_id, name, created_at, updated_at
            FROM folders
            WHERE id = %s AND user_id = %s
            """,
            (folder_id, user_id)
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def rename_folder(
    pool: ConnectionPool,
    folder_id: UUID,
    user_id: UUID,
    name: str
) -> dict | None:
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE folders
            SET name = %s, updated_at = NOW()
            WHERE id = %s AND user_id = %s
            RETURNING id, user_id, name, created_at, updated_at
            """,
            (name, folder_id, user_id)
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def delete_folder(
    pool: ConnectionPool,
    folder_id: UUID,
    user_id: UUID
) -> bool:
    """Elimina la carpeta. Sus conversaciones quedan sin carpeta
    (conversations.folder_id ON DELETE SET NULL); nunca se borran."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            DELETE FROM folders
            WHERE id = %s AND user_id = %s
            """,
            (folder_id, user_id)
        )
        return cursor.rowcount > 0