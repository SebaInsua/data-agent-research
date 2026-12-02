
from fastapi.testclient import TestClient

from app.main import app
from app.graph.graph import build_graph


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


def test_task_api_human_interaction(monkeypatch):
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

    # Cada prueba utiliza una ejecución nueva del grafo.
    monkeypatch.setattr(
        app.state,
        "graph",
        build_graph()
    )

    client = TestClient(app)

    thread_id = "test-api-thread-001"

    task_request = {
        "job_id": "job-api-001",
        "thread_id": thread_id,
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

    # 1. Iniciar planificación.
    response = client.post(
        "/tasks/plan",
        json=task_request
    )

    assert response.status_code == 200

    data = response.json()

    assert data["job_id"] == "job-api-001"
    assert data["thread_id"] == thread_id
    assert data["status"] == "needs_clarification"
    assert data["intervention_id"] is not None
    assert data["intervention_type"] == "clarification"
    assert data["intervention_status"] == "pending"
    assert data["questions"]

    intervention_id = data["intervention_id"]

    # 2. Intentar responder con un ID incorrecto.
    wrong_response = client.post(
        f"/tasks/interventions/invalid-id/respond",
        json={
            "thread_id": thread_id,
            "response": "Utilizá la columna email"
        }
    )

    assert wrong_response.status_code == 404

    # 3. Responder la intervención correcta.
    response = client.post(
        f"/tasks/interventions/{intervention_id}/respond",
        json={
            "thread_id": thread_id,
            "response": "Utilizá la columna email"
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["job_id"] == "job-api-001"
    assert data["thread_id"] == thread_id
    assert data["status"] == "plan_ready"
    assert data["intervention_id"] == intervention_id
    assert data["intervention_status"] == "resolved"
    assert data["plan"][0]["parameters"]["columns"] == ["email"]

    # 4. Consultar el estado de la ejecución.
    response = client.get(
        f"/tasks/threads/{thread_id}/state"
    )

    assert response.status_code == 200

    state = response.json()

    assert state["job_id"] == "job-api-001"
    assert state["status"] == "plan_ready"
    assert state["intervention_status"] == "resolved"

    # 5. Intentar responder nuevamente una intervención resuelta.
    repeated_response = client.post(
        f"/tasks/interventions/{intervention_id}/respond",
        json={
            "thread_id": thread_id,
            "response": "Otra respuesta"
        }
    )

    assert repeated_response.status_code == 409

    # Se planificó inicialmente y una vez después de la respuesta.
    assert len(plan_calls) == 2
