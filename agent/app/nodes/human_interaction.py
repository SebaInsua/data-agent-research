
from langgraph.types import interrupt

from app.graph.state import AgentState
from app.core.exceptions import AgentException


def human_interaction(state: AgentState) -> dict:
    """
    Interrumpe la ejecución para solicitar información al usuario
    y registra su respuesta.
    """

    intervention_id = state.get("intervention_id")
    intervention_type = state.get("intervention_type")
    questions = state.get("questions", [])

    if not intervention_id:
        raise AgentException(
            "No existe un identificador para la intervención humana."
        )

    if not questions:
        raise AgentException(
            "No hay preguntas pendientes para el usuario."
        )

    response = interrupt({
        "intervention_id": intervention_id,
        "type": intervention_type,
        "questions": questions
    })

    return {
        "user_responses": [
            {
                "intervention_id": intervention_id,
                "type": intervention_type,
                "questions": questions,
                "response": response
            }
        ],
        "questions": []
    }
