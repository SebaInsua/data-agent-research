"""Database service for PostgreSQL connection pool and LangGraph checkpointing."""

import os
from typing import Tuple

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool, ConnectionPool


def validate_test_environment() -> None:
    """Validate testing environment requirements strictly.

    Requirements:
    - APP_ENV must be set to 'testing'
    - DATA_AGENT_TEST_DATABASE_URL must be set (no fallback allowed)
    - DSN validated via validate_test_dsn for host/port/db constraints:
      - host='127.0.0.1'
      - port='5433'
      - dbname='test_research'

    Raises:
        RuntimeError: If any requirement is not met. Error message does not
            leak parsed values or credentials.
    """
    # Require APP_ENV=testing
    if os.getenv("APP_ENV") != "testing":
        raise RuntimeError("invalid database configuration")

    # Require dedicated test URL env var - no fallback allowed in testing mode
    test_dsn = os.getenv("DATA_AGENT_TEST_DATABASE_URL")
    if not test_dsn:
        raise RuntimeError("invalid database configuration")

    # Validate DSN format and exact constraints using persistence.py validator
    from app.services.persistence import validate_test_dsn
    validate_test_dsn(test_dsn)


def get_validated_test_dsn() -> str:
    """Centralized validation for testing mode DSN resolution.

    This function MUST be called before ANY connection attempt in testing mode.
    It validates APP_ENV, required env var presence, and DSN constraints.

    Returns:
        Validated DSN string from DATA_AGENT_TEST_DATABASE_URL if all requirements met

    Raises:
        RuntimeError: If testing environment not properly configured or DSN invalid.
            Does not leak credentials or parsed values in error messages.
    """
    # Require APP_ENV=testing (can be set by launcher, not required from parent)
    if os.getenv("APP_ENV") != "testing":
        raise RuntimeError("invalid database configuration")

    # Require dedicated test URL env var - NO FALLBACK allowed in testing mode
    test_dsn = os.getenv("DATA_AGENT_TEST_DATABASE_URL")
    if not test_dsn:
        raise RuntimeError("invalid database configuration")

    # Validate DSN format and exact constraints using persistence.py validator
    from app.services.persistence import validate_test_dsn
    validate_test_dsn(test_dsn)  # Validates and rejects invalid DSNs
    return test_dsn  # Return original DSN string after validation passes


class DatabaseService:
    """Servicio de base de datos simplificado para pruebas ResearchCacheService.

    In testing mode (APP_ENV=testing), requires DATA_AGENT_TEST_DATABASE_URL env var
    with validated DSN (host=127.0.0.1, port=5433, dbname=test_research). No fallback
    to DATABASE_URL or TEST_DATABASE_URL allowed.
    """

    def __init__(self, database_url=None):
        # In testing mode, MUST use validated dedicated test DSN - no fallback
        if os.getenv("APP_ENV") == "testing":
            # This validates and returns the exact DSN from DATA_AGENT_TEST_DATABASE_URL
            validated_dsn = get_validated_test_dsn()
            database_url = validated_dsn
        elif database_url is None:
            # Non-testing mode: allow legacy fallbacks only outside testing
            from os import environ
            database_url = environ.get('TEST_DATABASE_URL') or environ.get('DATABASE_URL')

        self.pool = ConnectionPool(
            conninfo=database_url,
            min_size=1,
            max_size=5,
            kwargs={"row_factory": dict_row},
            open=True,
        )

    def get_connection(self):
        """Devuelve una conexión del pool."""
        return self.pool.connection()

    def execute(self, sql, params=None):
        """Ejecuta SQL con commit automático para transacciones simples."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            conn.commit()
            return cursor.rowcount if cursor else 0

    def fetchone(self, sql, params=None):
        """Devuelve el primer resultado de una consulta SELECT."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            rows = cursor.fetchall()
            cursor.close()
            return rows

    def close(self):
        """Cierra el pool de conexiones."""
        if hasattr(self, 'pool') and self.pool:
            self.pool.close()


def create_database_resources(
    database_url: str
) -> tuple[ConnectionPool, "PostgresSaver"]:
    """
    Crea el pool de conexiones y el checkpointer de LangGraph.

    In testing mode, uses ONLY DATA_AGENT_TEST_DATABASE_URL env var,
    ignores caller-provided database_url to prevent bypass attacks.

    Args:
        database_url: Ignored in testing mode. For non-testing use only.
            If provided with non-testing env, validated and used directly.

    Returns:
        Tuple of (pool, checkpointer)

    Raises:
        RuntimeError: If testing validation fails or pool creation fails.
    """
    # In testing mode: MUST use DATA_AGENT_TEST_DATABASE_URL, ignore caller arg
    if os.getenv("APP_ENV") == "testing":
        validated_dsn = get_validated_test_dsn()
        database_url = validated_dsn  # Use validated DSN, not caller input

    pool = ConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=10,
        # Hardening: validate each pooled connection before handing it out, so
        # a stale or broken connection is replaced instead of failing a query.
        check=ConnectionPool.check_connection,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row
        },
        open=False
    )

    pool.open()

    from langgraph.checkpoint.postgres import PostgresSaver
    checkpointer = PostgresSaver(pool)
    checkpointer.setup()

    return pool, checkpointer


def _create_research_namespace_saver(pool):
    """Build the private logical-research adapter over LangGraph's root saver."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    class ResearchNamespaceAsyncPostgresSaver(AsyncPostgresSaver):
        async def aget_tuple(self, config):
            configurable = config.get("configurable", {}) or {}
            if configurable.get("checkpoint_ns") != "research":
                return await super().aget_tuple(config)

            # LangGraph 1.2.x forces root-graph checkpoints into namespace "".
            # Resolve only this private logical namespace through that root slot.
            storage_config = dict(config)
            storage_config["configurable"] = dict(configurable)
            storage_config["configurable"]["checkpoint_ns"] = ""
            result = await super().aget_tuple(storage_config)
            if result is None:
                return None

            logical_config = dict(result.config)
            logical_configurable = dict(logical_config.get("configurable", {}))
            logical_configurable["checkpoint_ns"] = "research"
            logical_config["configurable"] = logical_configurable
            return result._replace(config=logical_config)

    return ResearchNamespaceAsyncPostgresSaver(pool)


async def create_async_research_resources(
    database_url: str,
) -> tuple[AsyncConnectionPool, "AsyncPostgresSaver"]:
    """Create an async checkpoint pool/saver for the research graph.

    The existing synchronous pool remains the execution-store and legacy-graph
    resource. LangGraph's ``astream`` requires the async saver implementation.
    Testing mode retains the same strict, dedicated test-DSN guard as the sync
    factory; no caller-supplied URL can bypass it.
    """
    if os.getenv("APP_ENV") == "testing":
        database_url = get_validated_test_dsn()

    pool = AsyncConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=10,
        # Hardening: validate each pooled connection before handing it out, so
        # a stale or broken connection is replaced instead of failing a query.
        check=AsyncConnectionPool.check_connection,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
        },
        open=False,
    )

    try:
        await pool.open()
        await pool.wait(timeout=10)
        checkpointer = _create_research_namespace_saver(pool)
        await checkpointer.setup()
        return pool, checkpointer
    except BaseException:
        await pool.close()
        raise
