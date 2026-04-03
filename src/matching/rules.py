# src/matching/rules.py
"""Детерминированные правила сопоставления по типу атрибута."""

import logging

logger = logging.getLogger(__name__)


def normalize(text: str) -> str:
    text = text.strip().lower()
    text = text.replace("×", "x").replace("х", "x")  # кир. х → лат. x
    text = text.replace(",", ".").replace(" ", "").replace("-", "")
    return text


def _units_compatible(extracted_unit: str, required_unit: str) -> bool:
    if not extracted_unit and not required_unit:
        return True
    return normalize(extracted_unit) == normalize(required_unit)


def match_select(
    extracted: str,
    options: list[str],
    unit: str | None = None,
    extracted_unit: str | None = None,
) -> dict | None:
    if not extracted:
        return {"score": 0, "status": "not_found", "level": 1}
    if unit and not _units_compatible(extracted_unit or "", unit):
        return None
    extracted_norm = normalize(extracted)
    for option in options:
        if extracted_norm == normalize(option):
            return {"score": 1.0, "status": "match", "level": 1}
    return None


def match_range(
    extracted_min: float | None,
    extracted_max: float | None,
    extracted_unit: str | None,
    required_min: float,
    required_max: float,
    required_unit: str | None = None,
) -> dict | None:
    if extracted_min is None and extracted_max is None:
        return {"score": 0, "status": "not_found", "level": 1}
    if not _units_compatible(extracted_unit or "", required_unit or ""):
        return None
    try:
        ext_min = float(extracted_min) if extracted_min is not None else float("inf")
        ext_max = float(extracted_max) if extracted_max is not None else float("-inf")
        req_min, req_max = float(required_min), float(required_max)
    except (ValueError, TypeError):
        return None  # не числовые значения → эскалация в LLM judge
    if ext_min <= req_min and ext_max >= req_max:
        return {"score": 1.0, "status": "match", "level": 1}
    overlap_start = max(ext_min, req_min)
    overlap_end = min(ext_max, req_max)
    if overlap_start > overlap_end:
        return {"score": 0.0, "status": "mismatch", "level": 1}
    required_range = req_max - req_min
    score = (
        round((overlap_end - overlap_start) / required_range, 2)
        if required_range > 0
        else 0.0
    )
    return {"score": score, "status": "partial", "level": 1}


def match_multi_select(
    extracted_list: list[str],
    options: list[str],
) -> dict | None:
    if not extracted_list:
        return {"score": 0, "status": "not_found", "level": 1}
    matched_count = 0
    for option in options:
        option_norm = normalize(option)
        for extracted in extracted_list:
            if normalize(extracted) == option_norm:
                matched_count += 1
                break
    if matched_count >= 2:
        return {"score": 1.0, "status": "match", "level": 1}
    if matched_count == 1:
        return {"score": 0.5, "status": "partial", "level": 1}
    return None


def match_text_contains(
    extracted: str,
    required_value: str,
) -> dict | None:
    if not extracted:
        return {"score": 0, "status": "not_found", "level": 1}
    extracted_norm = normalize(extracted)
    required_norm = normalize(required_value)
    if required_norm in extracted_norm:
        return {"score": 1.0, "status": "match", "level": 1}
    if extracted_norm in required_norm:
        return {"score": 0.5, "status": "partial", "level": 1}
    return None


def match_number(
    extracted_values: list[float] | None,
    extracted_unit: str | None,
    value: float | None = None,
    min_val: float | None = None,
    max_val: float | None = None,
    unit: str | None = None,
) -> dict | None:
    if not extracted_values:
        return {"score": 0, "status": "not_found", "level": 1}
    if not _units_compatible(extracted_unit or "", unit or ""):
        return None
    if value is not None:
        try:
            target = float(value)
        except (ValueError, TypeError):
            return None  # не числовое значение → эскалация в LLM judge
        if any(abs(v - target) < 0.001 for v in extracted_values):
            return {"score": 1.0, "status": "match", "level": 1}
        return {"score": 0.0, "status": "mismatch", "level": 1}
    try:
        parsed_min = float(min_val) if min_val is not None else None
        parsed_max = float(max_val) if max_val is not None else None
    except (ValueError, TypeError):
        return None  # не числовые границы → эскалация в LLM judge
    if any(
        (parsed_min is None or v >= parsed_min)
        and (parsed_max is None or v <= parsed_max)
        for v in extracted_values
    ):
        return {"score": 1.0, "status": "match", "level": 1}
    return {"score": 0.0, "status": "mismatch", "level": 1}
