
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from app.graph.state import AgentState
from app.nodes.plan_node import plan_task
from app.nodes.validate_node import validate_plan
from app.nodes.human_interaction import human_interaction


def route_after_validation(state: AgentState) -> str:
    """
    Determina si el plan necesita una intervención
    o si la planificación debe finalizar.
    """

    return state["status"]


def route_after_interaction(state: AgentState) -> str:
    """
    Determina hacia dónde continúa el flujo
    después de recibir una respuesta humana.
    """

    intervention_type = state.get("intervention_type")

    if intervention_type == "clarification":
        return "plan_task"

    raise ValueError(
        f"Tipo de intervención no soportado: {intervention_type}"
    )


def build_graph(checkpointer=None):
    """
    Construye y compila el grafo de planificación.
    """

    builder = StateGraph(AgentState)

    builder.add_node("plan_task", plan_task)
    builder.add_node("validate_plan", validate_plan)
    builder.add_node("human_interaction", human_interaction)

    builder.set_entry_point("plan_task")

    builder.add_edge("plan_task", "validate_plan")

    builder.add_conditional_edges(
        "validate_plan",
        route_after_validation,
        {
            "needs_clarification": "human_interaction",
            "plan_ready": END,
            "rejected": END
        }
    )

    builder.add_conditional_edges(
        "human_interaction",
        route_after_interaction,
        {
            "plan_task": "plan_task"
        }
    )

    if checkpointer is None:
        checkpointer = MemorySaver()

    return builder.compile(checkpointer=checkpointer)
