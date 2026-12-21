from uuid import UUID, uuid4

from psycopg_pool import ConnectionPool

from app.repositories.conversation_repository import (
    archive_conversation,
    archive_trash,
    create_conversation,
    get_conversation,
    get_conversation_any,
    get_conversations,
    get_messages,
    get_trashed_conversations,
    restore_conversation,
    soft_delete_conversation,
    update_conversation,
)
from app.repositories.folder_repository import get_folder

from app.core.exceptions import BusinessRuleError, ResourceNotFoundError

from app.schemas.conversation import (
    ConversationResponse,
    MessageResponse,
    ConversationDetailResponse,
    TrashedConversationResponse,
    UpdateConversationRequest,
)


def create_conversation_for_user(
    db_pool: ConnectionPool,
    user_id: UUID,
    title: str,
) -> dict:
    return create_conversation(
        pool=db_pool,
        conversation_id=uuid4(),
        user_id=user_id,
        title=title,
    )


def list_conversations(
    db_pool: ConnectionPool,
    user_id: UUID
) -> list[ConversationResponse]:

    conversations = get_conversations(
        pool=db_pool,
        user_id=user_id
    )

    return [
        ConversationResponse(**conversation)
        for conversation in conversations
    ]


def update_conversation_for_user(
    db_pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID,
    payload: UpdateConversationRequest,
) -> ConversationResponse:
    """Renombra y/o mueve una conversación. folder_id explícito null = sin carpeta."""
    fields: dict = {}

    if "title" in payload.model_fields_set:
        fields["title"] = payload.title

    if "folder_id" in payload.model_fields_set:
        if payload.folder_id is not None:
            folder = get_folder(db_pool, payload.folder_id, user_id)
            if folder is None:
                raise ResourceNotFoundError("No se encontró la carpeta indicada.")
        fields["folder_id"] = payload.folder_id

    if not fields:
        raise BusinessRuleError("La solicitud no incluye campos a actualizar.")

    updated = update_conversation(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id,
        fields=fields,
    )

    if updated is None:
        raise ResourceNotFoundError("No se encontró la conversación.")

    return ConversationResponse(**updated)


def soft_delete_conversation_for_user(
    db_pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID,
) -> None:
    if not soft_delete_conversation(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id,
    ):
        raise ResourceNotFoundError("No se encontró la conversación.")


def list_trashed_conversations(
    db_pool: ConnectionPool,
    user_id: UUID,
) -> list[TrashedConversationResponse]:
    conversations = get_trashed_conversations(pool=db_pool, user_id=user_id)
    return [
        TrashedConversationResponse(**conversation)
        for conversation in conversations
    ]


def restore_conversation_for_user(
    db_pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID,
) -> ConversationResponse:
    """Restaura una conversación de la papelera a su carpeta original."""
    conversation = get_conversation_any(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id,
    )
    if conversation is None:
        raise ResourceNotFoundError("No se encontró la conversación.")

    restored = restore_conversation(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id,
    )
    if restored is None:
        raise BusinessRuleError("La conversación no está en la papelera.")

    return ConversationResponse(**restored)


def archive_conversation_for_user(
    db_pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID,
) -> None:
    """Oculta una conversación de la papelera (archiva) conservando los datos."""
    if not archive_conversation(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id,
    ):
        raise ResourceNotFoundError("No se encontró la conversación en la papelera.")


def archive_trash_for_user(
    db_pool: ConnectionPool,
    user_id: UUID,
) -> int:
    """Archiva (oculta) todas las conversaciones de la papelera del usuario."""
    return archive_trash(pool=db_pool, user_id=user_id)


def get_conversation_detail(
    db_pool: ConnectionPool,
    conversation_id: UUID,
    user_id: UUID
) -> ConversationDetailResponse:

    conversation = get_conversation(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id
    )

    if conversation is None:
        raise ResourceNotFoundError(
            "No se encontró la conversación."
        )

    messages = get_messages(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id
    )

    return ConversationDetailResponse(
        conversation=ConversationResponse(**conversation),
        messages=[
            MessageResponse(**message)
            for message in messages
        ]
    )