from uuid import UUID
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class CreateConversationRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("title must not be blank")
        return normalized


class ConversationResponse(BaseModel):
    id: UUID
    title: str
    folder_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class TrashedConversationResponse(ConversationResponse):
    deleted_at: datetime


class UpdateConversationRequest(BaseModel):
    title: str | None = None
    folder_id: UUID | None = None

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("title must not be blank")
        return normalized


class MessageResponse(BaseModel):
    id: UUID
    conversation_id: UUID
    role: str
    content: str
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    conversation: ConversationResponse
    messages: list[MessageResponse]
