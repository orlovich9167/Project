# tests/test_report_generator.py
import tempfile
from pathlib import Path


def test_generate_report():
    from src.report_generator import generate_report

    suppliers = [
        {
            "name": "Поставщик1",
            "pdf_file": "p1.pdf",
            "is_analog": False,
            "match_results": [
                {
                    "attribute": "Тип",
                    "extracted": "Манометр",
                    "score": 1.0,
                    "status": "match",
                },
                {
                    "attribute": "Класс",
                    "extracted": "1.5",
                    "score": 1.0,
                    "status": "match",
                },
            ],
            "total_score": 100.0,
            "recommendation": "РЕКОМЕНДОВАН",
        },
        {
            "name": "Поставщик2",
            "pdf_file": "p2.pdf",
            "is_analog": True,
            "match_results": [
                {
                    "attribute": "Тип",
                    "extracted": "Напоромер",
                    "score": 0.3,
                    "status": "mismatch",
                },
                {
                    "attribute": "Класс",
                    "extracted": None,
                    "score": 0,
                    "status": "not_found",
                },
            ],
            "total_score": 0,
            "recommendation": "Не соответствует",
        },
    ]
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "test.xlsx"
        generate_report(
            output_path=p,
            position_name="Тест позиция",
            attributes=[{"name": "Тип"}, {"name": "Класс"}],
            required_values={"Тип": "Манометр", "Класс": "1.5"},
            suppliers=suppliers,
        )
        assert p.exists() and p.stat().st_size > 0
        import openpyxl

        ws = openpyxl.load_workbook(p).active
        assert ws["A1"].value == "СРАВНИТЕЛЬНЫЙ АНАЛИЗ ПРЕДЛОЖЕНИЙ ПОСТАВЩИКОВ"


def test_report_filters_not_found_attributes():
    from src.report_generator import generate_report

    suppliers = [
        {
            "name": "S1",
            "pdf_file": "s1.pdf",
            "is_analog": False,
            "match_results": [
                {
                    "attribute": "Тип",
                    "extracted": "Манометр",
                    "score": 1.0,
                    "status": "match",
                },
                {
                    "attribute": "Класс",
                    "extracted": None,
                    "score": 0,
                    "status": "not_found",
                },
                {
                    "attribute": "Масса",
                    "extracted": None,
                    "score": 0,
                    "status": "not_found",
                },
            ],
            "total_score": 33.3,
            "recommendation": "Не соответствует",
        },
    ]
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "test_filter.xlsx"
        generate_report(
            output_path=p,
            position_name="Тест",
            attributes=[{"name": "Тип"}, {"name": "Класс"}, {"name": "Масса"}],
            required_values={"Тип": "Манометр", "Класс": "1.5", "Масса": "≤ 1.0 кг"},
            suppliers=suppliers,
        )
        import openpyxl

        ws = openpyxl.load_workbook(p).active
        # Only "Тип" should be in the report (row 5 = first data row after header at row 4)
        assert ws.cell(row=5, column=2).value == "Тип"
        # Row 6 should NOT be "Класс" or "Масса" — they are filtered out
        row6_val = ws.cell(row=6, column=2).value
        assert row6_val != "Класс" and row6_val != "Масса"


def test_generate_report_creates_json(tmp_path):
    """generate_report должен создавать report_data.json рядом с XLSX."""
    import json
    from src.report_generator import generate_report

    output_path = tmp_path / "report.xlsx"
    attributes = [
        {"name": "Модель", "type": "select"},
        {"name": "Давление", "type": "range"},
    ]
    required_values = {"Модель": "ABC-123", "Давление": "0.1...0.5 МПа"}
    suppliers = [
        {
            "name": "supplier_a",
            "pdf_file": "supplier_a.pdf",
            "is_analog": False,
            "total_score": 85.0,
            "recommendation": "РЕКОМЕНДОВАН",
            "match_results": [
                {
                    "attribute": "Модель",
                    "extracted": "ABC-123",
                    "score": 1.0,
                    "status": "match",
                    "level": 1,
                    "reasoning": None,
                },
                {
                    "attribute": "Давление",
                    "extracted": "0.1...0.6 МПа",
                    "score": 0.5,
                    "status": "partial",
                    "level": 2,
                    "reasoning": "Верхний предел выше",
                },
            ],
        }
    ]

    generate_report(output_path, "Манометр", attributes, required_values, suppliers)

    json_path = output_path.with_name("report_data.json")
    assert json_path.exists()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["position_name"] == "Манометр"
    assert len(data["attributes"]) == 2
    assert data["attributes"][0]["name"] == "Модель"
    assert data["attributes"][0]["required_value"] == "ABC-123"
    assert len(data["suppliers"]) == 1
    assert data["suppliers"][0]["name"] == "supplier_a"
    assert data["suppliers"][0]["total_score"] == 85.0
    assert len(data["suppliers"][0]["match_results"]) == 2
