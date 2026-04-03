# src/report_generator.py
"""XLSX отчёт с цветовым кодированием."""

import json
import logging
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

logger = logging.getLogger(__name__)

FILL_GREEN = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
FILL_YELLOW = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
FILL_RED = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
FILL_GRAY = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")
FILL_GOLD = PatternFill(start_color="FFD700", end_color="FFD700", fill_type="solid")
FILL_SILVER = PatternFill(start_color="C0C0C0", end_color="C0C0C0", fill_type="solid")
FILL_BRONZE = PatternFill(start_color="CD7F32", end_color="CD7F32", fill_type="solid")
HEADER_FONT = Font(name="Arial", size=14, bold=True)
SUBHEADER_FONT = Font(name="Arial", size=11, italic=True)
TABLE_HEADER_FONT = Font(name="Arial", size=10, bold=True)
CELL_FONT = Font(name="Arial", size=10)
THIN_BORDER = Border(*(Side(style="thin"),) * 4)


def _score_to_fill(score, status):
    if status == "not_found":
        return FILL_GRAY
    if score >= 0.9:
        return FILL_GREEN
    if score >= 0.5:
        return FILL_YELLOW
    return FILL_RED


def _save_report_json(output_path, position_name, attributes, required_values, suppliers):
    """Сохраняет данные отчёта в JSON для веб-просмотра."""
    data = {
        "position_name": position_name,
        "attributes": [
            {
                "name": attr["name"],
                "type": attr.get("type", "text"),
                "required_value": required_values.get(attr["name"], ""),
            }
            for attr in attributes
        ],
        "suppliers": [
            {
                "name": supplier["name"],
                "pdf_file": supplier.get("pdf_file", ""),
                "is_analog": supplier.get("is_analog", False),
                "total_score": supplier["total_score"],
                "recommendation": supplier["recommendation"],
                "match_results": supplier["match_results"],
            }
            for supplier in suppliers
        ],
    }
    json_path = output_path.with_name("report_data.json")
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("JSON отчёт: %s", json_path)


def generate_report(output_path, position_name, attributes, required_values, suppliers):
    # Filter: keep only attributes where at least one supplier has extracted a value
    covered_attrs = set()
    for supplier in suppliers:
        for match in supplier["match_results"]:
            if match.get("status") != "not_found":
                covered_attrs.add(match["attribute"])
    attributes = [attr for attr in attributes if attr["name"] in covered_attrs]

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Сравнение поставщиков"

    sheet["A1"] = "СРАВНИТЕЛЬНЫЙ АНАЛИЗ ПРЕДЛОЖЕНИЙ ПОСТАВЩИКОВ"
    sheet["A1"].font = HEADER_FONT
    sheet["A2"] = f"Позиция: {position_name}"
    sheet["A2"].font = SUBHEADER_FONT

    header_row = 4
    supplier_headers = []
    for supplier in suppliers:
        name = supplier["name"]
        suffixes = []
        if supplier.get("is_analog"):
            suffixes.append("Аналог")

        header = f"{name}\n({', '.join(suffixes)})" if suffixes else name
        supplier_headers.append(header)

    column_headers = ["№", "Атрибут", "Требуемое значение"] + supplier_headers
    for col_index, header in enumerate(column_headers, 1):
        cell = sheet.cell(row=header_row, column=col_index, value=header)
        cell.font, cell.border, cell.alignment = (
            TABLE_HEADER_FONT,
            THIN_BORDER,
            Alignment(horizontal="center", vertical="center", wrap_text=True),
        )

    for attr_index, attr in enumerate(attributes):
        row = header_row + 1 + attr_index
        attr_name = attr["name"]
        sheet.cell(row=row, column=1, value=attr_index + 1).border = THIN_BORDER
        sheet.cell(row=row, column=2, value=attr_name).border = THIN_BORDER
        sheet.cell(
            row=row, column=3, value=required_values.get(attr_name, "")
        ).border = THIN_BORDER
        for supplier_index, supplier in enumerate(suppliers):

            match_result = next(
                (
                    match
                    for match in supplier["match_results"]
                    if match["attribute"] == attr_name
                ),
                None,
            )
            extracted_display = (
                str(match_result.get("extracted") or "—") if match_result else "—"
            )
            score = match_result.get("score", 0) if match_result else 0
            status = (
                match_result.get("status", "not_found") if match_result else "not_found"
            )
            cell = sheet.cell(
                row=row, column=4 + supplier_index, value=extracted_display
            )
            cell.font, cell.border, cell.fill = (
                CELL_FONT,
                THIN_BORDER,
                _score_to_fill(score, status),
            )

    score_row = header_row + 1 + len(attributes) + 1
    sheet.cell(
        row=score_row, column=2, value="ИТОГОВЫЙ БАЛЛ (%)"
    ).font = TABLE_HEADER_FONT
    sheet.cell(row=score_row, column=3, value="100%").font = TABLE_HEADER_FONT
    for supplier_index, supplier in enumerate(suppliers):
        cell = sheet.cell(
            row=score_row,
            column=4 + supplier_index,
            value=f"{supplier['total_score']}%",
        )
        cell.font, cell.border = TABLE_HEADER_FONT, THIN_BORDER

    rank_row = score_row + 1
    sheet.cell(
        row=rank_row, column=2, value="МЕСТО В РЕЙТИНГЕ"
    ).font = TABLE_HEADER_FONT
    ranked_suppliers = sorted(
        enumerate(suppliers), key=lambda entry: entry[1]["total_score"], reverse=True
    )
    for rank, (supplier_index, _) in enumerate(ranked_suppliers, 1):
        cell = sheet.cell(row=rank_row, column=4 + supplier_index, value=rank)
        cell.font, cell.border = TABLE_HEADER_FONT, THIN_BORDER
        if rank == 1:
            cell.fill = FILL_GOLD
        elif rank == 2:
            cell.fill = FILL_SILVER
        elif rank == 3:
            cell.fill = FILL_BRONZE

    recommendation_row = rank_row + 1
    sheet.cell(
        row=recommendation_row, column=2, value="РЕКОМЕНДАЦИЯ"
    ).font = TABLE_HEADER_FONT
    for supplier_index, supplier in enumerate(suppliers):
        cell = sheet.cell(
            row=recommendation_row,
            column=4 + supplier_index,
            value=supplier["recommendation"],
        )
        cell.font, cell.border = TABLE_HEADER_FONT, THIN_BORDER

    legend_row = recommendation_row + 3
    sheet.cell(row=legend_row, column=1, value="Легенда:").font = TABLE_HEADER_FONT
    for i, (fill, label) in enumerate(
        [
            (FILL_GREEN, "Точное совпадение"),
            (FILL_YELLOW, "Частичное"),
            (FILL_RED, "Не соответствует"),
            (FILL_GRAY, "Нерелевантный паспорт"),
        ]
    ):
        sheet.cell(row=legend_row + 1 + i, column=2).fill = fill
        sheet.cell(row=legend_row + 1 + i, column=3, value=label).font = CELL_FONT

    sheet.column_dimensions["A"].width = 5
    sheet.column_dimensions["B"].width = 35
    sheet.column_dimensions["C"].width = 25
    for i in range(len(suppliers)):
        sheet.column_dimensions[get_column_letter(4 + i)].width = 22

    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(str(output_path))
    logger.info("Отчёт: %s", output_path)

    _save_report_json(output_path, position_name, attributes, required_values, suppliers)
