# src/tu/review.py
"""Review + corrections для извлечённых требований ТУ."""

import json
import logging
import re
from typing import Any

from src.chunking import PageChunk
from src.llm_service import LLMService
from src.tu.models import ReviewResult
from src.tu.dedup import (
    _normalize_attr_name,
    _build_idf,
    _are_duplicates,
    deduplicate_attributes,
)

logger = logging.getLogger(__name__)

REVIEW_PROMPT = """<task>
Ты — критик. Проверь извлечённые требования на ошибки.

ПРАВИЛА:
1. КОРРЕКТНОСТЬ type:
   - "не более X" → type: number, max=X (только max, без min)
   - "не менее X" → type: number, min=X (только min, без max)
   - Диапазон (два значения min-max) → type: range, min=X, max=Y
   - Ссылка на ГОСТ/стандарт → type: text, value="ГОСТ ..."
   - Перечисление марок стали, вариантов исполнения → type: select
   - Параметр "устанавливается в проекте/КД" → type: text (НЕ number/select, т.к. значение неизвестно)
   - Числовой параметр без конкретного значения → type: text (number требует конкретное число)
   - select с единственной опцией-ссылкой на ГОСТ → type: text

2. ПРОПУЩЕННЫЕ АТРИБУТЫ: Добавь ТОЛЬКО если:
   - Атрибут содержит конкретное техническое требование (число, стандарт, перечень)
   - Атрибута с таким же смыслом НЕТ в extracted_json (проверь внимательно!)
   - Все поля заполнимы: для number нужно конкретное число из текста, для select — реальные опции

   ОБЯЗАТЕЛЬНАЯ ПРОЦЕДУРА перед добавлением в missing_attributes:
   Для КАЖДОГО кандидата на добавление — найди в extracted_json все атрибуты, где совпадает хотя бы 2 слова из названия.
   Если нашёл похожий атрибут — это НЕ пропущенный, а возможный дубликат или уже покрытый параметр. НЕ добавляй его.
   Если атрибут с ТОЧНО ТАКИМ ЖЕ именем уже есть в extracted_json — это 100% дубликат, ЗАПРЕЩЕНО добавлять.

3. ЗАПРЕЩЕНО в missing_attributes:
   - Placeholder-значения: value: 0, value: 0.0, min: 0, max: 0
   - Выдуманные числа, не подтверждённые текстом
   - select с единственной опцией-ссылкой на ГОСТ (используй text + compliance)
   - Атрибуты, дублирующие уже существующие

4. ПРАВИЛА для corrections:
   - Поле field указывает КАКОЕ поле атрибута исправляется (value, min, max, unit, options)
   - ЗАПРЕЩЕНО менять type атрибута (field="type" недопустим) — тип определяется на этапе извлечения и не подлежит изменению на ревью
   - new_value ДОЛЖЕН быть дословной цитатой или точным числом из source_text. ЗАПРЕЩЕНО перефразировать, додумывать или комбинировать слова, которых нет в тексте. Если точная формулировка в тексте — "налив", то new_value="налив", а НЕ "устанавливается при наливе"
   - Если исправление требует значения, которого нет в source_text — НЕ создавай correction, оставь как есть
   - ЗАПРЕЩЕНО убирать квалификаторы ограничений ("не ниже", "не более", "не менее", "не хуже") из value. Формулировка "Не ниже стали 09Г2С" — это ТРЕБОВАНИЕ (ограничение снизу), а "Сталь 09Г2С" — конкретная характеристика. Если в разных местах документа параметр указан и как требование с квалификатором, и как конкретное значение — СОХРАНЯЙ формулировку с квалификатором, т.к. это более точное описание требования
   - ЗАПРЕЩЕНО устанавливать field="value" для number-атрибута, у которого value=null, а min или max уже заполнены. Комбинация max=X, value=null означает "не более X" — это КОРРЕКТНОЕ извлечение, НЕ ошибка. Аналогично min=X, value=null означает "не менее X". Установка value=X в таких случаях ИСКАЖАЕТ смысл ограничения.
   - Значение new_value должно быть ВАЛИДНЫМ для этого поля:
     * field="value" → строка или число
{validation_issues_text}
</task>

<extracted_json>
{extracted_json}
</extracted_json>

<source_text>
{source_text}
</source_text>

<output_format>
Верни ReviewResult строго по схеме. Если всё корректно — пустые списки corrections/missing_attributes/duplicates_merged и review_confidence="high".

ВАЖНО для missing_attributes — каждый атрибут ДОЛЖЕН проходить валидацию:
- text: value обязателен (не null). Если конкретное значение не указано в ТУ — используй описательную строку, например "устанавливается в проекте/КД"
- number: обязателен value, min или max (хотя бы одно). Также обязателен unit. Если значение определяется проектом — используй type=text вместо number
- select: options обязателен (минимум 2 опции для select). Если вариант один — используй type=text
- range: обязательны ОБА min и max, а также unit
</output_format>"""


_VALID_TYPES = {"select", "range", "number", "text"}

_FIELD_VALIDATORS: dict[str, set[str]] = {
    "type": _VALID_TYPES,
}

# Допустимые поля для correction по типу атрибута
_CORRECTABLE_FIELDS_BY_TYPE: dict[str, set[str]] = {
    "text": {"value", "unit"},
    "number": {"value", "min", "max", "unit"},
    "range": {"min", "max", "unit"},
    "select": {"options"},
}


def _full_chunks_text(chunks: list[PageChunk]) -> str:
    """Собирает полный текст всех чанков для review/verification."""
    return "\n\n".join(chunk.text for chunk in chunks)


def _is_duplicate_of_existing(
    candidate_name: str,
    existing_names_normalized: dict[str, str],
) -> str | None:
    """Проверяет, является ли candidate дубликатом существующего атрибута."""
    candidate_norm = _normalize_attr_name(candidate_name)

    # Exact match после нормализации
    if candidate_norm in existing_names_normalized:
        return existing_names_normalized[candidate_norm]

    # TF-IDF cosine по корпусу existing + candidate
    all_names = list(existing_names_normalized.keys()) + [candidate_norm]
    idf = _build_idf(all_names)

    candidate_stub = {"name": candidate_name, "type": "text"}
    for original in existing_names_normalized.values():
        existing_stub = {"name": original, "type": "text"}
        if _are_duplicates(
            candidate_stub, existing_stub, idf, corpus_size=len(all_names)
        ):
            return original

    return None


def _fix_single_option_selects(attributes: list[dict[str, Any]]) -> None:
    """Конвертирует select-атрибуты с единственной опцией в text.

    Select требует минимум 2 опции. Если опция одна — это фактически
    конкретное значение, а не выбор из вариантов.
    """
    for attr in attributes:
        if (
            attr.get("type") == "select"
            and isinstance(attr.get("options"), list)
            and len(attr["options"]) == 1
        ):
            single_option = attr["options"][0]
            logger.info(
                "Auto-converting single-option select '%s' to text (value='%s')",
                attr["name"],
                single_option,
            )
            attr["type"] = "text"
            attr["value"] = single_option
            attr["options"] = None


def _word_stems(text: str, prefix_len: int = 4) -> set[str]:
    """Извлекает fuzzy-стемы слов (первые prefix_len символов).

    Позволяет считать морфологические варианты одним словом:
    «стали» и «сталь» → «стал», «ниже» и «нижи» → «ниж»/«ниже».
    """
    words = re.findall(r"\w+", text.lower())
    return {w[:prefix_len] if len(w) >= prefix_len else w for w in words}


def _apply_corrections(
    attributes: list[dict[str, Any]],
    review: ReviewResult,
    all_attr_names: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Применяет corrections из ReviewResult к атрибутам.

    Args:
        all_attr_names: имена атрибутов из всех чанков (для глобальной фильтрации
            missing_attributes). Если None — фильтрация только по локальным.
    """
    attr_by_name = {a["name"]: a for a in attributes}

    for correction in review.corrections:
        if correction.field == "type":
            logger.warning(
                "Skipping type change correction for %s: %s → %s (type changes not allowed at review stage)",
                correction.attribute_name,
                correction.old_value,
                correction.new_value,
            )
            continue
        attr = attr_by_name.get(correction.attribute_name)
        if not attr or correction.field not in attr:
            continue
        # Проверяем совместимость field с type атрибута
        attr_type = attr.get("type", "")
        correctable = _CORRECTABLE_FIELDS_BY_TYPE.get(attr_type)
        if correctable and correction.field not in correctable:
            logger.warning(
                "Skipping correction for '%s': field '%s' not applicable to type '%s'",
                correction.attribute_name,
                correction.field,
                attr_type,
            )
            continue
        # Блокируем установку value для number-атрибутов с уже заполненным min/max:
        # max=X, value=null означает "не более X" — это корректно, не ошибка.
        if (
            correction.field == "value"
            and attr.get("type") == "number"
            and attr.get("value") is None
            and (attr.get("min") is not None or attr.get("max") is not None)
        ):
            logger.warning(
                "Skipping value correction for number attribute '%s': "
                "value=null with min=%s/max=%s is intentional (constraint, not exact value)",
                correction.attribute_name,
                attr.get("min"),
                attr.get("max"),
            )
            continue
        # Блокируем обнуление options у select — select без options невалиден
        if (
            correction.field == "options"
            and attr.get("type") == "select"
            and correction.new_value is None
        ):
            logger.warning(
                "Skipping null-options correction for select attribute '%s': "
                "select requires options list",
                correction.attribute_name,
            )
            continue
        # Блокируем субтрактивные corrections для value — те, что только удаляют
        # слова, не добавляя новой информации (удаление квалификаторов и т.п.)
        if (
            correction.field == "value"
            and isinstance(correction.old_value, str)
            and isinstance(correction.new_value, str)
            and len(correction.new_value) < len(correction.old_value)
            and not (_word_stems(correction.new_value) - _word_stems(correction.old_value))
        ):
            logger.warning(
                "Skipping subtractive correction for '%s': "
                "'%s' → '%s' (no new information, likely losing constraint qualifiers)",
                correction.attribute_name,
                correction.old_value,
                correction.new_value,
            )
            continue
        allowed = _FIELD_VALIDATORS.get(correction.field)
        if allowed and correction.new_value not in allowed:
            logger.warning(
                "Skipping invalid correction: %s.%s = %r (allowed: %s)",
                correction.attribute_name,
                correction.field,
                correction.new_value,
                allowed,
            )
            continue
        logger.info(
            "Correction: %s.%s: %s → %s (%s)",
            correction.attribute_name,
            correction.field,
            correction.old_value,
            correction.new_value,
            correction.reasoning,
        )
        attr[correction.field] = correction.new_value

    # Дедупликация
    for dup in review.duplicates_merged:
        if dup.duplicate_name in attr_by_name and dup.original_name in attr_by_name:
            del attr_by_name[dup.duplicate_name]
            logger.info(
                "Merged duplicate: %s → %s", dup.duplicate_name, dup.original_name
            )

    # Добавляем пропущенные (с фильтрацией дубликатов по всем чанкам)
    global_names = (all_attr_names or set()) | set(attr_by_name.keys())
    existing_normalized = {_normalize_attr_name(n): n for n in global_names}

    for missing in review.missing_attributes:
        duplicate_of = _is_duplicate_of_existing(
            missing.name,
            existing_normalized,
        )
        if duplicate_of:
            logger.warning(
                "Filtered duplicate missing_attribute: '%s' (duplicate of '%s')",
                missing.name,
                duplicate_of,
            )
            continue
        missing_dict = missing.model_dump()
        missing_dict["source_ref"] = f"п. {missing_dict.pop('source_section')}"
        missing_dict["quotes"] = [missing_dict.pop("quote")]
        attr_by_name[missing.name] = missing_dict
        existing_normalized[_normalize_attr_name(missing.name)] = missing.name
        logger.info("Added missing attribute: %s", missing.name)

    return list(attr_by_name.values())


def _review_chunk_group(
    service: LLMService,
    chunk_attrs: list[dict[str, Any]],
    chunk_text: str,
    chunk_idx: int,
    validation_issues: list[tuple[dict[str, Any], list[str]]] | None = None,
    all_attr_names: set[str] | None = None,
) -> tuple[list[dict[str, Any]], ReviewResult]:
    """Ревьюит группу атрибутов одного чанка."""
    issues_text = ""
    if validation_issues:
        chunk_attr_names = {a["name"] for a in chunk_attrs}
        relevant_issues = [
            (attr, issues)
            for attr, issues in validation_issues
            if attr["name"] in chunk_attr_names
        ]
        if relevant_issues:
            issues_lines = [
                f"- {attr['name']}: {', '.join(issues)}"
                for attr, issues in relevant_issues
            ]
            issues_text = "\n5. Исправь следующие проблемы валидации:\n" + "\n".join(
                issues_lines
            )

    review = service.structured(
        stage="tu_review",
        response_model=ReviewResult,
        messages=[
            {
                "role": "user",
                "content": REVIEW_PROMPT.format(
                    extracted_json=json.dumps(
                        chunk_attrs, ensure_ascii=False, indent=2
                    ),
                    source_text=chunk_text,
                    validation_issues_text=issues_text,
                ),
            }
        ],
    )
    logger.info(
        "Chunk %d review: %d corrections, %d missing, %d duplicates, confidence=%s",
        chunk_idx + 1,
        len(review.corrections),
        len(review.missing_attributes),
        len(review.duplicates_merged),
        review.review_confidence,
    )
    corrected = _apply_corrections(chunk_attrs, review, all_attr_names=all_attr_names)
    return corrected, review


def review_requirements(
    service: LLMService,
    attributes: list[dict[str, Any]],
    chunks: list[PageChunk],
    validation_issues: list[tuple[dict[str, Any], list[str]]] | None = None,
) -> list[dict[str, Any]]:
    """Review pass: LLM проверяет и корректирует извлечённые требования.

    Атрибуты группируются по чанку-источнику (``_chunk_indices[0]``) и
    каждая группа ревьюится с текстом только своего чанка.
    """
    service.start_span("review")
    try:
        # Группируем атрибуты по primary chunk index
        by_chunk: dict[int, list[dict[str, Any]]] = {}
        no_chunk: list[dict[str, Any]] = []
        for attr in attributes:
            chunk_indices = attr.get("_chunk_indices")
            if chunk_indices:
                primary = chunk_indices[0]
                by_chunk.setdefault(primary, []).append(attr)
            else:
                no_chunk.append(attr)

        # Все имена атрибутов — для глобальной фильтрации missing_attributes
        all_attr_names = {a["name"] for a in attributes}

        all_corrected: list[dict[str, Any]] = []
        total_corrections = 0
        total_missing = 0
        total_duplicates = 0

        # Per-chunk review
        for chunk_idx in sorted(by_chunk):
            chunk_attrs = by_chunk[chunk_idx]
            if chunk_idx < len(chunks):
                chunk_text = chunks[chunk_idx].text
            else:
                chunk_text = _full_chunks_text(chunks)

            corrected, review = _review_chunk_group(
                service, chunk_attrs, chunk_text, chunk_idx, validation_issues,
                all_attr_names=all_attr_names,
            )
            all_corrected.extend(corrected)
            total_corrections += len(review.corrections)
            total_missing += len(review.missing_attributes)
            total_duplicates += len(review.duplicates_merged)

        # Fallback: атрибуты без chunk info ревьюим с полным текстом
        if no_chunk:
            logger.info(
                "Reviewing %d attributes without chunk info against full text",
                len(no_chunk),
            )
            corrected, review = _review_chunk_group(
                service, no_chunk, _full_chunks_text(chunks), -1, validation_issues,
                all_attr_names=all_attr_names,
            )
            all_corrected.extend(corrected)
            total_corrections += len(review.corrections)
            total_missing += len(review.missing_attributes)
            total_duplicates += len(review.duplicates_merged)

        # Итоговая дедупликация по всем чанкам
        dedup_result = deduplicate_attributes(all_corrected)
        all_corrected = dedup_result.attributes

        service.end_span(
            output={
                "chunks_reviewed": len(by_chunk) + (1 if no_chunk else 0),
                "corrections": total_corrections,
                "missing_added": total_missing,
                "duplicates_merged": total_duplicates,
            }
        )
        return all_corrected
    except Exception as exc:
        logger.warning("Review failed: %s, using unreviewed attributes", exc)
        service.end_span(output={"error": str(exc)})
        return attributes
