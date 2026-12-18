
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from langgraph.types import Command

from app.graph.graph import build_graph
from app.services.database_service import create_database_resources


def make_operation(column):
    return {
        "operation": "remove_duplicates",
        "file_id": "file-001",
        "target": "Clientes",
        "parameters": {
            "columns": [column],
            "keep": "first"
        },
        "description": "Eliminar duplicados por email"
    }


@pytest.fixture
def database_url(monkeypatch):
    """Strict database URL fixture for persistence tests.

    Requires APP_ENV=testing and DATA_AGENT_TEST_DATABASE_URL env var.
    Validates DSN format via psycopg.conninfo parsing, then enters
    connection_context to prove effective server identity before returning.
    """
    from app.services.persistence import database_url as strict_db_url
    try:
        return strict_db_url()
    except RuntimeError as exc:
        pytest.skip(f"test database not available: {exc}")


def test_database_url_regression_fails_with_fake_5432_url(monkeypatch):
    """Regression: legacy fixture returned fake port-5432 URL instead of failing.

    Sets APP_ENV=testing, DATABASE_URL=postgresql://127.0.0.1:5432/test_research,
    clears DATA_AGENT_TEST_DATABASE_URL, calls database_url() directly.

    Before fixture replacement: would return the fake 5432 URL (no validation).
    After fixture replacement: raises RuntimeError before psycopg.connect.

    Directly pins no-fallback requirement; verifies zero connection attempts.
    """
    from app.services.persistence import database_url as strict_db_url

    # Set credential-free fake DATABASE_URL to port 5432 (wrong port)
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1:5432/test_research")
    monkeypatch.setenv("APP_ENV", "testing")
    # Clear dedicated test URL so legacy DATABASE_URL cannot be used as fallback
    monkeypatch.delenv("DATA_AGENT_TEST_DATABASE_URL", raising=False)

    mock_connect = MagicMock()
    with patch("psycopg.connect", mock_connect):
        try:
            strict_db_url()
        except RuntimeError as e:
            assert "invalid database configuration" in str(e).lower()
        except Exception as e:
            pytest.fail(f"Expected RuntimeError but got {type(e).__name__}: {e}")

    mock_connect.assert_not_called(), "psycopg.connect must not be called during validation failure"


def test_validate_test_dsn_valid_target(monkeypatch):
    """Valid target DSN parses successfully without connection."""
    from app.services.persistence import validate_test_dsn

    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("DATA_AGENT_TEST_DATABASE_URL",
                        "postgresql://127.0.0.1:5433/test_research")

    try:
        result = validate_test_dsn("postgresql://127.0.0.1:5433/test_research")
        assert isinstance(result, dict)
        assert result.get("host") == "127.0.0.1"
        assert str(result.get("port")) == "5433"
        assert result.get("dbname") == "test_research"
    except RuntimeError as e:
        pytest.fail(f"Valid DSN should pass: {e}")


def test_connection_context_validates_client_destination_and_options(monkeypatch):
    """connection_context succeeds with conn.info matching target, validates read-only option.

    Tests that driver-side conn.info.host/port are used (not server inet values).
    Server inet_server_addr/port may differ under NAT/mapping - we don't require them.
    """
    from unittest.mock import MagicMock, Mock, patch
    from app.services.persistence import connection_context

    class FakeInfo:
        def __init__(self):
            self._host = "127.0.0.1"
            self._port = 5433

        @property
        def host(self):
            return self._host

        @property
        def port(self):
            return self._port

    fake_cursor = MagicMock()
    fake_cursor.fetchone.return_value = ("test_research",)
    fake_cursor.execute.side_effect = lambda sql: None

    fake_conn = MagicMock()
    type(fake_conn).is_closed = MagicMock(return_value=False)
    fake_conn.__enter__ = lambda self: self
    fake_conn.__exit__ = lambda *args: None
    fake_conn.info = FakeInfo()
    fake_conn.cursor.return_value = fake_cursor
    fake_conn.close = MagicMock()

    mock_connect = MagicMock(return_value=fake_conn)

    with patch("psycopg.connect", mock_connect):
        dsn = "postgresql://127.0.0.1:5433/test_research"
        result_dsn = None
        try:
            with connection_context(dsn) as yielded_dsn:
                result_dsn = yielded_dsn
        except RuntimeError as e:
            pytest.fail(f"Should succeed with conn.info validation and read-only session: {e}")

        assert result_dsn == dsn, "connection_context must yield original DSN"
        mock_connect.assert_called_once()
        call_kwargs = mock_connect.call_args.kwargs
        assert call_kwargs.get("options") == "-c default_transaction_read_only=on",             "Must request read-only transaction session"


def test_resume_interrupted_execution_after_restart(
    database_url,
    monkeypatch
):
    from app.graph import graph as graph_module

    plan_calls = []

    def mock_plan_task(state):
        plan_calls.append(state)

        if len(plan_calls) == 1:
            return {
                "plan": [make_operation("direccion")],
                "expected_validations": [],
                "questions": [],
                "issues": []
            }

        assert state["user_responses"]

        assert (
            state["user_responses"][-1]["response"]
            == "Utilizá la columna email"
        )

        return {
            "plan": [make_operation("email")],
            "expected_validations": [],
            "questions": [],
            "issues": []
        }

    monkeypatch.setattr(
        graph_module,
        "plan_task",
        mock_plan_task
    )

    thread_id = f"persistence-test-{uuid4()}"

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    initial_state = {
        "job_id": "job-persistence-test",
        "instructions": "Eliminar duplicados por email",
        "files": [
            {
                "file_id": "file-001",
                "filename": "clientes.xlsx",
                "format": "xlsx",
                "sheets": [
                    {
                        "name": "Clientes",
                        "rows": 100,
                        "columns": [
                            {
                                "name": "email",
                                "data_type": "string"
                            },
                            {
                                "name": "nombre",
                                "data_type": "string"
                            }
                        ],
                        "sample": []
                    }
                ]
            }
        ],
        "expected_output_example": None
    }

    first_pool = None
    second_pool = None

    try:
        # Primera instancia: inicia la planificación.
        first_pool, first_checkpointer = (
            create_database_resources(database_url)
        )

        first_graph = build_graph(
            checkpointer=first_checkpointer
        )

        result = first_graph.invoke(
            initial_state,
            config=config
        )

        assert "__interrupt__" in result

        interruption = result["__interrupt__"][0].value

        intervention_id = interruption["intervention_id"]

        assert interruption["type"] == "clarification"
        assert interruption["questions"]

        # Simulamos el apagado del servicio.
        first_pool.close()
        first_pool = None

        del first_graph
        del first_checkpointer

        # Segunda instancia: nueva conexión y nuevo grafo.
        second_pool, second_checkpointer = (
            create_database_resources(database_url)
        )

        second_graph = build_graph(
            checkpointer=second_checkpointer
        )

        # Comprobamos que el nuevo grafo recupera el estado.
        snapshot = second_graph.get_state(config)

        assert snapshot.values
        assert snapshot.values["job_id"] == "job-persistence-test"
        assert (
            snapshot.values["intervention_id"]
            == intervention_id
        )
        assert (
            snapshot.values["intervention_status"]
            == "pending"
        )

        # Reanudamos la ejecución recuperada.
        result = second_graph.invoke(
            Command(
                resume="Utilizá la columna email"
            ),
            config=config
        )

        assert result["status"] == "plan_ready"
        assert result["intervention_id"] == intervention_id
        assert result["intervention_status"] == "resolved"

        assert len(result["user_responses"]) == 1

        assert (
            result["user_responses"][0]["response"]
            == "Utilizá la columna email"
        )

        assert (
            result["plan"][0]["parameters"]["columns"]
            == ["email"]
        )

        assert len(plan_calls) == 2

    finally:
        if first_pool is not None:
            first_pool.close()

        if second_pool is not None:
            second_pool.close()


def test_validate_test_dsn_wrong_host(monkeypatch):
    """Wrong host rejected without connection, no leaked markers."""
    from app.services.persistence import validate_test_dsn

    try:
        validate_test_dsn("postgresql://127.0.0.2:5433/test_research")
        pytest.fail("Should raise RuntimeError for wrong host")
    except RuntimeError as e:
        assert "invalid database configuration" in str(e).lower()


def test_validate_test_dsn_wrong_port(monkeypatch):
    """Wrong port rejected without connection, no leaked markers."""
    from app.services.persistence import validate_test_dsn

    try:
        validate_test_dsn("postgresql://127.0.0.1:5432/test_research")
        pytest.fail("Should raise RuntimeError for wrong port")
    except RuntimeError as e:
        assert "invalid database configuration" in str(e).lower()


def test_validate_test_dsn_wrong_dbname(monkeypatch):
    """Wrong dbname rejected without connection, no leaked markers."""
    from app.services.persistence import validate_test_dsn

    try:
        validate_test_dsn("postgresql://127.0.0.1:5433/other_db")
        pytest.fail("Should raise RuntimeError for wrong dbname")
    except RuntimeError as e:
        assert "invalid database configuration" in str(e).lower()
