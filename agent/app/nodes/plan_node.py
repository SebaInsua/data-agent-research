
import json

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.exceptions import AgentException
from app.graph.state import AgentState
from app.prompts.planning_prompt import PLANNING_SYSTEM_PROMPT
from app.schemas.task import PlanGenerationResponse, PlanOperation
from app.services.llm_service import call_model
from app.tools.operation_registry import (
    OPERATION_REGISTRY,
    get_available_tools,
)


def plan_task(state: AgentState) -> dict:
    """
    Interpreta las instrucciones y genera un plan estructurado
    utilizando Tool Calling.
    """

    intervention_id = state.get("intervention_id")

    # Recuperamos únicamente las respuestas de la intervención activa.
    user_responses = [
        response
        for response in state.get("user_responses", [])
        if response.get("intervention_id") == intervention_id
    ] if intervention_id else []

    task_context = {
        "instructions": state["instructions"],
        "files": state["files"],
        "expected_output_example": state.get(
            "expected_output_example"
        ),
        "user_responses": user_responses
    }

    messages = [
        SystemMessage(content=PLANNING_SYSTEM_PROMPT),
        HumanMessage(
            content=json.dumps(task_context, ensure_ascii=False)
        )
    ]

    tools = get_available_tools()

    response = call_model(
        messages=messages,
        tools=tools
    )

    # Extraemos el mensaje y si solicitó o no una herramienta.
    message = response.get("message", {})

    tool_calls = message.get("tool_calls", [])

    # Caso 1: el modelo seleccionó una o varias herramientas.
    if tool_calls:
        plan = []
        issues = []

        for index, tool_call in enumerate(tool_calls):
            function = tool_call.get("function", {})
            operation_name = function.get("name")
            arguments = function.get("arguments", {})

            operation_definition = OPERATION_REGISTRY.get(
                operation_name
            )

            if operation_definition is None:
                issues.append(
                    f"La herramienta '{operation_name}' "
                    "no está registrada."
                )
                continue

            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError:
                    issues.append(
                        f"La herramienta '{operation_name}' "
                        "devolvió argumentos JSON inválidos."
                    )
                    continue

            if not isinstance(arguments, dict):
                issues.append(
                    f"Los argumentos de la herramienta "
                    f"'{operation_name}' no tienen un formato válido."
                )
                continue

            try:
                operation = PlanOperation(
                    operation=operation_name,
                    file_id=arguments["file_id"],
                    target=arguments["target"],
                    parameters=arguments["parameters"],
                    description=operation_definition.description
                )

                plan.append(operation.model_dump())

            except (KeyError, ValueError) as exc:
                issues.append(
                    f"La llamada {index + 1} a "
                    f"'{operation_name}' tiene argumentos inválidos: "
                    f"{exc}"
                )

        return {
            "plan": plan,
            "expected_validations": [],
            "questions": [],
            "issues": issues
        }

    # Caso 2: el modelo no seleccionó ninguna herramienta.
    content = message.get("content", "")

    if not content:
        raise AgentException(
            "El modelo no devolvió una herramienta ni una respuesta."
        )

    try:
        # Primero comprobamos si la respuesta es JSON.
        json.loads(content)

    except json.JSONDecodeError:
        # Si es texto normal, lo registramos como un problema.
        return {
            "plan": [],
            "expected_validations": [],
            "questions": [],
            "issues": [content.strip()]
        }

    try:
        validated_result = PlanGenerationResponse.model_validate_json(
            content
        )

    except Exception as exc:
        raise AgentException(
            "El modelo devolvió una respuesta JSON "
            "que no cumple con el esquema esperado."
        ) from exc

    return validated_result.model_dump()
