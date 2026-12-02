
import pytest

from app.core.exceptions import AgentException
from app.nodes import plan_node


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
                            {
                                "name": "email",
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


def test_plan_task_tool_call_success(monkeypatch, initial_state):
    model_response = {
        "message": {
            "content": "",
            "tool_calls": [
                {
                    "function": {
                        "name": "remove_duplicates",
                        "arguments": {
                            "file_id": "file-001",
                            "target": "Clientes",
                            "parameters": {
                                "columns": ["email"],
                                "keep": "last"
                            }
                        }
                    }
                }
            ]
        }
    }

    captured = {}

    def mock_call_model(messages, tools):
        captured["tools"] = tools
        return model_response

    monkeypatch.setattr(
        plan_node,
        "call_model",
        mock_call_model
    )

    result = plan_node.plan_task(initial_state)

    assert len(result["plan"]) == 1

    operation = result["plan"][0]

    assert operation["operation"] == "remove_duplicates"
    assert operation["file_id"] == "file-001"
    assert operation["target"] == "Clientes"
    assert operation["parameters"] == {
        "columns": ["email"],
        "keep": "last"
    }

    assert result["expected_validations"] == []
    assert result["questions"] == []
    assert result["issues"] == []
    assert "status" not in result

    assert len(captured["tools"]) == 1
    assert captured["tools"][0]["function"]["name"] == "remove_duplicates"


def test_plan_task_unknown_tool(monkeypatch, initial_state):
    monkeypatch.setattr(
        plan_node,
        "call_model",
        lambda messages, tools: {
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "unknown_operation",
                            "arguments": {}
                        }
                    }
                ]
            }
        }
    )

    result = plan_node.plan_task(initial_state)

    assert result["plan"] == []
    assert result["issues"]
    assert "unknown_operation" in result["issues"][0]


def test_plan_task_invalid_tool_arguments(monkeypatch, initial_state):
    monkeypatch.setattr(
        plan_node,
        "call_model",
        lambda messages, tools: {
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "remove_duplicates",
                            "arguments": {
                                "file_id": "file-001"
                            }
                        }
                    }
                ]
            }
        }
    )

    result = plan_node.plan_task(initial_state)

    assert result["plan"] == []
    assert result["issues"]
    assert "argumentos inválidos" in result["issues"][0]


def test_plan_task_tool_arguments_invalid_json(monkeypatch, initial_state):
    monkeypatch.setattr(
        plan_node,
        "call_model",
        lambda messages, tools: {
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "remove_duplicates",
                            "arguments": "{invalid json"
                        }
                    }
                ]
            }
        }
    )

    result = plan_node.plan_task(initial_state)

    assert result["plan"] == []
    assert result["issues"]
    assert "JSON inválidos" in result["issues"][0]


def test_plan_task_without_tool_calls(monkeypatch, initial_state):
    monkeypatch.setattr(
        plan_node,
        "call_model",
        lambda messages, tools: {
            "message": {
                "content": """
                {
                    "questions": [
                        "¿Qué columna querés utilizar?"
                    ],
                    "issues": []
                }
                """
            }
        }
    )

    result = plan_node.plan_task(initial_state)

    assert result["plan"] == []
    assert result["questions"] == [
        "¿Qué columna querés utilizar?"
    ]
    assert result["issues"] == []
    assert "status" not in result


def test_plan_task_empty_response(monkeypatch, initial_state):
    monkeypatch.setattr(
        plan_node,
        "call_model",
        lambda messages, tools: {
            "message": {
                "content": "",
                "tool_calls": []
            }
        }
    )

    with pytest.raises(AgentException):
        plan_node.plan_task(initial_state)


def test_plan_task_text_response_without_tool_calls(
    monkeypatch,
    initial_state
):
    model_text = (
        "No tengo una operación disponible para traducir "
        "los nombres de clientes."
    )

    monkeypatch.setattr(
        plan_node,
        "call_model",
        lambda messages, tools: {
            "message": {
                "content": model_text,
                "tool_calls": []
            }
        }
    )

    result = plan_node.plan_task(initial_state)

    assert result["plan"] == []
    assert result["expected_validations"] == []
    assert result["questions"] == []
    assert result["issues"] == [model_text]


def test_plan_task_invalid_schema(monkeypatch, initial_state):
    monkeypatch.setattr(
        plan_node,
        "call_model",
        lambda messages, tools: {
            "message": {
                "content": """
                {
                    "questions": "Esto debería ser una lista",
                    "issues": []
                }
                """
            }
        }
    )

    with pytest.raises(AgentException):
        plan_node.plan_task(initial_state)
