# src/tu/orchestrator.py
"""Оркестрация парсинга ТУ: PDF → JSON."""

import json
import logging
import re
from pathlib import Path
from typing import Any

from src.llm_service import LLMService
from src.parsing import parse_pdf
from src.chunking import build_semantic_chunks
from src.tu.dedup import deduplicate_attributes, validate_merged
from src.tu.llm_dedup import llm_deduplicate_attributes
from src.tu.extraction import segment_document, extract_drafts
from src.tu.merge import merge_draft_results
from src.tu.review import review_requirements, _fix_single_option_selects
from src.tu.verification import verify_requirements
from src.tu.cache import _cache_key, _load_cache, _save_cache

logger = logging.getLogger(__name__)


_INTERNAL_FIELDS = {"_chunk_indices"}


def _strip_none_from_attributes(
    attributes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Убирает поля со значением None и внутренние поля из каждого атрибута."""
    return [
        {k: v for k, v in attr.items() if v is not None and k not in _INTERNAL_FIELDS}
        for attr in attributes
    ]


def _slugify_position(name: str) -> str:
    """Создаёт slug из названия позиции для имени файла."""
    slug = name.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s]+", "_", slug)
    return slug[:80]


def parse_tu_requirements(
    service: LLMService,
    pdf_path: Path,
    output_dir: Path,
    cache_dir: Path | None = None,
    chunk_max_chars: int = 50000,
    managed_trace: bool = False,
) -> Path | None:
    """Парсит PDF с ТУ и генерирует JSON-файл требований.

    В одном ТУ — один класс продукции.

    Returns:
        Путь к сгенерированному JSON-файлу или None если извлечение не удалось.
    """
    if cache_dir is None:
        cache_dir = Path("tu_cache")

    # Кеш
    model_names = {k: v.model for k, v in service.config.models.items()}
    cache_hash = _cache_key(pdf_path, model_names)
    cached = _load_cache(cache_dir, cache_hash)
    if cached is not None:
        logger.info("Cache hit for %s (hash=%s)", pdf_path.name, cache_hash)
        slug = _slugify_position(cached["positionName"])
        out_path = output_dir / f"{slug}.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(cached, f, ensure_ascii=False, indent=2)
        return out_path

    # Trace — создаём только если не управляется снаружи (CLI-режим)
    if not managed_trace:
        service.start_trace(f"tu_parsing: {pdf_path.name}", {"pdf": pdf_path.name})
    service.start_span("tu_parsing", input={"pdf": pdf_path.name})

    try:
        # 1. PDF Parsing
        service.start_span("ocr")
        parsed = parse_pdf(service, pdf_path)
        service.end_span(
            output={
                "pages": len(parsed["pages"]),
                "needs_ocr": len(parsed.get("needs_ocr_pages", [])),
            }
        )

        # 2. Семантическая сегментация + chunking
        segmentation = segment_document(service, parsed["pages"])
        chunks = build_semantic_chunks(
            parsed["pages"], segmentation, chunk_max_chars
        )

        # 3. Draft Extraction (Map)
        all_drafts = extract_drafts(service, chunks)
        if not all_drafts:
            logger.warning("No attributes extracted from %s", pdf_path.name)
            return None

        # 4. Merge + Validation (Reduce)
        service.start_span("merge")
        position_name, merged_attrs = merge_draft_results(all_drafts)
        validation = validate_merged(merged_attrs)
        all_attrs = validation.valid_attributes + [
            attr for attr, _ in validation.invalid_attributes
        ]

        # 4.1 Programmatic deduplication (before review)
        pre_dedup_count = len(all_attrs)
        dedup_result = deduplicate_attributes(all_attrs)
        all_attrs = dedup_result.attributes
        if len(all_attrs) < pre_dedup_count:
            logger.info(
                "Pre-review dedup: %d → %d attributes", pre_dedup_count, len(all_attrs)
            )

        # 4.2 LLM deduplication (catches semantic duplicates missed by heuristics)
        pre_llm_dedup_count = len(all_attrs)
        all_attrs = llm_deduplicate_attributes(service, all_attrs)
        if len(all_attrs) < pre_llm_dedup_count:
            logger.info(
                "LLM dedup: %d → %d attributes", pre_llm_dedup_count, len(all_attrs)
            )

        # 4.3 Select с единственной опцией → text (select требует минимум 2 опции)
        _fix_single_option_selects(all_attrs)

        service.end_span(
            output={
                "total_attributes": len(all_attrs),
                "valid": len(validation.valid_attributes),
                "invalid": len(validation.invalid_attributes),
                "programmatic_dedup": {
                    "before": pre_dedup_count,
                    "after": len(dedup_result.attributes),
                    "removed": pre_dedup_count - len(dedup_result.attributes),
                    "groups": dedup_result.merged_groups,
                },
            }
        )
        _save_cache(
            cache_dir,
            cache_hash,
            {
                "positionName": position_name,
                "attributeRequirements": all_attrs,
            },
            suffix="draft",
        )

        # 5. Review + Post-Review Validation
        reviewed_attrs = review_requirements(
            service,
            all_attrs,
            chunks,
            validation_issues=validation.invalid_attributes
            if validation.invalid_attributes
            else None,
        )

        # Если review сломал атрибуты — откатываем к pre-review версии
        post_review_validation = validate_merged(reviewed_attrs)
        if post_review_validation.invalid_attributes:
            logger.warning(
                "Post-review validation: %d invalid, falling back to pre-review",
                len(post_review_validation.invalid_attributes),
            )
            pre_review_by_name = {a["name"]: a for a in all_attrs}
            fallback_attrs = []
            for invalid_attr, issues in post_review_validation.invalid_attributes:
                logger.warning(
                    "  Invalid after review: '%s' (type=%s): %s",
                    invalid_attr.get("name"),
                    invalid_attr.get("type"),
                    "; ".join(issues),
                )
                pre_review = pre_review_by_name.get(invalid_attr["name"])
                fallback_attrs.append(pre_review if pre_review else invalid_attr)
            reviewed_attrs = post_review_validation.valid_attributes + fallback_attrs

        verification = verify_requirements(service, reviewed_attrs, chunks)
        if verification.is_valid:
            logger.info("Verification passed")
        else:
            critical_issues = [
                i for i in verification.issues if i.severity == "critical"
            ]
            if critical_issues:
                logger.warning(
                    "Verification: %d critical issues:", len(critical_issues)
                )
                for issue in critical_issues:
                    logger.warning(
                        "  [%s] %s (ref: %s)",
                        issue.affected_attribute or "?",
                        issue.description,
                        issue.source_ref,
                    )
            else:
                logger.info(
                    "Verification: %d warnings, no critical issues",
                    len(verification.issues),
                )

        # 6. Сохраняем JSON
        result = {
            "positionName": position_name,
            "attributeRequirements": _strip_none_from_attributes(reviewed_attrs),
        }

        slug = _slugify_position(position_name)
        out_path = output_dir / f"{slug}.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        logger.info("Saved: %s (%d attributes)", out_path, len(reviewed_attrs))

        # Сохраняем в кеш
        _save_cache(cache_dir, cache_hash, result)

        return out_path

    finally:
        service.end_span()
        if not managed_trace:
            service.end_trace()
            service.flush()
