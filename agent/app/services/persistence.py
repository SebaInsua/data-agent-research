"""Strict PostgreSQL persistence configuration and validation.

This module provides the database_url fixture that enforces:
- APP_ENV must be set to 'testing'
- DATA_AGENT_TEST_DATABASE_URL environment variable must be set  
- DSN must parse via psycopg.conninfo.conninfo_to_dict() to:
  - host='127.0.0.1'
  - port=5433 (as integer-normalized string)
  - dbname='test_research'
- Effective server identity proven via read-only session probe

On validation failure, raises RuntimeError (not skip). Uses generic error
messages that do not leak parsed values or credentials.
"""

import os
from contextlib import contextmanager

import psycopg
import psycopg.conninfo
from typing_extensions import Generator


def validate_test_dsn(dsn: str) -> dict:
    """Validate DSN parses to exact testing configuration.

    Args:
        dsn: PostgreSQL connection string in any valid form (URL or keyword)

    Returns:
        Parsed conninfo dict if validation passes

    Raises:
        RuntimeError: If DSN fails parsing, multi-host config detected,
            or doesn't match exact expected values. Error message does not
            echo parsed values to avoid leaking markers.
    """
    try:
        parsed = psycopg.conninfo.conninfo_to_dict(dsn)
    except Exception:
        raise RuntimeError("invalid database configuration") from None

    # Reject multi-host (array) or other non-scalar configs
    if isinstance(parsed.get("host"), list):
        raise RuntimeError("invalid database configuration")

    host = parsed.get("host")
    port = parsed.get("port")
    dbname = parsed.get("dbname")

    expected_host = "127.0.0.1"
    expected_port = "5433"  # psycopg returns port as string
    expected_dbname = "test_research"

    if host != expected_host:
        raise RuntimeError("invalid database configuration")

    if str(port) != expected_port:
        raise RuntimeError("invalid database configuration")

    if dbname != expected_dbname:
        raise RuntimeError("invalid database configuration")

    return parsed


@contextmanager
def connection_context(dsn: str) -> Generator[str, None, None]:
    """Context-managed psycopg v3 connection with read-only session.

    Proves effective client destination via driver-side conn.info and
    validates the connected database. Does NOT require server inet values
    to match client target (NAT/port-mapping scenarios).

    Args:
        dsn: PostgreSQL connection string (already validated to exact format)

    Yields:
        The same DSN that was passed in, after proving client destination

    Raises:
        RuntimeError: On any connection error or validation failure.
            Error messages are generic and do not echo target values.
    """
    conn = None
    try:
        with psycopg.connect(
            dsn,
            connect_timeout=5,
            options="-c default_transaction_read_only=on"
        ) as conn:
            # Validate client's actual destination via driver-side conn.info
            client_host = getattr(conn.info, "host", None)
            if client_host != "127.0.0.1":
                raise RuntimeError("connection mismatch")

            client_port = getattr(conn.info, "port", None)
            if str(client_port) != "5433":
                raise RuntimeError("connection mismatch")

            # Query effective database to confirm read-only session works
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT current_database()")
                row = cursor.fetchone()
                if not row or row[0] != "test_research":
                    raise RuntimeError("database mismatch")
            finally:
                cursor.close()

            yield dsn

    except Exception:
        raise RuntimeError("database connection failed") from None


def database_url() -> str:
    """Strict database URL fixture for persistence tests.

    Requires APP_ENV=testing and DATA_AGENT_TEST_DATABASE_URL env var.
    Validates DSN format via psycopg.conninfo parsing, then enters
    connection_context to prove effective server identity before returning.

    Yields:
        The same validated DSN after server proof completes

    Raises:
        RuntimeError: On validation failure (not skip). Error messages are
            generic and do not leak target values or credentials.
    """
    # Require testing environment
    if os.getenv("APP_ENV") != "testing":
        raise RuntimeError("invalid database configuration")

    # Require dedicated test URL env var (no .env fallback)
    test_dsn = os.getenv("DATA_AGENT_TEST_DATABASE_URL")
    if not test_dsn:
        raise RuntimeError("invalid database configuration")

    # Validate DSN format and exact parsing targets
    validate_test_dsn(test_dsn)

    # Prove effective server identity via read-only session probe
    # connection_context will fail fast on any mismatch or error
    with connection_context(test_dsn):
        return test_dsn
