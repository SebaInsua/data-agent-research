from pathlib import Path
from langchain_core.tools import tool

from typing import Annotated
from pydantic import Field


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_FILE_SIZE = 1_000_000


@tool
def read_file(
    path: Annotated[
        str,
        Field(
            description="Ruta relativa del archivo.",
            min_length=1
        )
    ]
) -> str:
    """Lee el contenido de un archivo del proyecto."""
    try:
        target = (PROJECT_ROOT / path).resolve()

        target.relative_to(PROJECT_ROOT)

        if not target.is_file():
            return "Error: el archivo no existe o no es un archivo regular."

        if target.stat().st_size > MAX_FILE_SIZE:
            return "Error: el archivo supera el límite de 1 MB."

        content = target.read_text(encoding="utf-8")

        if not content.strip():
            return "El archivo existe, pero está vacío."

        return content

    except ValueError:
        return "Error: no está permitido acceder fuera del proyecto."

    except UnicodeDecodeError:
        return "Error: el archivo no tiene una codificación UTF-8 válida."

    except OSError as error:
        return f"Error al leer el archivo: {error}"