from uuid import UUID

from psycopg_pool import ConnectionPool


JOB_STATUSES = ("processing", "needs_clarification", "plan_ready", "rejected")


def create_jobs_table(pool: ConnectionPool) -> None:
    """Crea la persistencia de Jobs vinculados a conversaciones."""
    with pool.connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id UUID PRIMARY KEY,
                conversation_id UUID NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                thread_id UUID NOT NULL UNIQUE,
                status VARCHAR(30) NOT NULL
                    CHECK (status IN (
                        'processing',
                        'needs_clarification',
                        'plan_ready',
                        'rejected'
                    )),
                intervention_id UUID,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_jobs_conversation_created
            ON jobs(conversation_id, created_at DESC);
        """)
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_one_active_per_conversation
            ON jobs(conversation_id)
            WHERE status IN ('processing', 'needs_clarification');
        """)


def create_job(
    pool: ConnectionPool,
    job_id: UUID,
    conversation_id: UUID,
    thread_id: UUID,
    status: str = "processing",
) -> dict:
    """Crea un Job para una conversación."""
    if status not in JOB_STATUSES:
        raise ValueError(f"Estado de Job no válido: {status}")

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO jobs (id, conversation_id, thread_id, status)
            VALUES (%s, %s, %s, %s)
            RETURNING id, conversation_id, thread_id, status,
                      intervention_id, created_at, updated_at
            """,
            (job_id, conversation_id, thread_id, status),
        )
        return dict(cursor.fetchone())


def get_job(
    pool: ConnectionPool,
    job_id: UUID,
    user_id: UUID,
) -> dict | None:
    """Obtiene un Job solamente si la conversación pertenece al usuario."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT j.id, j.conversation_id, j.thread_id, j.status,
                   j.intervention_id, j.created_at, j.updated_at
            FROM jobs j
            INNER JOIN conversations c ON c.id = j.conversation_id
            WHERE j.id = %s AND c.user_id = %s
            """,
            (job_id, user_id),
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def get_active_job_by_conversation(
    pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID,
) -> dict | None:
    """Obtiene el Job activo de una conversación propiedad del usuario."""
    with pool.connection() as connection:
        cursor = connection.execute(
            """
            SELECT j.id, j.conversation_id, j.thread_id, j.status,
                   j.intervention_id, j.created_at, j.updated_at
            FROM jobs j
            INNER JOIN conversations c ON c.id = j.conversation_id
            WHERE j.conversation_id = %s
              AND c.user_id = %s
              AND j.status IN ('processing', 'needs_clarification')
            ORDER BY j.created_at DESC
            LIMIT 1
            """,
            (conversation_id, user_id),
        )
        row = cursor.fetchone()
        return dict(row) if row else None


def update_job_status(
    pool: ConnectionPool,
    job_id: UUID,
    status: str,
    intervention_id: UUID | None = None,
) -> bool:
    """Actualiza el estado y la intervención pendiente del Job."""
    if status not in JOB_STATUSES:
        raise ValueError(f"Estado de Job no válido: {status}")

    with pool.connection() as connection:
        cursor = connection.execute(
            """
            UPDATE jobs
            SET status = %s,
                intervention_id = %s,
                updated_at = NOW()
            WHERE id = %s
            """,
            (status, intervention_id, job_id),
        )
        return cursor.rowcount > 0
