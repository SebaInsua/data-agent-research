
from typing import Any, Literal

from pydantic import BaseModel, Field


# DTOs de ingreso


class ColumnContext(BaseModel):
    name: str
    data_type: str | None = None
    nullable: bool | None = None


class SheetContext(BaseModel):
    name: str
    rows: int
    columns: list[ColumnContext]
    sample: list[dict[str, Any]] = Field(default_factory=list)


class FileContext(BaseModel):
    file_id: str
    filename: str
    format: Literal["csv", "xlsx"]
    sheets: list[SheetContext]


class TaskRequest(BaseModel):
    job_id: str
    thread_id: str
    instructions: str = Field(min_length=1)
    files: list[FileContext] = Field(min_length=1)

    expected_output_example: (
        str | list[dict[str, Any]] | dict[str, Any] | None
    ) = None


class InterventionResponseRequest(BaseModel):
    thread_id: str
    response: str = Field(min_length=1)


# DTOs de respuesta


class PlanOperation(BaseModel):
    operation: str
    file_id: str
    target: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    description: str


class TaskPlanResponse(BaseModel):
    job_id: str
    thread_id: str

    status: Literal[
        "plan_ready",
        "needs_clarification",
        "rejected"
    ]

    plan: list[PlanOperation] = Field(default_factory=list)
    expected_validations: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)

    intervention_id: str | None = None
    intervention_type: Literal["clarification"] | None = None
    intervention_status: Literal["pending", "resolved"] | None = None


class PlanGenerationResponse(BaseModel):
    plan: list[PlanOperation] = Field(default_factory=list)
    expected_validations: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
