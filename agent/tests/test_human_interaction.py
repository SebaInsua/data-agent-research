
from uuid import UUID

import pytest
from langgraph.types import Command

from app.graph.graph import build_graph


@pytest.fixture
def initial_state():
    return {
        "job_id": "12345",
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
                            {"name": "email", "data_type": "string"},
                            {"name": "nombre", "data_type": "string"}
                        ],
                        "sample": []
                    }
                ],
                "expected_output_example": None
            }
        ],
        "expected_output_example": None
    }


def make_operation(column, target="Clientes"):
    return {
        "operation": "remove_duplicates",
        "file_id": "file-001",
        "target": target,
        "parameters": {
            "columns": [column],
            "keep": "first"
        },
        "description": "Eliminar duplicados por email"
    }


def test_human_interaction_resume(
    initial_state,
    monkeypatch
):
    from app.graph import graph as graph_module

    plan_calls = []

    def mock_plan_task(state):
        plan_calls.append(state)

        if len(plan_calls) == 1:
            return {
                "plan": [make_operation("email", target="Ventas")],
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

    graph = build_graph()

    config = {
        "configurable": {
            "thread_id": "test-conversation-001"
        }
    }

    result = graph.invoke(initial_state, config=config)

    assert "__interrupt__" in result

    interruption = result["__interrupt__"][0].value

    assert interruption["type"] == "clarification"
    assert interruption["questions"]
    assert UUID(interruption["intervention_id"])

    intervention_id = interruption["intervention_id"]

    result = graph.invoke(
        Command(resume="Utilizá la columna email"),
        config=config
    )

    assert result["status"] == "plan_ready"
    assert result["intervention_status"] == "resolved"
    assert result["intervention_id"] == intervention_id

    assert len(result["user_responses"]) == 1

    response = result["user_responses"][0]

    assert response["intervention_id"] == intervention_id
    assert response["type"] == "clarification"
    assert response["response"] == "Utilizá la columna email"

    assert len(plan_calls) == 2

    assert (
        result["plan"][0]["parameters"]["columns"]
        == ["email"]
    )


def test_multiple_successive_clarifications(
    initial_state,
    monkeypatch
):
    from app.graph import graph as graph_module

    plan_calls = []

    def mock_plan_task(state):
        plan_calls.append(state)

        if len(plan_calls) == 1:
            return {
                "plan": [make_operation("email", target="Ventas")],
                "expected_validations": [],
                "questions": [],
                "issues": []
            }

        if len(plan_calls) == 2:
            assert len(state["user_responses"]) == 1

            assert (
                state["user_responses"][0]["response"]
                == "Utilizá la hoja Clientes"
            )

            return {
                "plan": [make_operation("direccion")],
                "expected_validations": [],
                "questions": [],
                "issues": []
            }

        assert len(state["user_responses"]) == 2

        assert (
            state["user_responses"][0]["response"]
            == "Utilizá la hoja Clientes"
        )

        assert (
            state["user_responses"][1]["response"]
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

    graph = build_graph()

    config = {
        "configurable": {
            "thread_id": "test-multiple-clarifications"
        }
    }

    # Primera planificación: necesita aclarar la hoja.
    result = graph.invoke(initial_state, config=config)

    assert "__interrupt__" in result

    first_interruption = result["__interrupt__"][0].value
    intervention_id = first_interruption["intervention_id"]

    # Primera respuesta: el usuario indica la hoja correcta.
    result = graph.invoke(
        Command(resume="Utilizá la hoja Clientes"),
        config=config
    )

    # Segunda planificación: ahora necesita aclarar la columna.
    assert "__interrupt__" in result

    second_interruption = result["__interrupt__"][0].value

    # El identificador debe conservarse.
    assert second_interruption["intervention_id"] == intervention_id

    # Segunda respuesta: el usuario indica la columna correcta.
    result = graph.invoke(
        Command(resume="Utilizá la columna email"),
        config=config
    )

    # Tercera planificación: el plan finalmente es válido.
    assert result["status"] == "plan_ready"
    assert result["intervention_status"] == "resolved"

    assert result["intervention_id"] == intervention_id

    # Ambas respuestas deben permanecer acumuladas.
    assert len(result["user_responses"]) == 2

    assert (
        result["user_responses"][0]["response"]
        == "Utilizá la hoja Clientes"
    )

    assert (
        result["user_responses"][1]["response"]
        == "Utilizá la columna email"
    )

    # Se debe haber ejecutado tres veces la planificación.
    assert len(plan_calls) == 3

    # El plan final debe utilizar la columna correcta.
    assert (
        result["plan"][0]["parameters"]["columns"]
        == ["email"]
    )


def test_rejected_plan_does_not_trigger_intervention(
    initial_state,
    monkeypatch
):
    from app.graph import graph as graph_module

    def mock_plan_task(state):
        return {
            "plan": [
                {
                    "operation": "unsupported_operation",
                    "file_id": "file-001",
                    "target": "Clientes",
                    "parameters": {},
                    "description": "Operación no soportada"
                }
            ],
            "expected_validations": [],
            "questions": [],
            "issues": []
        }

    monkeypatch.setattr(
        graph_module,
        "plan_task",
        mock_plan_task
    )

    graph = build_graph()

    config = {
        "configurable": {
            "thread_id": "test-rejected-plan"
        }
    }

    result = graph.invoke(initial_state, config=config)

    assert result["status"] == "rejected"

    assert "__interrupt__" not in result

    assert result.get("intervention_id") is None
    assert result.get("intervention_type") is None
    assert result.get("intervention_status") is None

    assert result.get("user_responses", []) == []
