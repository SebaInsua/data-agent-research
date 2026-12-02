from typing import Any, Annotated, TypedDict
import operator


class AgentState(TypedDict, total=False):
    job_id: str
    instructions: str
    files: list[dict[str, Any]]
    expected_output_example: (
        str | list[dict[str, Any]] | dict[str, Any] | None
    )

    # Datos generados por el LLM
    plan: list[dict[str, Any]]
    expected_validations: list[str]
    questions: list[str]
    issues: list[str]

    # Intervención humana
    intervention_id: str | None
    intervention_type: str | None
    intervention_status: str | None
    user_responses: Annotated[
        list[dict[str, Any]],
        operator.add
    ]

    # Datos determinados por Python
    status: str
    error: str | None
