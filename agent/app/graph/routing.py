
from app.graph.state import AgentState


def route_after_planning(state: AgentState) -> str:
    if state.get("status") == "plan_ready":
        return "validate_plan"

    return "end"
