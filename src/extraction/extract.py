"""Chunk extraction + merge результатов."""

import logging
from typing import Any

from src.chunking import build_page_chunks
from src.confidence import ConfidenceLevel
from src.extraction.models import build_extraction_model, _build_field_groups
from src.extraction.verify import _verify_extraction, _validate_source_evidence

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """Ты — эксперт по извлечению характеристик продукции из документации любой предметной области.

Правила:
1. Извлекай значения ТОЛЬКО из документа ниже.
2. Таблицы — извлекай ВСЕ значения из соответствующего столбца/строки. Для числовых полей (_values) перечисли все числа из таблицы, не выбирай одно.
3. Единицы — точно как в документе.
4. Не найдено — null.
5. Низкая уверенность — uncertain_fields.
6. Для каждого извлечённого значения заполни source_evidence: укажи номер страницы и дословную цитату из документа, откуда взято значение.

Документ:
{document_text}"""


def _merge_primary_fallback(primary: dict, fallback: dict) -> dict:
    """Мержит primary и fallback: fallback заполняет только null/uncertain поля primary."""
    uncertain = set(primary.get("uncertain_fields", []))
    merged = dict(primary)

    for key, fallback_value in fallback.items():
        if key in ("extraction_confidence", "uncertain_fields", "source_evidence"):
            continue
        primary_value = primary.get(key)
        if primary_value is None and fallback_value is not None:
            merged[key] = fallback_value
        elif key in uncertain and fallback_value is not None:
            merged[key] = fallback_value

    # Пересчёт uncertain_fields: убираем поля, заполненные из fallback
    fallback_uncertain = set(fallback.get("uncertain_fields", []))
    remaining_uncertain = []
    for field in uncertain:
        if merged.get(field) is not None and field not in fallback_uncertain:
            continue
        remaining_uncertain.append(field)
    merged["uncertain_fields"] = remaining_uncertain

    # Confidence: берём лучший из двух
    primary_conf = ConfidenceLevel[primary.get("extraction_confidence", "low")]
    fallback_conf = ConfidenceLevel[fallback.get("extraction_confidence", "low")]
    merged["extraction_confidence"] = max(primary_conf, fallback_conf).name

    return merged


def _extract_from_chunk(
    service, extraction_model: type, chunk_text: str
) -> dict | None:
    """Каскадное извлечение из одного чанка (primary → fallback), без верификации."""
    prompt = EXTRACTION_PROMPT.format(document_text=chunk_text)

    try:
        result = service.structured(
            stage="extraction_primary",
            response_model=extraction_model,
            messages=[{"role": "user", "content": prompt}],
        )
        if ConfidenceLevel[result.extraction_confidence] < ConfidenceLevel.high:
            logger.info("Confidence=%s, fallback", result.extraction_confidence)
            result = service.structured(
                stage="extraction_fallback",
                response_model=extraction_model,
                messages=[{"role": "user", "content": prompt}],
            )
    except Exception as primary_error:
        logger.warning("Primary failed: %s", primary_error)
        try:
            result = service.structured(
                stage="extraction_fallback",
                response_model=extraction_model,
                messages=[{"role": "user", "content": prompt}],
            )
        except Exception as fallback_error:
            logger.error("Both failed: %s", fallback_error)
            return None

    return result.model_dump()


def _merge_extractions(partial_results: list[dict], attrs: list[dict]) -> dict:
    """Мержит результаты извлечения из нескольких чанков."""
    if len(partial_results) == 1:
        return partial_results[0]

    field_groups = _build_field_groups(attrs)
    merged: dict = {}

    for group in field_groups:
        best_source: dict | None = None
        best_confidence = 0

        for partial in partial_results:
            has_value = any(
                partial.get(field) is not None for field in group["field_names"]
            )
            if has_value:
                confidence = ConfidenceLevel[
                    partial.get("extraction_confidence", "low")
                ]
                if best_source is None or confidence > best_confidence:
                    best_source = partial
                    best_confidence = confidence

        for field in group["field_names"]:
            if field.endswith("_list") and group["type"] == "multiSelect":
                all_items: list[str] = []
                for partial in partial_results:
                    items = partial.get(field)
                    if items:
                        all_items.extend(items)
                merged[field] = list(dict.fromkeys(all_items)) if all_items else None
            elif field.endswith("_values") and group["type"] == "number":
                all_values: list[float] = []
                for partial in partial_results:
                    values = partial.get(field)
                    if values:
                        all_values.extend(values)
                merged[field] = sorted(set(all_values)) if all_values else None
            elif best_source is not None:
                merged[field] = best_source.get(field)
            else:
                merged[field] = None

    confidence_values = [
        ConfidenceLevel[partial.get("extraction_confidence", "low")]
        for partial in partial_results
    ]
    merged["extraction_confidence"] = (
        max(confidence_values).name if confidence_values else "low"
    )

    all_uncertain: set[str] = set()
    confident_fields: set[str] = set()
    for partial in partial_results:
        all_uncertain.update(partial.get("uncertain_fields", []))
    for group in field_groups:
        has_confident_value = any(
            merged.get(field) is not None for field in group["field_names"]
        )
        if has_confident_value:
            confident_fields.add(group["name"])
    merged["uncertain_fields"] = sorted(all_uncertain - confident_fields)

    # Мержим source_evidence из всех чанков
    merged_evidence: dict[str, Any] = {}
    for partial in partial_results:
        evidence = partial.get("source_evidence")
        if evidence:
            for field_name, info in evidence.items():
                if field_name not in merged_evidence and merged.get(field_name) is not None:
                    merged_evidence[field_name] = info
    merged["source_evidence"] = merged_evidence or None

    return merged


def extract_attributes_chunked(
    service,
    attrs: list[dict],
    pages: dict[int, str],
    chunk_max_chars: int,
) -> dict | None:
    chunks = build_page_chunks(pages, chunk_max_chars)
    if not chunks:
        return None

    extraction_model = build_extraction_model(attrs)

    service.start_span(
        "extraction_chunked",
        input={
            "chunks": len(chunks),
        },
    )

    from concurrent.futures import ThreadPoolExecutor, as_completed
    from src.llm_service import LLMService

    def _run_chunk(chunk):
        logger.info(
            "Extraction chunk: pages %s (%d chars)", chunk.page_numbers, len(chunk.text)
        )
        thread_service = LLMService(service.config)
        thread_service.current_trace = service.current_trace
        thread_service._span_stack = list(service._span_stack)
        return _extract_from_chunk(thread_service, extraction_model, chunk.text)

    partial_results: list[dict] = []
    with ThreadPoolExecutor(max_workers=min(len(chunks), 5)) as executor:
        futures = {executor.submit(_run_chunk, chunk): chunk for chunk in chunks}
        for future in as_completed(futures):
            extracted = future.result()
            if extracted is not None:
                partial_results.append(extracted)

    if not partial_results:
        service.end_span(output={"error": "all chunks failed"})
        return None

    merged = _merge_extractions(partial_results, attrs)

    verification_text = "\n\n".join(chunk.text for chunk in chunks)
    verified = _verify_extraction(service, extraction_model, verification_text, merged)

    source_evidence = verified.get("source_evidence")
    if source_evidence and pages:
        source_evidence = _validate_source_evidence(source_evidence, pages)
        verified["source_evidence"] = source_evidence

    source_evidence = verified.get("source_evidence")

    service.end_span(
        output={
            "confidence": verified.get("extraction_confidence", "low"),
            "chunks_processed": len(partial_results),
            "source_evidence": source_evidence,
        }
    )
    return verified
