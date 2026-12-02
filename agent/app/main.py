
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes.tasks import router as tasks_router
from app.api.routes.research import router as research_router
from app.core.config import get_settings
from app.graph.graph import build_graph
from app.graph.research.graph import build_research_graph
from app.services.database_service import create_database_resources


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Administra los recursos de PostgreSQL y LangGraph.
    """

    settings = get_settings()

    if not settings.DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL no está configurada."
        )

    pool, checkpointer = create_database_resources(
        settings.DATABASE_URL
    )

    app.state.db_pool = pool
    app.state.checkpointer = checkpointer
    app.state.graph = build_graph(
        checkpointer=checkpointer
    )
    app.state.research_graph = build_research_graph(
        checkpointer=checkpointer
    )

    try:
        yield

    finally:
        pool.close()


app = FastAPI(
    title="Data Agent - AI Service",
    description="Agent responsible for interpreting and executing data processing tasks",
    version="0.1.0",
    lifespan=lifespan
)

# Grafo en memoria para pruebas que no ejecutan el lifespan.
# En el servicio real, el lifespan lo reemplaza por el grafo persistente.
app.state.graph = build_graph()
app.state.research_graph = build_research_graph()

app.include_router(
    tasks_router,
    prefix="/tasks",
    tags=["Tasks"]
)


@app.get("/health")
def health_check():
    return {
        "service": "agent",
        "status": "healthy"
    }

app.include_router(
    research_router,
    prefix="/research",
    tags=["Research"]
)
