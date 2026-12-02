import zipfile

from pathlib import Path
from uuid import UUID, uuid4

import pandas as pd
from fastapi import UploadFile
from openpyxl import load_workbook


BACKEND_DIR = Path(__file__).resolve().parents[2]

UPLOAD_DIR = BACKEND_DIR / "storage" / "uploads"

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
CHUNK_SIZE = 1024 * 1024  # 1 MB

ALLOWED_EXTENSIONS = {".csv", ".xlsx"}


def _safe_filename(filename: str) -> str:
    """
    Obtiene un nombre de archivo seguro para mostrar.
    El nombre no se utiliza como ruta física.
    """
    filename = filename.replace("\\", "/")
    return Path(filename).name


def _serialize_value(value):
    """Convierte valores de Excel a tipos serializables en JSON."""

    if hasattr(value, "isoformat"):
        return value.isoformat()

    if isinstance(value, (str, int, float, bool)) or value is None:
        return value

    return str(value)


async def save_upload(
    upload_file: UploadFile,
    user_id: UUID
) -> dict:
    """
    Guarda un archivo en el directorio privado del usuario.

    El nombre físico se genera mediante UUID.
    """

    original_filename = upload_file.filename

    if not original_filename:
        raise ValueError("El archivo no tiene nombre.")

    safe_filename = _safe_filename(original_filename)
    extension = Path(safe_filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError(
            "Formato no permitido. Se admiten archivos CSV y XLSX."
        )

    if safe_filename in {"", ".", ".."}:
        raise ValueError("Nombre de archivo inválido.")

    file_id = uuid4()

    user_directory = UPLOAD_DIR / str(user_id)
    user_directory.mkdir(parents=True, exist_ok=True)

    file_path = user_directory / f"{file_id}{extension}"

    total_size = 0

    try:
        with file_path.open("wb") as destination:

            while chunk := await upload_file.read(CHUNK_SIZE):

                total_size += len(chunk)

                if total_size > MAX_FILE_SIZE:
                    raise ValueError(
                        "El archivo supera el límite permitido de 10 MB."
                    )

                destination.write(chunk)

        if total_size == 0:
            raise ValueError("El archivo está vacío.")

        return {
            "file_id": file_id,
            "filename": safe_filename,
            "extension": extension,
            "size": total_size,
            "path": file_path
        }

    except Exception:
        file_path.unlink(missing_ok=True)
        raise

    finally:
        await upload_file.close()


def inspect_csv(file_path: Path) -> dict:
    """Inspecciona un CSV sin cargar todo el dataset en memoria."""

    try:
        if file_path.stat().st_size == 0:
            raise ValueError("El CSV está vacío.")
        
        chunks = pd.read_csv(
            file_path,
            encoding="utf-8-sig",
            sep=None,
            engine="python",
            chunksize=10000
        )

        total_rows = 0
        columns = []
        sample = None
        dtypes = {}

        for chunk in chunks:

            if not columns:
                columns = [str(column) for column in chunk.columns]
                sample = chunk.head(5)
                dtypes = {
                    str(column): str(dtype)
                    for column, dtype in chunk.dtypes.items()
                }

            total_rows += len(chunk)

        if not columns:
            raise ValueError("El CSV no contiene encabezados.")

        sample_records = (
            sample.astype(object)
            .where(pd.notna(sample), None)
            .to_dict(orient="records")
        )

        return {
            "format": "csv",
            "rows": total_rows,
            "columns": len(columns),
            "column_names": columns,
            "data_types": dtypes,
            "sample": sample_records
        }

    except UnicodeDecodeError as exc:
        raise ValueError(
            "El CSV debe utilizar codificación UTF-8."
        ) from exc

    except pd.errors.EmptyDataError as exc:
        raise ValueError("El CSV está vacío.") from exc
    
    except pd.errors.ParserError as exc:
        raise ValueError(
            "El CSV tiene una estructura inválida o filas mal formadas."
        ) from exc


def inspect_excel(file_path: Path) -> dict:
    """Inspecciona las hojas de un XLSX en modo de solo lectura."""

    if not zipfile.is_zipfile(file_path):
        raise ValueError("El archivo XLSX no tiene una estructura válida.")

    workbook = None

    try:
        workbook = load_workbook(
            file_path,
            read_only=True,
            data_only=True
        )

        sheets = []

        for worksheet in workbook.worksheets:

            iterator = worksheet.iter_rows(values_only=True)

            headers = next(iterator, None)

            if headers is None:
                sheets.append({
                    "name": worksheet.title,
                    "rows": 0,
                    "columns": 0,
                    "column_names": [],
                    "sample": []
                })
                continue

            column_names = [
                str(value) if value is not None else f"column_{index + 1}"
                for index, value in enumerate(headers)
            ]

            total_rows = 0
            sample = []

            for row in iterator:

                if not any(value is not None for value in row):
                    continue

                total_rows += 1

                if len(sample) < 5:
                    sample.append({
                        column_names[index]: _serialize_value(value)
                        for index, value in enumerate(row[:len(column_names)])
                    })

            sheets.append({
                "name": worksheet.title,
                "rows": total_rows,
                "columns": len(column_names),
                "column_names": column_names,
                "sample": sample
            })

        return {
            "format": "xlsx",
            "sheets": sheets
        }

    except Exception as exc:
        if isinstance(exc, ValueError):
            raise

        raise ValueError(
            "No se pudo leer el archivo Excel."
        ) from exc

    finally:
        if workbook is not None:
            workbook.close()


def inspect_file(file_path: Path) -> dict:
    """Selecciona el inspector correspondiente al formato."""

    if not file_path.is_file():
        raise ValueError("No se encontró el archivo.")

    extension = file_path.suffix.lower()

    if extension == ".csv":
        return inspect_csv(file_path)

    if extension == ".xlsx":
        return inspect_excel(file_path)

    raise ValueError("Formato de archivo no soportado.")
