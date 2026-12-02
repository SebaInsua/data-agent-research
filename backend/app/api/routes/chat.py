
from app.api.dependencies import get_current_user
from fastapi import APIRouter, Request, Depends

from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat_service import send_message

router = APIRouter(
    prefix="/chat",
    tags=["Chat"]
    )


@router.post("", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    app_request: Request,
    current_user: dict = Depends(get_current_user)
    ):
    graph = app_request.app.state.graph
    db_pool = app_request.app.state.db_pool

    return send_message(
        request,
        graph,
        db_pool,
        user_id=current_user["id"]
    )
