from uuid import UUID

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool


def create_files_table(pool: ConnectionPool) -> None:
    """Crea el registro persistente de archivos subidos por los usuarios."""
    with pool.connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS files (
                id UUID PRIMARY KEY,
                user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                filename VARCHAR(255) NOT NULL,
                extension VARCHAR(10) NOT NULL,
                size BIGINT NOT NULL CHECK (size > 0),
                storage_path TEXT NOT NULL,
                inspection JSONB NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_files_user_created
            ON files(user_id, created_at DESC);
        """)


def create_file(
    pool: ConnectionPool,
    file_id: UUID,
    user_id: UUID,
    filename: str,
    extension: str,
    size: int,
    storage_path: str,
    inspection: dict,
) -> dict:
    """Persiste los metadatos y la inspección del archivo."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO files (
                id, user_id, filename, extension, size, storage_path, inspection
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, user_id, filename, extension, size, inspection, created_at
            """,
            (
                file_id,
                user_id,
                filename,
                extension,
                size,
                storage_path,
                Jsonb(inspection),
            ),
        )
        return dict(cursor.fetchone())


def get_file(
    pool: ConnectionPool,
    file_id: UUID,
    user_id: UUID,
) -> dict | None:
    """Recupera un archivo únicamente si pertenece al usuario indicado."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, user_id, filename, extension, size,
                   storage_path, inspection, created_at
            FROM files
            WHERE id = %s AND user_id = %s
            """,
            (file_id, user_id),
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def get_files_by_user(pool: ConnectionPool, user_id: UUID) -> list[dict]:
    """Lista los archivos de un usuario sin exponer sus rutas físicas."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, user_id, filename, extension, size, inspection, created_at
            FROM files
            WHERE user_id = %s
            ORDER BY created_at DESC
            """,
            (user_id,),
        )
        return [dict(row) for row in cursor.fetchall()]
