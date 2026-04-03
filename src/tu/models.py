# src/tu/models.py
"""Pydantic-модели для парсинга ТУ."""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


# ── Pydantic-модели для extraction ──────────────────────────────────────────


class DraftAttribute(BaseModel):
    """Один атрибут-требование, извлечённый из чанка ТУ."""

    name: str = Field(description="Название атрибута, например 'Рабочее давление'")
    type: Literal["select", "range", "number", "text"] = Field(
        description="Тип атрибута"
    )
    options: list[str] | None = Field(default=None, description="Варианты для select")
    min: float | None = Field(default=None, description="Минимум для range/number")
    max: float | None = Field(default=None, description="Максимум для range/number")
    value: str | float | None = Field(
        default=None, description="Значение для text/number"
    )
    unit: str | None = Field(default=None, description="Единица измерения")
    quote: str = Field(
        description="Дословная цитата из текста документа, содержащая это требование (1-2 предложения). Копируй текст как есть, без пересказа."
    )
    source_section: str = Field(
        description="Номер пункта документа ('1.2.1', '1.3.2.4', 'А.1.1') или идентификатор таблицы ('Таблица 1'). Никогда не используй 'Страница N'."
    )

    @model_validator(mode="after")
    def validate_fields_for_type(self):
        match self.type:
            case "select":
                if not self.options:
                    raise ValueError(
                        f"select attribute '{self.name}' must have options"
                    )
            case "range":
                if self.min is None or self.max is None:
                    raise ValueError(
                        f"range attribute '{self.name}' must have min and max"
                    )
                if self.min >= self.max:
                    raise ValueError(f"range attribute '{self.name}' min must be < max")
                if not self.unit:
                    raise ValueError(f"range attribute '{self.name}' must have unit")
            case "number":
                if not self.unit:
                    raise ValueError(f"number attribute '{self.name}' must have unit")
            case "text":
                if not self.value:
                    raise ValueError(f"text attribute '{self.name}' must have value")
        return self


class DraftExtractionResult(BaseModel):
    """Результат извлечения из одного чанка."""

    position_name: str = Field(description="Название класса продукции")
    attributes: list[DraftAttribute] = Field(description="Извлечённые атрибуты")
    extraction_confidence: Literal["high", "medium", "low"] = Field(
        description="high — все требования чётко извлечены, medium — часть неясна, low — данные плохо читаемы"
    )


# ── Модели для Review ────────────────────────────────────────────────────────


class AttributeCorrection(BaseModel):
    attribute_name: str
    field: str
    old_value: str | float | list[str] | None
    new_value: str | float | list[str] | None
    reasoning: str


class DuplicateMerge(BaseModel):
    original_name: str
    duplicate_name: str
    reasoning: str


class ReviewResult(BaseModel):
    corrections: list[AttributeCorrection] = Field(default_factory=list)
    missing_attributes: list[DraftAttribute] = Field(default_factory=list)
    duplicates_merged: list[DuplicateMerge] = Field(default_factory=list)
    review_confidence: Literal["high", "medium", "low"] = "medium"


# ── Модели для LLM Dedup ──────────────────────────────────────────────────────


class DuplicateGroup(BaseModel):
    """Группа атрибутов-дубликатов, найденная LLM."""

    canonical_name: str = Field(description="Имя атрибута-победителя (оставить)")
    duplicate_names: list[str] = Field(description="Имена дублей (удалить)")
    reasoning: str = Field(description="Почему это дубли")


class DeduplicationResult(BaseModel):
    """Результат LLM-дедупликации."""

    groups: list[DuplicateGroup] = Field(
        default_factory=list,
        description="Группы дубликатов. Пустой список если дублей нет.",
    )


# ── Модели для Verification ─────────────────────────────────────────────────


class VerificationIssue(BaseModel):
    severity: Literal["critical", "warning"]
    description: str
    source_ref: str
    affected_attribute: str | None = None


class VerificationResult(BaseModel):
    is_valid: bool
    issues: list[VerificationIssue] = Field(default_factory=list)
    coverage_estimate: Literal["full", "partial", "low"] = "partial"


# ── Salvage validation ───────────────────────────────────────────────────────


@dataclass
class ValidationResult:
    valid_attributes: list[dict[str, Any]]
    invalid_attributes: list[tuple[dict[str, Any], list[str]]]
