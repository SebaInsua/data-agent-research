
# -------------------------
# IMPORTS
# -------------------------

from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import ToolNode

from app.agent.state import AgentState
from app.agent.nodes import call_model, limit_reached
from app.agent.routing import route_after_model

from app.tools.registry import TOOLS


# -------------------------
# GRAPH BUILDER
# -------------------------

def build_graph(checkpointer=None, store=None):

    builder = StateGraph(AgentState)

    # Registro de nodos
    builder.add_node("call_model", call_model)
    builder.add_node("tools", ToolNode(TOOLS))
    builder.add_node("limit_reached", limit_reached)

    # Conexiones
    builder.add_edge(START, "call_model")

    builder.add_conditional_edges(
        "call_model",
        route_after_model,
        {
            "tools": "tools",
            "__end__": END,
            "limit_reached": "limit_reached"
        }
    )

    builder.add_edge("tools", "call_model")
    builder.add_edge("limit_reached", END)

    # Compilación
    return builder.compile(
        checkpointer=checkpointer,
        store=store
    )
