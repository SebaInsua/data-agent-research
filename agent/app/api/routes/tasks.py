
from fastapi import APIRouter, HTTPException, Request
from langgraph.types import Command

from app.schemas.task import (
    TaskRequest,
    TaskPlanResponse,
    InterventionResponseRequest
)


router = APIRouter()


def build_task_response(
    result: dict,
    thread_id: str
) -> TaskPlanResponse:
    """
    Construye la respuesta HTTP a partir del estado del grafo.
    """

    return TaskPlanResponse(
        job_id=result["job_id"],
        thread_id=thread_id,
        status=result["status"],
        plan=result.get("plan", []),
        expected_validations=result.get(
            "expected_validations", []
        ),
        questions=result.get("questions", []),
        issues=result.get("issues", []),
        intervention_id=result.get("intervention_id"),
        intervention_type=result.get("intervention_type"),
        intervention_status=result.get("intervention_status")
    )


@router.post("/plan", response_model=TaskPlanResponse)
def create_task_plan(
    request: TaskRequest,
    http_request: Request
):
    """
    Recibe una tarea e inicia el grafo de planificación.
    """

    graph = http_request.app.state.graph

    initial_state = request.model_dump()

    config = {
        "configurable": {
            "thread_id": request.thread_id
        }
    }

    result = graph.invoke(
        initial_state,
        config=config
    )

    return build_task_response(
        result,
        request.thread_id
    )


@router.post(
    "/interventions/{intervention_id}/respond",
    response_model=TaskPlanResponse
)
def respond_to_intervention(
    intervention_id: str,
    request: InterventionResponseRequest,
    http_request: Request
):
    """
    Recibe la respuesta del usuario y reanuda
    una intervención pendiente.
    """

    graph = http_request.app.state.graph

    config = {
        "configurable": {
            "thread_id": request.thread_id
        }
    }

    snapshot = graph.get_state(config)
    current_state = snapshot.values

    if not current_state:
        raise HTTPException(
            status_code=404,
            detail="No se encontró la ejecución solicitada."
        )

    if current_state.get("intervention_id") != intervention_id:
        raise HTTPException(
            status_code=404,
            detail="La intervención no pertenece a esta ejecución."
        )

    if current_state.get("intervention_status") != "pending":
        raise HTTPException(
            status_code=409,
            detail="La intervención no está pendiente."
        )

    result = graph.invoke(
        Command(resume=request.response),
        config=config
    )

    return build_task_response(
        result,
        request.thread_id
    )


@router.get(
    "/threads/{thread_id}/state",
    response_model=TaskPlanResponse
)
def get_task_state(
    thread_id: str,
    http_request: Request
):
    """
    Consulta el estado actual de una ejecución.
    """

    graph = http_request.app.state.graph

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    snapshot = graph.get_state(config)
    current_state = snapshot.values

    if not current_state:
        raise HTTPException(
            status_code=404,
            detail="No se encontró la ejecución solicitada."
        )

    return build_task_response(
        current_state,
        thread_id
    )
