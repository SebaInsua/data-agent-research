from langgraph.prebuilt import tools_condition
from app.agent.state import AgentState

MAX_MODEL_CALLS = 5

def route_after_model(state: AgentState):

    last_message = state["messages"][-1]

    # Verificar si se alcanzó el límite
    if (
        last_message.tool_calls
        and state["iteration"] >= MAX_MODEL_CALLS
    ):
        return "limit_reached"

    # Delegar la decisión a LangGraph
    return tools_condition(state)
