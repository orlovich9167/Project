"""Динамическая Pydantic-модель из JSON-атрибутов."""

import logging
from typing import Any, Literal, Optional
from pydantic import Field, create_model

logger = logging.getLogger(__name__)

_TRANSLIT = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "yo",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "j",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}


def slugify(text: str) -> str:
    result = []
    for char in text.lower():
        if char in _TRANSLIT:
            result.append(_TRANSLIT[char])
        elif char.isascii() and char.isalnum():
            result.append(char)
        else:
            result.append("_")
    return "_".join(part for part in "".join(result).split("_") if part)


def _build_field_groups(attrs: list[dict]) -> list[dict]:
    """Строит маппинг атрибутов на имена полей по type из JSON."""
    groups = []
    used_slugs: set[str] = set()
    for attr in attrs:
        slug = slugify(attr["name"])
        base_slug = slug
        counter = 2
        while slug in used_slugs:
            slug = f"{base_slug}_{counter}"
            counter += 1
        used_slugs.add(slug)
        attr_type = attr["type"]

        if attr_type == "range":
            field_names = [f"{slug}_min", f"{slug}_max", f"{slug}_unit"]
        elif attr_type == "number":
            field_names = [f"{slug}_values", f"{slug}_unit"]
        elif attr_type == "multiSelect":
            field_names = [f"{slug}_list"]
        else:  # select, text
            field_names = [slug]

        groups.append(
            {
                "name": attr["name"],
                "slug": slug,
                "type": attr_type,
                "field_names": field_names,
            }
        )
    return groups


_EXAMPLE_DISCLAIMER = "Извлекай дословно из документа, не ограничивайся примерами"


def _build_example_hint(attr: dict) -> str:
    """Строит краткую подсказку-пример из данных требования."""
    attr_type = attr.get("type", "")
    options = attr.get("options")
    value = attr.get("value")
    unit = attr.get("unit", "")

    if attr_type in ("select", "multiSelect") and options:
        sample = options[0] if len(options) == 1 else f"{options[0]}, {options[1]}"
        return f" Напр. {sample}. {_EXAMPLE_DISCLAIMER}."
    elif attr_type == "range":
        parts = []
        if attr.get("min") is not None:
            parts.append(str(attr["min"]))
        if attr.get("max") is not None:
            parts.append(str(attr["max"]))
        range_str = "..".join(parts)
        if unit:
            range_str = f"{range_str} {unit}"
        if range_str:
            return f" Напр. {range_str}. {_EXAMPLE_DISCLAIMER}."
    elif attr_type == "number":
        if value is not None:
            example = f"{value} {unit}".strip()
            return f" Напр. {example}. {_EXAMPLE_DISCLAIMER}."
        if attr.get("min") is not None:
            example = f"{attr['min']} {unit}".strip()
            return f" Напр. {example}. {_EXAMPLE_DISCLAIMER}."

    return ""


def build_extraction_model(attrs: list[dict]) -> type:
    """Строит динамическую Pydantic-модель из атрибутов по type."""
    field_groups = _build_field_groups(attrs)
    attrs_by_name = {attr["name"]: attr for attr in attrs}
    fields: dict[str, Any] = {}

    for group in field_groups:
        slug = group["slug"]
        name = group["name"]
        attr_type = group["type"]
        hint = _build_example_hint(attrs_by_name.get(name, {}))

        if attr_type == "range":
            fields[f"{slug}_min"] = (
                Optional[float],
                Field(None, description=f"Мин {name}.{hint}"),
            )
            fields[f"{slug}_max"] = (
                Optional[float],
                Field(None, description=f"Макс {name}.{hint}"),
            )
            fields[f"{slug}_unit"] = (
                Optional[str],
                Field(None, description=f"Единица {name}."),
            )
        elif attr_type == "number":
            fields[f"{slug}_values"] = (
                Optional[list[float]],
                Field(
                    None,
                    description=f"ВСЕ значения {name} из документа (включая таблицы). Список чисел.{hint}",
                ),
            )
            fields[f"{slug}_unit"] = (
                Optional[str],
                Field(None, description=f"Единица {name}."),
            )
        elif attr_type == "multiSelect":
            fields[f"{slug}_list"] = (
                Optional[list[str]],
                Field(None, description=f"Перечисление {name}.{hint}"),
            )
        else:  # select, text
            fields[slug] = (
                Optional[str],
                Field(None, description=f"{name}.{hint}"),
            )

    fields["source_evidence"] = (
        Optional[dict[str, dict[str, Any]]],
        Field(
            default=None,
            description=(
                "Для каждого извлечённого поля — объект с page (номер страницы) "
                "и quote (дословная цитата из документа, откуда взято значение). "
                'Пример: {"massa_values": {"page": 3, "quote": "Масса, кг, не более 9000"}}. '
                "Пропускай поля со значением null."
            ),
        ),
    )

    fields["extraction_confidence"] = (
        Literal["high", "medium", "low"],
        Field(
            description="Уверенность: high = все значения чётко указаны, medium = часть неясна, low = данные не найдены"
        ),
    )
    fields["uncertain_fields"] = (
        list[str],
        Field(default_factory=list, description="Поля с низкой уверенностью"),
    )
    return create_model("ExtractionModel", **fields)
