
from uuid import UUID

from fastapi import APIRouter, Request, Depends, status

from app.api.dependencies import get_current_user
from app.schemas.conversation import (
    CreateConversationRequest,
    ConversationResponse,
    ConversationDetailResponse,
)
from app.services.conversation_service import (
    create_conversation_for_user,
    list_conversations,
    get_conversation_detail,
)


router = APIRouter(
    prefix="/conversations",
    tags=["Conversations"],
    dependencies=[Depends(get_current_user)]
)


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: CreateConversationRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return create_conversation_for_user(
        db_pool=request.app.state.db_pool,
        user_id=current_user["id"],
        title=payload.title,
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
