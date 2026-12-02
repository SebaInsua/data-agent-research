from fastapi import APIRouter, HTTPException, Request
from app.schemas.research import ResearchRequest, ResearchResponse

router = APIRouter()


@router.post("/run", response_model=ResearchResponse)
def run_research(request: ResearchRequest, http_request: Request):
    graph = getattr(http_request.app.state, "research_graph", None)
    if graph is None:
        raise HTTPException(status_code=503, detail="Research workflow no disponible.")
    config = {"configurable": {"thread_id": request.thread_id, "checkpoint_ns": "research"}}
    result = graph.invoke(request.model_dump(), config=config)
    return ResearchResponse(
        research_id=request.research_id,
        thread_id=request.thread_id,
        status=result.get("status", "unknown"),
        report=result.get("report"),
        errors=result.get("errors", []),
    )
