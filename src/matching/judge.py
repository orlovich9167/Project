# src/matching/judge.py
"""LLM-judge для сопоставления при неоднозначных случаях."""

from typing import Literal
from pydantic import BaseModel, Field


class JudgeResult(BaseModel):
    reasoning: str = Field(
        description="Пошаговое рассуждение: 1) приведи оба значения к одной единице, 2) сравни, 3) сделай вывод"
    )
    score: float = Field(
        description="Степень совпадения значений: 0.0 = полное несовпадение, 0.5 = частичное, 1.0 = полное совпадение"
    )
    status: Literal["match", "partial", "mismatch"] = Field(
        description="match — значения совпадают, partial — частичное совпадение, mismatch — не совпадают"
    )


MATCH_RULES = {
    "select": "Требуемое — список допустимых вариантов. Достаточно, чтобы извлечённое совпало с ОДНИМ из них или СОДЕРЖАЛО один из вариантов (с учётом синонимов, словоформ и конвертации единиц). Например, 'неагрессивные к медным сплавам' содержит вариант 'Неагрессивная к медным сплавам' — это совпадение (1.0). Совпадает — 1.0, нет — 0.0.",
    "range": "Извлечённый диапазон должен полностью покрывать требуемый (min ≤ req_min И max ≥ req_max). Полное покрытие — 1.0, частичное пересечение — 0.5, нет пересечения — 0.0. При разных единицах — конвертируй.",
    "multiSelect": "Требуемое — список значений. 2+ совпадения — 1.0, ровно 1 совпадение — 0.5, ни одного — 0.0. Учитывай синонимы.",
    "text": "Требуемое содержится в извлечённом (подстрока) — 1.0. Извлечённое содержится в требуемом (частичное совпадение, например 'КМ' в 'КМ-22Р') — 0.5. Нет связи — 0.0. Учитывай синонимы.",
    "number": "Извлечённое — список значений из документа (разные варианты/типоразмеры). Достаточно, чтобы ХОТЯ БЫ ОДНО значение удовлетворяло требованию. Если задано точное значение — хотя бы одно извлечённое должно совпадать. Если задан min/max — хотя бы одно извлечённое должно быть в допустимом диапазоне. При разных единицах — конвертируй. Есть подходящее значение — 1.0, нет ни одного — 0.0.",
}

JUDGE_PROMPT = """Сравни значения атрибута продукции.

Атрибут: {attribute_name}
Тип: {attr_type}
Извлечённое: {extracted_value}
Требуемое: {required_value}
Контекст: {attribute_context}

Правило оценки для типа "{attr_type}": {match_rule}

ВАЖНО: Если требуемое значение не содержит конкретного параметра, а указывает, что он определяется внешним источником (проект, ТЗ, заказчик, согласование и т.п.) — это не требование. В этом случае ставь score=1.0 и status="match".

Сначала приведи значения к одной единице измерения, затем сравни и только после этого выставь score."""


def llm_judge(
    service,
    attribute_name,
    attr_type,
    extracted_value,
    required_value,
    attribute_context="",
):
    stage = "judge_numeric" if attr_type in ("number", "range") else "judge_semantic"
    result = service.structured(
        stage=stage,
        response_model=JudgeResult,
        messages=[
            {
                "role": "user",
                "content": JUDGE_PROMPT.format(
                    attribute_name=attribute_name,
                    attr_type=attr_type,
                    extracted_value=extracted_value,
                    required_value=required_value,
                    attribute_context=attribute_context,
                    match_rule=MATCH_RULES.get(
                        attr_type,
                        "Оцени степень совпадения: 1.0=полное, 0.5=частичное, 0.0=нет.",
                    ),
                ),
            }
        ],
    )
    return {
        "score": result.score,
        "status": result.status,
        "reasoning": result.reasoning,
        "level": 2,
    }
