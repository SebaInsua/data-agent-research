
from uuid import UUID

from psycopg_pool import ConnectionPool


def create_users_table(pool: ConnectionPool) -> None:
    with pool.connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id UUID PRIMARY KEY,
                email VARCHAR(255) NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)


def create_user(
    pool: ConnectionPool,
    user_id: UUID,
    email: str,
    password_hash: str
) -> dict:

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO users (id, email, password_hash)
            VALUES (%s, %s, %s)
            RETURNING id, email, created_at
            """,
            (user_id, email, password_hash)
        )

        return dict(cursor.fetchone())


def get_user_by_email(
    pool: ConnectionPool,
    email: str
) -> dict | None:

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, email, password_hash, created_at
            FROM users
            WHERE email = %s
            """,
            (email,)
        )

        row = cursor.fetchone()

        return dict(row) if row else None


def get_user_by_id(
    pool: ConnectionPool,
    user_id: UUID
) -> dict | None:

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT id, email, password_hash, created_at
            FROM users
            WHERE id = %s
            """,
            (user_id,)
        )

        row = cursor.fetchone()

        return dict(row) if row else None
