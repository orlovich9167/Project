# src/tu/llm_dedup.py
"""LLM-дедупликация атрибутов ТУ."""

import logging
from typing import Any

from src.llm_service import LLMService
from src.tu.models import DeduplicationResult

logger = logging.getLogger(__name__)

LLM_DEDUP_PROMPT = """<task>
Найди атрибуты, описывающие ОДИН И ТОТ ЖЕ параметр продукции, но извлечённые с разными формулировками.

МЕРЖИТЬ (это дубли):
- Одинаковый смысл, разная формулировка ("Материальное исполнение емкости" = "Материальное исполнение")
- Одна физическая величина в разных единицах ("Расчетное давление" в МПа и в кгс/см²)
- Один параметр из основного текста и из приложения

НЕ МЕРЖИТЬ (это разные параметры):
- Разные параметры из одной области (рабочее давление ≠ расчетное давление ≠ условное давление ≠ номинальное давление — это 4 разных параметра)
- Рабочий параметр ≠ метод контроля (габаритные размеры ≠ погрешность измерения размеров)
- Рабочий параметр ≠ классификационный код из приложения (расчетная температура стенки ≠ материальное исполнение по табл. А1.4)
- Атрибуты с разными ГОСТами (ГОСТ 28759.5 ≠ ГОСТ 33259)
- Разные виды фланцев, люков, лестниц, патрубков, линий и т.п. даже если похожи по названию
- Один и тот же параметр (Ду, БРС, количество затворов и т.п.) для РАЗНЫХ узлов/элементов — это РАЗНЫЕ атрибуты, НЕ дубли, даже если значения совпадают. Примеры: "Ду линии наполнения" ≠ "Ду патрубка циркуляции" ≠ "Ду патрубка выдачи"; "Линия наполнения - Ду" ≠ "Патрубок циркуляции - Ду"; "БРС линии наполнения" ≠ "БРС патрубка выдачи"; "Количество затворов линии наполнения" ≠ "Количество затворов патрубка циркуляции". Совпадение значений НЕ делает их дублями — это разные узлы с разными функциями
- Атрибуты с РАЗНЫМИ значениями — это разные параметры (Люк 800 мм ≠ Люк 200 мм)
- "Полный объём" ≠ "Рабочий объём" — разные параметры (полная ёмкость vs заполняемый объём)
- canonical_name и duplicate_names ДОЛЖНЫ точно совпадать с полем name из списка атрибутов. Не используй значения атрибутов вместо имён

КРИТЕРИЙ: если сомневаешься — НЕ мержи. Лучше оставить лишний атрибут, чем потерять данные.

Для каждой группы дублей укажи canonical_name (какой оставить) и duplicate_names (какие удалить).
</task>

<attributes>
{attributes_summary}
</attributes>

<output_format>
Верни DeduplicationResult. Если дублей нет — пустой список groups.
</output_format>"""


def _build_attributes_summary(attributes: list[dict[str, Any]]) -> str:
    """Краткое описание атрибутов для LLM-дедупликации."""
    lines = []
    for attr in attributes:
        parts = [f"name={attr['name']!r}", f"type={attr.get('type', '?')}"]
        if attr.get("unit"):
            parts.append(f"unit={attr['unit']}")
        if attr.get("value") is not None:
            val = str(attr["value"])[:80]
            parts.append(f"value={val!r}")
        if attr.get("options"):
            opts_preview = str(attr["options"][:3])[:100]
            parts.append(f"options={opts_preview}")
        if attr.get("min") is not None:
            parts.append(f"min={attr['min']}")
        if attr.get("max") is not None:
            parts.append(f"max={attr['max']}")
        if attr.get("source_ref"):
            parts.append(f"ref={attr['source_ref']}")
        lines.append(", ".join(parts))
    return "\n".join(lines)


def llm_deduplicate_attributes(
    service: LLMService,
    attributes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """LLM-дедупликация: находит семантические дубли, которые не ловят эвристики."""
    if len(attributes) <= 1:
        return list(attributes)

    service.start_span("llm_dedup")
    try:
        summary = _build_attributes_summary(attributes)
        result = service.structured(
            stage="tu_dedup",
            response_model=DeduplicationResult,
            messages=[
                {
                    "role": "user",
                    "content": LLM_DEDUP_PROMPT.format(
                        attributes_summary=summary,
                    ),
                }
            ],
        )

        if not result.groups:
            logger.info("LLM dedup: no duplicates found")
            service.end_span(output={"groups": 0, "removed": 0})
            return list(attributes)

        # Применяем результат
        attr_by_name = {a["name"]: a for a in attributes}
        removed = 0

        for group in result.groups:
            # Safety: canonical должен существовать
            if group.canonical_name not in attr_by_name:
                logger.warning(
                    "LLM dedup: canonical '%s' not found, skipping group",
                    group.canonical_name,
                )
                continue

            # Safety: группа слишком большая
            if len(group.duplicate_names) > 5:
                logger.warning(
                    "LLM dedup: group too large (%d), skipping: %s",
                    len(group.duplicate_names),
                    group.canonical_name,
                )
                continue

            canonical = attr_by_name[group.canonical_name]

            for dup_name in group.duplicate_names:
                dup = attr_by_name.get(dup_name)
                if not dup:
                    logger.warning(
                        "LLM dedup: duplicate '%s' not found, skipping", dup_name
                    )
                    continue

                # Мержим source_ref
                refs = set()
                for ref_str in [
                    canonical.get("source_ref", ""),
                    dup.get("source_ref", ""),
                ]:
                    for part in ref_str.split(", "):
                        stripped = part.strip()
                        if stripped:
                            refs.add(stripped)
                if refs:
                    canonical["source_ref"] = ", ".join(sorted(refs))

                # Мержим quotes
                merged_quotes = list(dict.fromkeys(
                    canonical.get("quotes", []) + dup.get("quotes", [])
                ))
                if merged_quotes:
                    canonical["quotes"] = merged_quotes

                # Мержим unit (fill if empty)
                if not canonical.get("unit") and dup.get("unit"):
                    canonical["unit"] = dup["unit"]

                del attr_by_name[dup_name]
                removed += 1
                logger.info(
                    "LLM dedup: removed '%s' → canonical '%s' (%s)",
                    dup_name,
                    group.canonical_name,
                    group.reasoning,
                )

        service.end_span(output={"groups": len(result.groups), "removed": removed})
        return list(attr_by_name.values())

    except Exception as exc:
        logger.warning("LLM dedup failed: %s, returning attributes unchanged", exc)
        service.end_span(output={"error": str(exc)})
        return list(attributes)
