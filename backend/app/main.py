from contextlib import asynccontextmanager, ExitStack

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import health, chat, conversations, auth, files, folders, jobs, research_jobs, executor_jobs
from app.core.config import get_settings
from app.services.data_agent_client import DataAgentClient
from app.core.database import (
    create_checkpointer,
    create_store,
    create_connection_pool
)
from app.agent.graph import build_graph

from app.api.exception_handlers import (
    officeflow_exception_handler,
    unexpected_exception_handler
)
from app.core.exceptions import OfficeFlowException
from app.repositories.conversation_repository import create_tables
from app.repositories.file_repository import create_files_table
from app.repositories.folder_repository import create_folders_table
from app.repositories.job_repository import create_jobs_table
from app.repositories.user_repository import create_users_table

@asynccontextmanager
async def lifespan(app: FastAPI):

    with ExitStack() as stack:

        # Inicialización de PostgreSQL
        checkpointer = stack.enter_context(create_checkpointer())
        checkpointer.setup()

        store = stack.enter_context(create_store())
        store.setup()

        # Pool de conexiones para operaciones propias de ResearchFlow
        db_pool = create_connection_pool()

        stack.callback(db_pool.close)
        db_pool.open(wait=True)
        create_users_table(db_pool)
        create_folders_table(db_pool)
        create_tables(db_pool)
        create_files_table(db_pool)
        create_jobs_table(db_pool)


        # Cliente HTTP persistente hacia el microservicio Data Agent
        settings = get_settings()
        service_token = (
            settings.DATA_AGENT_SERVICE_BEARER_TOKEN.get_secret_value()
            if settings.DATA_AGENT_SERVICE_BEARER_TOKEN
            else None
        )
        data_agent_client = DataAgentClient(
            settings.DATA_AGENT_URL,
            service_token=service_token,
        )
        stack.callback(data_agent_client.close)

        # Construcción del grafo
        graph = build_graph(
            checkpointer=checkpointer,
            store=store
        )

        # Recursos disponibles para toda la aplicación
        #Startup
        app.state.graph = graph
        app.state.db_pool = db_pool
        app.state.data_agent_client = data_agent_client

        yield

        # Shutdown
        app.state.graph = None
        app.state.db_pool = None
        app.state.data_agent_client = None


app = FastAPI(
    title="Data Agent",
    description="AI-powered data extraction and cleaning agent",
    version="0.1.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

app.add_exception_handler(
    OfficeFlowException,
    officeflow_exception_handler
)

app.add_exception_handler(
    Exception,
    unexpected_exception_handler
)

app.include_router(health.router)
app.include_router(chat.router)
app.include_router(conversations.router)
app.include_router(folders.router)
app.include_router(auth.router)
app.include_router(files.router)
app.include_router(jobs.router)
app.include_router(research_jobs.router)
app.include_router(executor_jobs.router)
