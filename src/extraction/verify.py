"""Верификация извлечённых атрибутов и валидация source evidence."""

import json
import logging
import re
logger = logging.getLogger(__name__)

VERIFICATION_PROMPT = """Ты — верификатор извлечённых данных. Твоя задача — найти и исправить ТОЛЬКО фактические ошибки.

СТРОГИЕ ПРАВИЛА:
1. Исправляй ТОЛЬКО если значение противоречит документу (неверное число, неправильная единица, перепутаны строки таблицы).
2. НЕ добавляй данные в поля со значением null — если extraction не нашёл, значит данных нет.
3. НЕ вставляй комментарии, пояснения или аннотации в значения (никаких "см. ниже", "неоднозначно", скобок с пояснениями).
4. НЕ меняй формат значений — если было "IP40, IP54, IP65", не переделывай в "63 мм — IP40...".
5. НЕ дополняй значения информацией, которой не было в extraction — ты верификатор, не экстрактор.
6. extraction_confidence меняй ТОЛЬКО если нашёл фактическую ошибку: понижай при ошибках, повышай если всё верно.
7. Если ошибок нет — верни данные без изменений.

Документ:
{document_text}

Извлечено:
{extracted_json}

Верни данные, исправив только фактические ошибки. Если ошибок нет — верни как есть."""


def _verify_extraction(
    service, extraction_model: type, document_text: str, extracted: dict
) -> dict:
    """Верификация извлечённых данных по документу. При ошибке возвращает исходные данные."""
    try:
        verified = service.structured(
            stage="verification",
            response_model=extraction_model,
            messages=[
                {
                    "role": "user",
                    "content": VERIFICATION_PROMPT.format(
                        document_text=document_text,
                        extracted_json=json.dumps(
                            extracted, ensure_ascii=False, indent=2
                        ),
                    ),
                }
            ],
        )
        return verified.model_dump()
    except Exception as verification_error:
        logger.warning("Verification failed: %s", verification_error)
        return extracted


def _normalize_ws(text: str) -> str:
    """Нормализация пробельных символов: все whitespace → один пробел."""
    return re.sub(r"\s+", " ", text).strip()


def _validate_source_evidence(
    evidence: dict[str, dict], pages: dict[int, str]
) -> dict[str, dict]:
    """Валидация source_evidence: сверка цитат с текстом страниц.

    Для каждого поля в evidence проверяет, что quote действительно
    содержится на заявленной странице. Если нет — ищет по всем страницам.
    Добавляет поле verified: True/False к каждому entry.
    """
    validated = {}
    for field_name, info in evidence.items():
        entry = dict(info)
        quote = entry.get("quote", "")
        claimed_page = entry.get("page")

        if not quote:
            entry["verified"] = False
            validated[field_name] = entry
            continue

        normalized_quote = _normalize_ws(quote).lower()

        # Проверяем заявленную страницу
        found_page = None
        if claimed_page in pages:
            normalized_page = _normalize_ws(pages[claimed_page]).lower()
            if normalized_quote in normalized_page:
                found_page = claimed_page

        # Если не найден — ищем по всем страницам
        if found_page is None:
            for page_num, page_text in pages.items():
                if page_num == claimed_page:
                    continue
                normalized_page = _normalize_ws(page_text).lower()
                if normalized_quote in normalized_page:
                    found_page = page_num
                    break

        if found_page is not None:
            entry["page"] = found_page
            entry["verified"] = True
        else:
            entry["verified"] = False

        validated[field_name] = entry

    return validated
