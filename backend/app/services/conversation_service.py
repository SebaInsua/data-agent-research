
from uuid import UUID

from psycopg_pool import ConnectionPool

from app.repositories.conversation_repository import (
    get_conversations,
    get_conversation,
    get_messages,
)

from app.core.exceptions import ResourceNotFoundError

from app.schemas.conversation import (
    ConversationResponse,
    MessageResponse,
    ConversationDetailResponse,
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
