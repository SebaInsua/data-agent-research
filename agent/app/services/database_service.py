
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from langgraph.checkpoint.postgres import PostgresSaver


def create_database_resources(
    database_url: str
) -> tuple[ConnectionPool, PostgresSaver]:
    """
    Crea el pool de conexiones y el checkpointer de LangGraph.
    """

    pool = ConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=10,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row
        },
        open=False
    )

    pool.open()

    try:
        checkpointer = PostgresSaver(pool)
        checkpointer.setup()

        return pool, checkpointer

    except Exception:
        pool.close()
        raise
