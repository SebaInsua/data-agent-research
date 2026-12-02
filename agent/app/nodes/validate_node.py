
from pydantic import ValidationError

from app.graph.state import AgentState
from app.schemas.task import PlanOperation
from app.tools.operation_registry import OPERATION_REGISTRY

from uuid import uuid4

def validate_plan(state: AgentState) -> dict:
    """
    Valida el plan generado por el LLM y determina
    el estado final de la planificación.
    """

    plan = state.get("plan", [])
    questions = list(state.get("questions", []))
    issues = list(state.get("issues", []))

    expected_validations = state.get(
        "expected_validations", []
    )

    # Si el modelo no pudo construir un plan,
    # determinamos si necesita aclaraciones o debe rechazarse.
    if not plan:
        if questions:
            return {
                "status": "needs_clarification",
                "intervention_status": "pending",
                "plan": [],
                "expected_validations": expected_validations,
                "questions": questions,
                "issues": issues,
                "intervention_id": (
                    state.get("intervention_id") or str(uuid4())
                ),
                "intervention_type": "clarification",
                "intervention_status": "pending",
            }

        if not issues:
            issues.append(
                "El modelo no generó ninguna operación ni "
                "solicitó aclaraciones."
            )

        return {
            "status": "rejected",
            "plan": [],
            "expected_validations": expected_validations,
            "questions": [],
            "issues": issues
        }

    files_by_id = {
        file["file_id"]: file
        for file in state["files"]
    }

    validated_plan = []

    for index, raw_operation in enumerate(plan):

        # 1. Validar la estructura de la operación.
        try:
            operation = PlanOperation.model_validate(
                raw_operation
            )
        except ValidationError as exc:
            issues.append(
                f"Operación {index + 1}: estructura inválida. {exc}"
            )
            continue

        # 2. Verificar que la operación esté permitida.
        operation_definition = OPERATION_REGISTRY.get(
            operation.operation
        )

        if operation_definition is None:
            issues.append(
                f"Operación {index + 1}: "
                f"'{operation.operation}' no está permitida."
            )
            continue

        parameter_schema = operation_definition.parameters_schema

        if parameter_schema is None:
            issues.append(
                f"Operación {index + 1}: "
                f"'{operation.operation}' no está permitida."
            )
            continue

        # 3. Verificar que exista el archivo.
        file_context = files_by_id.get(operation.file_id)

        if file_context is None:
            issues.append(
                f"Operación {index + 1}: "
                f"el archivo '{operation.file_id}' no existe."
            )
            continue

        # 4. Verificar que exista la hoja.
        sheet = next(
            (
                sheet
                for sheet in file_context["sheets"]
                if sheet["name"] == operation.target
            ),
            None
        )

        if sheet is None:
            questions.append(
                f"La hoja '{operation.target}' no existe "
                f"en el archivo '{file_context['filename']}'. "
                f"¿Qué hoja querés utilizar?"
            )
            continue

        # 5. Validar los parámetros específicos.
        try:
            parameters = parameter_schema.model_validate(
                operation.parameters
            )
        except ValidationError as exc:
            issues.append(
                f"Operación {index + 1}: "
                f"parámetros inválidos. {exc}"
            )
            continue

        # 6. Verificar que las columnas existan.
        available_columns = {
            column["name"]
            for column in sheet["columns"]
        }

        missing_columns = (
            set(parameters.columns) - available_columns
        )

        if missing_columns:
            questions.append(
                f"Las siguientes columnas no existen en la hoja "
                f"'{operation.target}': "
                f"{', '.join(sorted(missing_columns))}. "
                f"Las columnas disponibles son: "
                f"{', '.join(sorted(available_columns))}. "
                f"¿Qué columna querés utilizar?"
            )
            continue

        # 7. Incorporar la operación validada.
        validated_plan.append(
            operation.model_copy(
                update={
                    "parameters": parameters.model_dump()
                }
            ).model_dump()
        )

    # Si hay errores reales, rechazamos el plan completo.
    if issues:
        return {
            "status": "rejected",
            "plan": [],
            "expected_validations": expected_validations,
            "questions": [],
            "issues": issues
        }

    # Si falta información, solicitamos aclaraciones.
    if questions:
        return {
            "status": "needs_clarification",
            "intervention_status": "pending",
            "plan": [],
            "expected_validations": expected_validations,
            "questions": questions,
            "issues": [],
            "intervention_id": (
                state.get("intervention_id") or str(uuid4())
            ),
            "intervention_type": "clarification",
            "intervention_status": "pending",
        }

    if not validated_plan:
        return {
            "status": "rejected",
            "plan": [],
            "expected_validations": expected_validations,
            "questions": [],
            "issues": [
                "El modelo no generó ninguna operación válida."
            ]
        }

    return {
        "status": "plan_ready",
        "intervention_status": (
            "resolved"
            if state.get("intervention_id")
            else state.get("intervention_status")
        ),
        "plan": validated_plan,
        "expected_validations": expected_validations,
        "questions": [],
        "issues": []
    }
