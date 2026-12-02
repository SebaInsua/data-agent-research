from pathlib import Path
from typing import Any


class FileContextError(ValueError):
    """La inspección persistida no puede convertirse a FileContext."""


def _build_columns(column_names: list[str], data_types: dict[str, str] | None = None) -> list[dict[str, Any]]:
    data_types = data_types or {}
    return [
        {
            "name": str(column_name),
            "data_type": data_types.get(str(column_name)),
            "nullable": None,
        }
        for column_name in column_names
    ]


def file_record_to_context(file_record: dict[str, Any]) -> dict[str, Any]:
    """Adapta un registro persistido del Backend al FileContext de Data Agent."""
    filename = file_record.get("filename")
    extension = str(file_record.get("extension", "")).lower().lstrip(".")
    inspection = file_record.get("inspection")

    if not filename:
        raise FileContextError("El registro del archivo no contiene filename.")
    if extension not in {"csv", "xlsx"}:
        raise FileContextError(f"Formato de archivo no soportado: {extension or 'vacío'}.")
    if not isinstance(inspection, dict):
        raise FileContextError("La inspección del archivo no es válida.")

    if extension == "csv":
        column_names = inspection.get("column_names")
        if not isinstance(column_names, list):
            raise FileContextError("La inspección CSV no contiene column_names válidos.")

        sheets = [{
            # CSV no tiene hojas; usamos el nombre base del archivo como contexto lógico.
            "name": Path(filename).stem,
            "rows": int(inspection.get("rows", 0)),
            "columns": _build_columns(column_names, inspection.get("data_types")),
            "sample": inspection.get("sample") or [],
        }]
    else:
        inspected_sheets = inspection.get("sheets")
        if not isinstance(inspected_sheets, list):
            raise FileContextError("La inspección XLSX no contiene sheets válidas.")

        sheets = []
        for sheet in inspected_sheets:
            if not isinstance(sheet, dict) or not isinstance(sheet.get("column_names"), list):
                raise FileContextError("Una hoja XLSX tiene una estructura de inspección inválida.")
            sheets.append({
                "name": str(sheet.get("name") or ""),
                "rows": int(sheet.get("rows", 0)),
                "columns": _build_columns(sheet["column_names"]),
                "sample": sheet.get("sample") or [],
            })

    return {
        "file_id": str(file_record["id"]),
        "filename": filename,
        "format": extension,
        "sheets": sheets,
    }


def files_to_context(file_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [file_record_to_context(file_record) for file_record in file_records]
