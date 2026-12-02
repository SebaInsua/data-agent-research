from typing import TypedDict, Annotated
import operator

from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    response: str
    iteration: int
    messages: Annotated[list, add_messages]
    history: Annotated[list, operator.add]