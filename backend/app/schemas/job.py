from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class CreateJobRequest(BaseModel):
    conversation_id: UUID
    instructions: str = Field(min_length=1)
    file_ids: list[UUID] = Field(min_length=1)
    expected_output_example: str | list[dict[str, Any]] | dict[str, Any] | None = None

    @field_validator("instructions")
    @classmethod
    def instructions_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Las instrucciones no pueden estar vacías.")
        return value


class RespondToInterventionRequest(BaseModel):
    response: str = Field(min_length=1)

    @field_validator("response")
    @classmethod
    def response_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("La respuesta no puede estar vacía.")
        return value


class JobResponse(BaseModel):
    job_id: UUID
    conversation_id: UUID
    thread_id: UUID
    status: Literal["processing", "needs_clarification", "plan_ready", "rejected"]
    plan: list[dict[str, Any]] = Field(default_factory=list)
    expected_validations: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    intervention_id: UUID | None = None
    intervention_type: str | None = None
    intervention_status: str | None = None
