from functools import lru_cache
from typing import TypedDict, Callable, Optional
import uuid
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from langgraph.checkpoint.memory import MemorySaver

from app.graph.research.state import ResearchState
from app.nodes.research.planner import build_research_plan
from app.nodes.research.worker import research_worker
from app.nodes.research.aggregator import aggregate_evidence
from app.nodes.research.evaluator import evaluate_opportunity
from app.nodes.research.report import generate_report

def build_research_graph(checkpointer=None, worker=None):
    """Build and compile the research graph with async-native worker."""
    if checkpointer is None:
        checkpointer = MemorySaver()  # Keep for tests
    
    builder = StateGraph(ResearchState)
    # Use async-native worker directly, no sync wrapper needed
    worker = worker or research_worker
    
    builder.add_node("research_planner", build_research_plan)
    builder.add_node("research_worker", worker)
    builder.add_node("aggregate_evidence", aggregate_evidence)
    builder.add_node("evaluate_opportunity", evaluate_opportunity)
    from app.nodes.research.report import generate_report
    builder.add_node("generate_report", generate_report)

    builder.add_edge(START, "research_planner")
    
    def dispatch_research(state: ResearchState):
        tasks = state.get("research_plan", [])
        if not tasks:
            return "aggregate_evidence"
        return [Send("research_worker", {**state, "current_task": task}) for task in tasks]
    
    builder.add_conditional_edges("research_planner", dispatch_research)
    builder.add_edge("research_worker", "aggregate_evidence")
    builder.add_edge("aggregate_evidence", "evaluate_opportunity")
    builder.add_edge("evaluate_opportunity", "generate_report")
    builder.add_edge("generate_report", END)

    return builder.compile(checkpointer=checkpointer)


# Create default graph instance
research_graph = build_research_graph()

