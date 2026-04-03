# src/pipeline.py
"""Оркестрация pipeline: JSON + PDF → XLSX. Домен-агностичный."""

import json
import logging
from pathlib import Path

from src.extraction import extract_attributes_chunked, slugify
from src.config import Config
from src.llm_service import LLMService
from src.matching import (
    calculate_total_score,
    llm_judge,
    match_select,
    match_range,
    match_multi_select,
    match_text_contains,
    match_number,
)
from src.parsing import parse_pdf
from src.report_generator import generate_report
logger = logging.getLogger(__name__)

_EVIDENCE_SUFFIXES: dict[str, list[str]] = {
    "range": ["_min", "_max", "_unit"],
    "number": ["_values", "_unit"],
    "multiSelect": ["_list"],
}


def _find_evidence(source_evidence: dict, slug: str, attr_type: str) -> dict | None:
    """Найти evidence для атрибута по slug и типу.

    Для select/text ищет по base slug.
    Для range/number/multiSelect ищет по любому суффиксу группы.
    Возвращает первый найденный entry с page.
    """
    if not source_evidence:
        return None

    entry = source_evidence.get(slug)
    if entry and entry.get("page") is not None:
        return entry

    for suffix in _EVIDENCE_SUFFIXES.get(attr_type, []):
        entry = source_evidence.get(f"{slug}{suffix}")
        if entry and entry.get("page") is not None:
            return entry

    return None


def _format_required_value(attr):
    if "value" in attr:
        unit = attr.get("unit", "")
        return f"{attr['value']} {unit}".strip()
    if "options" in attr:
        return ", ".join(str(option) for option in attr["options"])
    unit = attr.get("unit", "")
    has_min, has_max = "min" in attr, "max" in attr
    if has_min and has_max:
        return f"{attr['min']}...{attr['max']} {unit}".strip()
    if has_min:
        return f"≥ {attr['min']} {unit}".strip()
    if has_max:
        return f"≤ {attr['max']} {unit}".strip()
    return ""


def _format_extracted_value(extracted, attr_name, attr_type):
    slug = slugify(attr_name)
    if attr_type == "range":
        min_val, max_val = extracted.get(f"{slug}_min"), extracted.get(f"{slug}_max")
        unit = extracted.get(f"{slug}_unit") or ""
        if min_val is not None and max_val is not None:
            return f"{min_val}...{max_val} {unit}".strip()
        return None
    if attr_type == "number":
        values = extracted.get(f"{slug}_values")
        unit = extracted.get(f"{slug}_unit") or ""
        if values:
            values_str = ", ".join(str(v) for v in values)
            return f"{values_str} {unit}".strip()
        return None
    if attr_type == "multiSelect":
        value_list = extracted.get(f"{slug}_list")
        if value_list:
            return ", ".join(value_list)
        return None
    # select, text
    value = extracted.get(slug)
    return str(value) if value else None


def _recalculate_scores(suppliers: list[dict]) -> None:
    """Пересчитывает итоговые баллы с учётом глобально найденных атрибутов.

    not_found атрибут учитывается как 0, если хотя бы у одного поставщика он найден.
    Если атрибут не найден ни у одного — он исключается из расчёта.
    """
    found_attrs: set[str] = set()
    for supplier in suppliers:
        for match in supplier["match_results"]:
            if match.get("status") != "not_found":
                found_attrs.add(match["attribute"])

    for supplier in suppliers:
        total = calculate_total_score(supplier["match_results"], found_attrs)
        supplier["total_score"] = total["total_score"]
        supplier["recommendation"] = total["recommendation"]


def _match_attribute(service, attr, extracted, source_evidence=None):
    attr_name = attr["name"]
    attr_type = attr["type"]
    slug = slugify(attr_name)

    match_result = None

    # Если извлечённое значение пустое — сразу not_found, без LLM judge
    extracted_display = _format_extracted_value(extracted, attr_name, attr_type)
    if not extracted_display:
        return {
            "score": 0,
            "status": "not_found",
            "level": 1,
            "attribute": attr_name,
            "extracted": None,
        }

    if attr_type == "select":
        extracted_value = extracted.get(slug, "")
        match_result = match_select(
            extracted_value,
            attr["options"],
            unit=attr.get("unit"),
            extracted_unit=extracted.get(f"{slug}_unit") if attr.get("unit") else None,
        )
    elif attr_type == "range":
        match_result = match_range(
            extracted.get(f"{slug}_min"),
            extracted.get(f"{slug}_max"),
            extracted.get(f"{slug}_unit"),
            attr["min"],
            attr["max"],
            attr.get("unit"),
        )
    elif attr_type == "multiSelect":
        extracted_list = extracted.get(f"{slug}_list") or []
        match_result = match_multi_select(extracted_list, attr["options"])
    elif attr_type == "text":
        extracted_value = extracted.get(slug, "")
        match_result = match_text_contains(extracted_value, attr["value"])
    elif attr_type == "number":
        match_result = match_number(
            extracted.get(f"{slug}_values"),
            extracted.get(f"{slug}_unit"),
            value=attr.get("value"),
            min_val=attr.get("min"),
            max_val=attr.get("max"),
            unit=attr.get("unit"),
        )

    # Эскалация в LLM judge: правила не смогли определить (None) или дали mismatch (score=0)
    if match_result is None or (
        match_result.get("score", 0) == 0 and match_result.get("status") == "mismatch"
    ):
        match_result = llm_judge(
            service,
            attr_name,
            attr_type,
            extracted_display or "N/A",
            _format_required_value(attr),
        )

    match_result["attribute"] = attr_name
    match_result["extracted"] = extracted_display

    evidence = _find_evidence(source_evidence or {}, slug, attr_type)
    if evidence:
        match_result["page"] = evidence.get("page")
        match_result["quote"] = evidence.get("quote")

    return match_result


def run_pipeline(
    config: Config,
    requirements_dir: Path,
    passports_dir: Path,
    output_dir: Path,
    position_name: str | None = None,
):
    service = LLMService(config)

    if position_name:
        single_requirement = requirements_dir / f"{position_name}.json"
        if not single_requirement.exists():
            logger.error("Файл не найден: %s", single_requirement)
            return
        requirement_files = [single_requirement]
    else:
        requirement_files = sorted(requirements_dir.glob("*.json"))
    pdf_files = sorted(passports_dir.glob("*.pdf"))

    if not requirement_files:
        logger.error("Нет JSON в %s", requirements_dir)
        return
    if not pdf_files:
        logger.error("Нет PDF в %s", passports_dir)
        return

    logger.info("%d позиций, %d паспортов", len(requirement_files), len(pdf_files))

    for requirement_file in requirement_files:
        with open(requirement_file, encoding="utf-8") as json_file:
            schema = json.load(json_file)
        position = schema["positionName"]
        logger.info("=" * 60)
        logger.info("Позиция: %s", position[:80])

        service.start_trace(
            f"position: {position[:50]}",
            {"file": requirement_file.name, "pdfs": len(pdf_files)},
        )
        try:
            suppliers = []
            for pdf_file in pdf_files:
                logger.info("PDF: %s", pdf_file.name)
                service.start_span("passport", input={"pdf": pdf_file.name})

                parsed = parse_pdf(service, pdf_file)

                extracted = extract_attributes_chunked(
                    service,
                    schema["attributeRequirements"],
                    parsed["pages"],
                    config.pipeline.chunk_max_chars,
                )
                if not extracted:
                    service.end_span(output={"failed": True})
                    continue

                source_evidence = extracted.get("source_evidence")
                service.start_span("matching")
                try:
                    match_results = [
                        _match_attribute(service, attr, extracted, source_evidence)
                        for attr in schema["attributeRequirements"]
                    ]
                finally:
                    service.end_span()

                supplier_name = pdf_file.stem
                suppliers.append(
                    {
                        "name": supplier_name,
                        "pdf_file": pdf_file.name,
                        "match_results": match_results,
                    }
                )
                service.end_span()

            if suppliers:
                _recalculate_scores(suppliers)

                required_display_values = {
                    attr["name"]: _format_required_value(attr)
                    for attr in schema["attributeRequirements"]
                }
                output_path = output_dir / f"comparison_{requirement_file.stem}.xlsx"
                service.start_span("report_generation")
                generate_report(
                    output_path,
                    position,
                    schema["attributeRequirements"],
                    required_display_values,
                    suppliers,
                )
                service.end_span(output={"file": str(output_path)})
                logger.info("Отчёт: %s", output_path)
            else:
                logger.warning("Нет релевантных поставщиков для %s", position[:50])
        finally:
            service.end_trace()
            service.flush()
