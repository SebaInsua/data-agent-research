from pathlib import Path

import pytest

from app.services.file_service import (
    inspect_file,
    inspect_csv,
    inspect_excel,
)


FIXTURES_DIR = Path(__file__).parent / "fixtures"

CSV_FILE = FIXTURES_DIR / "clientes.csv"
XLSX_FILE = FIXTURES_DIR / "clientes.xlsx"


def test_inspect_csv():
    result = inspect_file(CSV_FILE)

    assert result["format"] == "csv"
    assert result["rows"] == 10
    assert result["columns"] == 6

    assert "nombre" in result["column_names"]
    assert "email" in result["column_names"]
    assert "ciudad" in result["column_names"]

    assert len(result["sample"]) == 5


def test_inspect_excel():
    result = inspect_file(XLSX_FILE)

    assert result["format"] == "xlsx"
    assert len(result["sheets"]) == 2

    clients_sheet = next(
        sheet
        for sheet in result["sheets"]
        if sheet["name"] == "Clientes"
    )

    sales_sheet = next(
        sheet
        for sheet in result["sheets"]
        if sheet["name"] == "Ventas"
    )

    assert clients_sheet["rows"] == 10
    assert clients_sheet["columns"] == 6

    assert sales_sheet["rows"] == 6
    assert sales_sheet["columns"] == 5

    assert len(clients_sheet["sample"]) == 5


def test_inspect_csv_returns_data_types():
    result = inspect_csv(CSV_FILE)

    assert "data_types" in result
    assert "nombre" in result["data_types"]
    assert "email" in result["data_types"]


def test_inspect_excel_returns_column_names():
    result = inspect_excel(XLSX_FILE)

    clients_sheet = next(
        sheet
        for sheet in result["sheets"]
        if sheet["name"] == "Clientes"
    )

    assert "nombre" in clients_sheet["column_names"]
    assert "email" in clients_sheet["column_names"]


def test_inspect_unsupported_format(tmp_path):
    file_path = tmp_path / "clientes.txt"
    file_path.write_text("contenido de prueba", encoding="utf-8")

    with pytest.raises(ValueError, match="Formato de archivo no soportado"):
        inspect_file(file_path)


def test_inspect_empty_csv(tmp_path):
    file_path = tmp_path / "empty.csv"
    file_path.write_text("", encoding="utf-8")

    with pytest.raises(ValueError):
        inspect_file(file_path)


def test_inspect_missing_file(tmp_path):
    file_path = tmp_path / "missing.csv"

    with pytest.raises(ValueError, match="No se encontró el archivo"):
        inspect_file(file_path)
