
from uuid import uuid4

import pytest
from langgraph.types import Command

from app.core.config import get_settings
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
def database_url():
    settings = get_settings()

    if not settings.DATABASE_URL:
        pytest.skip("DATABASE_URL no está configurada.")

    return settings.DATABASE_URL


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
