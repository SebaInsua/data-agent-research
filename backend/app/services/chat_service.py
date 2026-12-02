
from uuid import UUID

from langchain_core.messages import HumanMessage
from psycopg_pool import ConnectionPool

from app.core.exceptions import ResourceNotFoundError
from app.schemas.chat import ChatRequest, ChatResponse

from app.repositories.conversation_repository import (
    create_conversation,
    get_conversation,
    save_message,
    conversation_exists,
)


def send_message(
    request: ChatRequest,
    graph,
    db_pool: ConnectionPool,
    user_id: UUID
) -> ChatResponse:

    conversation_id = request.thread_id

    conversation = get_conversation(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id
    )

    if conversation is None:

        # Si el UUID existe, pero pertenece a otro usuario,
        # no permitimos utilizarlo.
        if conversation_exists(
            pool=db_pool,
            conversation_id=conversation_id
        ):
            raise ResourceNotFoundError(
                "No se encontró la conversación."
            )

        # Si el UUID no existe, creamos una conversación nueva.
        create_conversation(
            pool=db_pool,
            conversation_id=conversation_id,
            user_id=user_id,
            title=request.message[:60]
        )

    user_message_saved = save_message(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id,
        role="user",
        content=request.message
    )

    if not user_message_saved:
        raise ResourceNotFoundError(
            "No se encontró la conversación."
        )

    config = {
        "recursion_limit": 25,
        "configurable": {
            "thread_id": str(conversation_id)
        }
    }

    initial_state = {
        "messages": [
            HumanMessage(content=request.message)
        ],
        "iteration": 0,
        "response": "",
        "history": []
    }

    result = graph.invoke(
        initial_state,
        config=config
    )

    assistant_response = result["response"]

    assistant_message_saved = save_message(
        pool=db_pool,
        conversation_id=conversation_id,
        user_id=user_id,
        role="assistant",
        content=assistant_response
    )

    if not assistant_message_saved:
        raise ResourceNotFoundError(
            "No se encontró la conversación."
        )

    return ChatResponse(
        message_received=request.message,
        thread_id=conversation_id,
        status="completed",
        response=assistant_response
    )
