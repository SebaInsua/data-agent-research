from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.store.postgres import PostgresStore

from app.core.config import get_settings
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row

def create_checkpointer():
    settings = get_settings()

    if not settings.DATABASE_URL:
        raise ValueError("No se encontró DATABASE_URL")

    return PostgresSaver.from_conn_string(
        settings.DATABASE_URL
    )


def create_store():
    settings = get_settings()

    if not settings.DATABASE_URL:
        raise ValueError("No se encontró DATABASE_URL")

    return PostgresStore.from_conn_string(
        settings.DATABASE_URL
    )

def create_connection_pool() -> ConnectionPool:
    settings = get_settings()

    if not settings.DATABASE_URL:
        raise ValueError("No se encontró DATABASE_URL")

    return ConnectionPool(
        conninfo=settings.DATABASE_URL,
        min_size=1,
        max_size=5,
        open=False,
        kwargs={"row_factory": dict_row}
    )