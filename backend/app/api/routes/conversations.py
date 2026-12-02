
from uuid import UUID

from fastapi import APIRouter, Request, Depends

from app.api.dependencies import get_current_user
from app.schemas.conversation import (
    ConversationResponse,
    ConversationDetailResponse,
)
from app.services.conversation_service import (
    list_conversations,
    get_conversation_detail,
)


router = APIRouter(
    prefix="/conversations",
    tags=["Conversations"],
    dependencies=[Depends(get_current_user)]
)


@router.get("", response_model=list[ConversationResponse])
def get_all_conversations(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    db_pool = request.app.state.db_pool

    return list_conversations(
        db_pool=db_pool,
        user_id=current_user["id"]
    )


@router.get(
    "/{conversation_id}/messages",
    response_model=ConversationDetailResponse
)
def get_messages_by_conversation(
    conversation_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    db_pool = request.app.state.db_pool

    return get_conversation_detail(
        db_pool=db_pool,
        conversation_id=conversation_id,
        user_id=current_user["id"]
    )
