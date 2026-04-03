# src/tu/merge.py
"""Merge draft extraction results (AND-семантика)."""

from typing import Any

from src.tu.models import DraftAttribute, DraftExtractionResult
from src.tu.dedup import _normalize_attr_name


def merge_draft_results(
    drafts: list[tuple[int, DraftExtractionResult]],
) -> tuple[str, list[dict[str, Any]]]:
    """Мержит результаты из нескольких чанков. AND-семантика: берётся самое строгое.

    Каждый атрибут тегируется ``_chunk_indices`` — список 0-based индексов
    чанков, из которых он был извлечён.
    """
    if not drafts:
        return "", []

    position_name = drafts[0][1].position_name

    # Группировка по нормализованному имени (с сохранением chunk index)
    groups: dict[str, list[tuple[int, DraftAttribute]]] = {}
    for chunk_idx, draft in drafts:
        for attr in draft.attributes:
            key = _normalize_attr_name(attr.name)
            groups.setdefault(key, []).append((chunk_idx, attr))

    merged: list[dict[str, Any]] = []
    for key, items in groups.items():
        chunk_indices = [ci for ci, _ in items]
        attrs = [a for _, a in items]

        if len(attrs) == 1:
            attr_dict = attrs[0].model_dump()
            attr_dict["source_ref"] = f"п. {attr_dict.pop('source_section')}"
            attr_dict["_chunk_indices"] = chunk_indices
            attr_dict["quotes"] = [attr_dict.pop("quote")]
            merged.append(attr_dict)
            continue

        # Merge дубликатов (AND-семантика)
        base = attrs[0].model_dump()
        source_sections = [a.source_section for a in attrs]

        # Type field: majority vote
        type_counts: dict[str, int] = {}
        for a in attrs:
            type_counts[a.type] = type_counts.get(a.type, 0) + 1
        base["type"] = max(type_counts, key=lambda k: type_counts[k])

        # Числовые поля — самое строгое (AND-семантика)
        if base["type"] == "range":
            min_values = [a.min for a in attrs if a.min is not None]
            max_values = [a.max for a in attrs if a.max is not None]
            if min_values:
                base["min"] = max(min_values)
            if max_values:
                base["max"] = min(max_values)
        elif base["type"] == "number":
            min_values = [a.min for a in attrs if a.min is not None]
            max_values = [a.max for a in attrs if a.max is not None]
            if min_values:
                base["min"] = max(min_values)
            if max_values:
                base["max"] = min(max_values)
            all_values = [a.value for a in attrs if a.value is not None]
            if len(all_values) > 1:
                numeric_values = [
                    float(v) for v in all_values if isinstance(v, (int, float))
                ]
                if numeric_values:
                    base["min"] = min(numeric_values)
                    base["max"] = max(numeric_values)
                    base["value"] = None

        # Options — case-insensitive union (предпочитаем вариант с заглавной буквы)
        if base["type"] == "select":
            all_options = [a.options for a in attrs if a.options]
            if all_options:
                seen: dict[str, str] = {}
                for opts in all_options:
                    for opt in opts:
                        lower = opt.lower().strip()
                        if lower not in seen or (opt[0:1].isupper() and not seen[lower][0:1].isupper()):
                            seen[lower] = opt.strip()
                base["options"] = sorted(seen.values())

        # unit — первый непустой
        units = [a.unit for a in attrs if a.unit]
        if units:
            base["unit"] = units[0]

        # source_section → source_ref
        base.pop("source_section", None)
        base["source_ref"] = ", ".join(f"п. {s}" for s in source_sections)
        # quote → quotes (уникальные цитаты из всех дубликатов)
        quotes = list(dict.fromkeys(a.quote for a in attrs))
        base.pop("quote", None)
        base["quotes"] = quotes
        base["_chunk_indices"] = chunk_indices

        merged.append(base)

    return position_name, merged
