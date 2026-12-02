from uuid import uuid4

import pytest

from app.services.data_agent_adapter import FileContextError, file_record_to_context, files_to_context


def test_adapts_csv_inspection_to_one_logical_sheet():
    file_id = uuid4()
    record = {
        "id": file_id,
        "filename": "ventas_2026.csv",
        "extension": ".csv",
        "inspection": {
            "format": "csv", "rows": 12, "columns": 2,
            "column_names": ["producto", "precio"],
            "data_types": {"producto": "str", "precio": "float64"},
            "sample": [{"producto": "Libro", "precio": 1200.5}],
        },
    }
    assert file_record_to_context(record) == {
        "file_id": str(file_id), "filename": "ventas_2026.csv", "format": "csv",
        "sheets": [{
            "name": "ventas_2026", "rows": 12,
            "columns": [
                {"name": "producto", "data_type": "str", "nullable": None},
                {"name": "precio", "data_type": "float64", "nullable": None},
            ],
            "sample": [{"producto": "Libro", "precio": 1200.5}],
        }],
    }


def test_adapts_all_excel_sheets():
    record = {
        "id": uuid4(), "filename": "reporte.xlsx", "extension": ".xlsx",
        "inspection": {"format": "xlsx", "sheets": [
            {"name": "Enero", "rows": 4, "column_names": ["A", "B"], "sample": [{"A": 1, "B": 2}]},
            {"name": "Febrero", "rows": 3, "column_names": ["A"], "sample": []},
        ]},
    }
    result = file_record_to_context(record)
    assert result["format"] == "xlsx"
    assert [sheet["name"] for sheet in result["sheets"]] == ["Enero", "Febrero"]
    assert result["sheets"][0]["columns"] == [
        {"name": "A", "data_type": None, "nullable": None},
        {"name": "B", "data_type": None, "nullable": None},
    ]


def test_rejects_unsupported_extension():
    with pytest.raises(FileContextError, match="Formato de archivo no soportado"):
        file_record_to_context({"id": uuid4(), "filename": "datos.json", "extension": ".json", "inspection": {}})


def test_rejects_invalid_csv_inspection():
    with pytest.raises(FileContextError, match="column_names"):
        file_record_to_context({"id": uuid4(), "filename": "datos.csv", "extension": ".csv", "inspection": {}})


def test_converts_multiple_file_records():
    records = [{"id": uuid4(), "filename": "a.csv", "extension": ".csv", "inspection": {"rows": 1, "column_names": ["x"], "sample": []}}]
    assert len(files_to_context(records)) == 1
