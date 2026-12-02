
import pytest
from uuid import UUID

from app.nodes.validate_node import validate_plan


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
                ]
            }
        ],
        "expected_output_example": None
    }


def make_operation(**overrides):
    operation = {
        "operation": "remove_duplicates",
        "file_id": "file-001",
        "target": "Clientes",
        "parameters": {
            "columns": ["email"],
            "keep": "first"
        },
        "description": "Eliminar duplicados por email"
    }

    operation.update(overrides)
    return operation


def test_validate_plan_success(initial_state):
    initial_state["plan"] = [make_operation()]

    result = validate_plan(initial_state)

    assert result["status"] == "plan_ready"
    assert len(result["plan"]) == 1
    assert result["issues"] == []
    assert result["intervention_status"] is None


def test_validate_plan_unsupported_operation(initial_state):
    initial_state["plan"] = [
        make_operation(operation="delete_entire_database")
    ]

    result = validate_plan(initial_state)

    assert result["status"] == "rejected"
    assert result["plan"] == []
    assert "no está permitida" in result["issues"][0]


def test_validate_plan_missing_file(initial_state):
    initial_state["plan"] = [
        make_operation(file_id="file-999")
    ]

    result = validate_plan(initial_state)

    assert result["status"] == "rejected"
    assert "no existe" in result["issues"][0]


def test_validate_plan_missing_sheet(initial_state):
    initial_state["plan"] = [
        make_operation(target="Ventas")
    ]

    result = validate_plan(initial_state)

    assert result["status"] == "needs_clarification"
    assert result["plan"] == []
    assert result["questions"]
    assert "Ventas" in result["questions"][0]
    assert result["issues"] == []
    assert result["intervention_status"] == "pending"
    assert result["intervention_type"] == "clarification"
    assert UUID(result["intervention_id"])


def test_validate_plan_invalid_parameters(initial_state):
    initial_state["plan"] = [
        make_operation(
            parameters={
                "columns": ["email"],
                "keep": "all"
            }
        )
    ]

    result = validate_plan(initial_state)

    assert result["status"] == "rejected"
    assert "parámetros inválidos" in result["issues"][0]


def test_validate_plan_missing_column(initial_state):
    initial_state["plan"] = [
        make_operation(
            parameters={
                "columns": ["direccion"],
                "keep": "first"
            }
        )
    ]

    result = validate_plan(initial_state)

    assert result["status"] == "needs_clarification"
    assert result["plan"] == []
    assert result["questions"]
    assert "direccion" in result["questions"][0]
    assert result["issues"] == []
    assert result["intervention_status"] == "pending"
    assert result["intervention_type"] == "clarification"
    assert UUID(result["intervention_id"])


def test_validate_plan_preserves_intervention_id(initial_state):
    intervention_id = "123e4567-e89b-12d3-a456-426614174000"

    initial_state["plan"] = [
        make_operation(target="Ventas")
    ]
    initial_state["intervention_id"] = intervention_id
    initial_state["intervention_status"] = "pending"
    initial_state["intervention_type"] = "clarification"

    result = validate_plan(initial_state)

    assert result["status"] == "needs_clarification"
    assert result["intervention_id"] == intervention_id
    assert result["intervention_status"] == "pending"


def test_validate_plan_resolves_intervention(initial_state):
    intervention_id = "123e4567-e89b-12d3-a456-426614174000"

    initial_state["plan"] = [make_operation()]
    initial_state["intervention_id"] = intervention_id
    initial_state["intervention_status"] = "pending"
    initial_state["intervention_type"] = "clarification"

    result = validate_plan(initial_state)

    assert result["status"] == "plan_ready"
    assert result["intervention_status"] == "resolved"
    assert result["plan"]


def test_validate_plan_empty(initial_state):
    initial_state["plan"] = []

    result = validate_plan(initial_state)

    assert result["status"] == "rejected"
    assert "ninguna operación" in result["issues"][0]
