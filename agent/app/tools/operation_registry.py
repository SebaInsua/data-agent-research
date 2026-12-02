
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Definicion de parametros de la clase
class RemoveDuplicatesParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    columns: list[str] = Field(
        min_length=1,
        description="Columnas utilizadas para identificar registros duplicados."
    )

    keep: Literal["first", "last"] = Field(
        default="first",
        description="Registro que se conserva: first o last."
    )


class OperationDefinition:
    def __init__(
        self,
        parameters_schema: type[BaseModel],
        description: str,
        usage: str
    ):
        self.parameters_schema = parameters_schema
        self.description = description
        self.usage = usage

    def to_tool(self, name: str) -> dict:
        parameters_schema = self.parameters_schema.model_json_schema()

        return {
            "type": "function",
            "function": {
                "name": name,
                "description": (
                    f"{self.description} {self.usage}"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_id": {
                            "type": "string",
                            "description": "Identificador del archivo que se procesará."
                        },
                        "target": {
                            "type": "string",
                            "description": "Nombre de la hoja que se procesará."
                        },
                        "parameters": {
                            "type": "object",
                            "properties": parameters_schema["properties"],
                            "required": parameters_schema.get("required", []),
                            "additionalProperties": False
                        }
                    },
                    "required": [
                        "file_id",
                        "target",
                        "parameters"
                    ],
                    "additionalProperties": False
                }
            }
        }


OPERATION_REGISTRY = {
    "remove_duplicates": OperationDefinition(
        parameters_schema=RemoveDuplicatesParameters,
        description=(
            "Elimina registros duplicados de una hoja "
            "utilizando una o varias columnas como criterio."
        ),
        usage=(
            "Utilizar cuando el usuario solicite eliminar "
            "registros repetidos. El parámetro columns indica "
            "las columnas que determinan si dos registros "
            "son duplicados. El parámetro keep indica qué "
            "registro conservar: first conserva la primera "
            "aparición y last conserva la última."
        )
    )
}


def get_allowed_operations() -> list[str]:
    return list(OPERATION_REGISTRY.keys())


def get_operation_catalog() -> str:
    catalog = []

    for name, definition in OPERATION_REGISTRY.items():
        catalog.append(
            f"""
            OPERACIÓN: {name}

            DESCRIPCIÓN:
            {definition.description}

            CUÁNDO UTILIZARLA:
            {definition.usage}

            PARÁMETROS:
            {definition.parameters_schema.model_json_schema()}
            """
        )

    return "\n".join(catalog)


def get_available_tools() -> list[dict]:
    return [
        definition.to_tool(name)
        for name, definition in OPERATION_REGISTRY.items()
    ]
