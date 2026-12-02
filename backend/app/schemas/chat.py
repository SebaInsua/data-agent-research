
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    thread_id: UUID

    @field_validator("message")
    @classmethod
    def validate_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("El mensaje no puede estar vacío.")

        return value


class ChatResponse(BaseModel):
    message_received: str
    thread_id: UUID
    status: str
    response: str
