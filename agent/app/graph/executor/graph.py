from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.graph.executor.state import ExecutorState
from app.nodes.executor.assemble_product import assemble_product
from app.nodes.executor.brief_loader import brief_loader
from app.nodes.executor.content_generator import content_generator
from app.nodes.executor.product_planner import product_planner


def route_after_loader(state: ExecutorState):
    """Skip the rest of the graph when the brief is unusable."""
    return END if state.get("status") == "failed" else "product_planner"


def build_executor_graph(checkpointer=None):
    """Build and compile the executor graph (linear, honest degradation)."""
    if checkpointer is None:
        checkpointer = MemorySaver()

    builder = StateGraph(ExecutorState)
    builder.add_node("brief_loader", brief_loader)
    builder.add_node("product_planner", product_planner)
    builder.add_node("content_generator", content_generator)
    builder.add_node("assemble_product", assemble_product)

    builder.add_edge(START, "brief_loader")
    builder.add_conditional_edges("brief_loader", route_after_loader)
    builder.add_edge("product_planner", "content_generator")
    builder.add_edge("content_generator", "assemble_product")
    builder.add_edge("assemble_product", END)

    return builder.compile(checkpointer=checkpointer)


executor_graph = build_executor_graph()