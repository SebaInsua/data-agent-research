
from uuid import UUID

from fastapi import APIRouter, Request, Depends, status

from app.api.dependencies import get_current_user
from app.schemas.conversation import (
    CreateConversationRequest,
    ConversationResponse,
    ConversationDetailResponse,
    TrashedConversationResponse,
    UpdateConversationRequest,
)
from app.services.conversation_service import (
    archive_conversation_for_user,
    archive_trash_for_user,
    create_conversation_for_user,
    list_conversations,
    list_trashed_conversations,
    get_conversation_detail,
    restore_conversation_for_user,
    soft_delete_conversation_for_user,
    update_conversation_for_user,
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


@router.get("/trash", response_model=list[TrashedConversationResponse])
def get_trashed_conversations(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    return list_trashed_conversations(
        db_pool=request.app.state.db_pool,
        user_id=current_user["id"]
    )


@router.post("/trash/empty", status_code=status.HTTP_204_NO_CONTENT)
def empty_conversation_trash(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """Archiva (oculta) todas las conversaciones de la papelera; conserva los datos."""
    archive_trash_for_user(
        db_pool=request.app.state.db_pool,
        user_id=current_user["id"]
    )


@router.patch("/{conversation_id}", response_model=ConversationResponse)
def update_conversation(
    conversation_id: UUID,
    payload: UpdateConversationRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return update_conversation_for_user(
        db_pool=request.app.state.db_pool,
        conversation_id=conversation_id,
        user_id=current_user["id"],
        payload=payload,
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    soft_delete_conversation_for_user(
        db_pool=request.app.state.db_pool,
        conversation_id=conversation_id,
        user_id=current_user["id"],
    )


@router.post("/{conversation_id}/restore", response_model=ConversationResponse)
def restore_conversation(
    conversation_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return restore_conversation_for_user(
        db_pool=request.app.state.db_pool,
        conversation_id=conversation_id,
        user_id=current_user["id"],
    )


@router.delete("/{conversation_id}/permanent", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation_permanently(
    conversation_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Archiva (oculta) una conversación de la papelera; conserva los datos."""
    archive_conversation_for_user(
        db_pool=request.app.state.db_pool,
        conversation_id=conversation_id,
        user_id=current_user["id"],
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
