from uuid import UUID

from pydantic import BaseModel


class FileUploadResponse(BaseModel):
    file_id: UUID
    filename: str
    extension: str
    size: int
    inspection: dict