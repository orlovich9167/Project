# src/tu/verification.py
"""Self-verification для извлечённых требований ТУ."""

import json
import logging
from typing import Any

from src.chunking import PageChunk
from src.llm_service import LLMService
from src.tu.models import VerificationIssue, VerificationResult
from src.tu.review import _full_chunks_text

logger = logging.getLogger(__name__)

VERIFICATION_PROMPT = """<task>
Ты — верификатор. Проверь JSON по следующему чеклисту:

1. ПОЛНОТА: Для каждой секции исходного документа — есть ли соответствующие атрибуты в JSON?
   Считай только ТЕХНИЧЕСКИЕ ХАРАКТЕРИСТИКИ продукции (параметры, материалы, конструктивные требования, показатели надёжности).
   НЕ считай: маркировку, упаковку, комплектность документации, транспортировку, приёмку — если они не содержат числовых/технических параметров.

2. КОРРЕКТНОСТЬ ЗНАЧЕНИЙ: Для каждого атрибута в JSON — совпадает ли значение с исходным текстом?
   Проверь: числа, единицы измерения, опции, min/max.
   Если значение не подтверждается текстом — это critical issue.

3. ПРОТИВОРЕЧИЯ: Есть ли атрибуты, противоречащие друг другу или исходному тексту?
{previous_issues_section}
</task>

<final_json>
{final_json}
</final_json>

<source_text>
{source_text}
</source_text>

<output_format>
Верни VerificationResult. is_valid=true если всё корректно. severity="critical" для пропущенных обязательных технических требований и неверных значений, "warning" для мелких неточностей.
</output_format>"""


def _format_previous_issues(issues: list[VerificationIssue]) -> str:
    """Форматирует предыдущие issues для включения в verification prompt."""
    if not issues:
        return ""
    lines = []
    for issue in issues:
        attr = issue.affected_attribute or "?"
        lines.append(
            f"- [{issue.severity}] {attr}: {issue.description} (ref: {issue.source_ref})"
        )
    return (
        "\n\n4. ПРОВЕРКА ПРЕДЫДУЩИХ ЗАМЕЧАНИЙ: Ранее были найдены следующие проблемы:\n"
        + "\n".join(lines)
        + "\n   Сначала проверь, что каждое из этих critical замечаний было исправлено."
        " Только после этого ищи новые проблемы."
    )


def verify_requirements(
    service: LLMService,
    attributes: list[dict[str, Any]],
    chunks: list[PageChunk],
    previous_issues: list[VerificationIssue] | None = None,
) -> VerificationResult:
    """Self-verification: проверяет полноту и корректность JSON."""
    service.start_span("verification")
    try:
        source_text = _full_chunks_text(chunks)
        previous_issues_section = _format_previous_issues(previous_issues or [])
        result = service.structured(
            stage="tu_verification",
            response_model=VerificationResult,
            messages=[
                {
                    "role": "user",
                    "content": VERIFICATION_PROMPT.format(
                        final_json=json.dumps(attributes, ensure_ascii=False, indent=2),
                        source_text=source_text,
                        previous_issues_section=previous_issues_section,
                    ),
                }
            ],
        )
        service.end_span(
            output={
                "is_valid": result.is_valid,
                "issues_count": len(result.issues),
                "coverage": result.coverage_estimate,
            }
        )
        return result
    except Exception as exc:
        logger.warning("Verification failed: %s", exc)
        service.end_span(output={"error": str(exc)})
        return VerificationResult(is_valid=False, issues=[], coverage_estimate="low")
