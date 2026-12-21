from uuid import UUID
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class CreateFolderRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("name must not be blank")
        return normalized


class FolderResponse(BaseModel):
    id: UUID
    name: str
    created_at: datetime
    updated_at: datetime