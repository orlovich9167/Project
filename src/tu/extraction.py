# src/tu/extraction.py
"""Сегментация документа и draft extraction из чанков ТУ."""

import logging

from src.chunking import PageChunk, DocumentSegmentation, format_page
from src.llm_service import LLMService
from src.tu.models import DraftExtractionResult

logger = logging.getLogger(__name__)

SEGMENTATION_PROMPT = """Проанализируй структуру нормативного документа.

1. Напиши краткое описание документа (2-3 предложения): что за документ,
   какая продукция, область применения.

2. Разбей документ на смысловые секции. Каждая секция — это логически
   связанный блок: одна таблица, одно описание конструктивного элемента,
   один раздел требований и т.д.

   Если на одной странице несколько самостоятельных блоков (например,
   таблица технических характеристик И описание состава изделия) —
   это РАЗНЫЕ секции.

   Для каждой секции укажи:
   - Название секции (title)
   - Номера страниц (page_numbers)
   - Первые слова секции (start_marker) — дословная цитата из текста документа,
     по которой можно найти точное начало секции на странице
   - Краткое описание содержимого (description, 1 предложение)

Документ:
{document_text}"""


def segment_document(
    service: LLMService, pages: dict[int, str]
) -> DocumentSegmentation:
    """LLM-сегментация документа на смысловые секции."""
    full_text = "\n\n".join(
        format_page(page_num, text)
        for page_num, text in sorted(pages.items())
        if text.strip()
    )
    service.start_span("tu_segmentation", input={"text_len": len(full_text)})
    try:
        result = service.structured(
            stage="tu_segmentation",
            response_model=DocumentSegmentation,
            messages=[{"role": "user", "content": SEGMENTATION_PROMPT.format(document_text=full_text)}],
        )
        logger.info(
            "Segmentation: %d sections, summary='%s'",
            len(result.sections),
            result.summary[:80],
        )
        return result
    finally:
        service.end_span()


DRAFT_EXTRACTION_PROMPT = """<task>
Извлеки все атрибуты продукции, упомянутые в фрагменте нормативного документа:
технические характеристики, эксплуатационные параметры, конструктивные особенности,
материалы, сертификационные и нормативные данные, показатели надёжности —
всё, что описывает или характеризует продукцию.

Для каждого атрибута определи:

Тип атрибута (type):
- select: выбор из конечного списка вариантов. Пример: "Тип резьбы: M20, M24, M27" → select, options=["M20", "M24", "M27"]
- range: числовой диапазон с ОБОИМИ min И max. Пример: "от 0 до 60 градусов" → range, min=0, max=60
- number: числовое значение или одностороннее ограничение. Пример: "не менее 0.65 м" → number, min=0.65; "не более 0.25 м" → number, max=0.25; "диаметр 100 мм" → number, value=100
- text: текстовое значение, включая ссылки на стандарты. Пример: "в соответствии с ГОСТ 9617" → text, value="ГОСТ 9617"

ВАЖНО: Выбор type:
- "не менее X" → ВСЕГДА type=number (заполни только min), НЕ range
- "не более X" → ВСЕГДА type=number (заполни только max), НЕ range
- range требует ОБОИХ min и max

ВАЖНО — параметры без конкретного значения:
Если параметр ссылается на проект, КД или расчёт вместо конкретного числа — всё равно ИЗВЛЕКАЙ его как type=text.
Примеры:
- "определяется расчётом" → text, value="Определяется расчётом"
- "указывается в КД" → text, value="Указывается в КД"
- "в соответствии с ГОСТ 9617" → text, value="ГОСТ 9617"
НЕ пропускай такие атрибуты — они важны для полноты.

ВАЖНО — числа в контексте методик:
НЕ извлекай числа, которые описывают методику, а не характеристику продукции.
Пример: "мм/год" в контексте "скорости коррозии для расчёта срока службы" — это параметр расчёта, не атрибут продукции.
Но "не менее 450 мм" для диаметра люка — ЭТО атрибут продукции, извлекай как number.

НЕ извлекай — это НЕ атрибуты продукции:
- Перечни средств измерений и контрольного оборудования изготовителя (инструменты, приборы, их диапазоны и погрешности)
- Процедуры и методики контроля/испытаний как таковые (порядок действий, кто и как проводит)
- Организационные требования (квалификация персонала, порядок документирования, система менеджмента качества)
- Требования к содержимому сопроводительной документации (что включать в паспорт, руководство, инструкцию)
- Процедуры приёмки как процесс (виды испытаний, программа, порядок работы ОТК)
- Системы обозначений, структуры шифров, классификационные коды и номенклатурные схемы — они описывают КАК продукция обозначается, а не ЧТО она из себя представляет

Критерий: атрибут описывает САМУ ПРОДУКЦИЮ (что она из себя представляет, из чего сделана,
какие параметры имеет, при каких условиях работает)? Если нет — не извлекай.

Извлекай технические требования к продукции из каждой секции: конструктивные, производственные, к материалам, к покрытиям, к испытаниям продукции, к надёжности.
Пустой список attributes ТОЛЬКО если фрагмент не содержит технических требований к продукции (чистое оглавление, титульная страница, справочные таблицы оборудования).
</task>

<context>
Чанк {chunk_index}

{chunk_text}
</context>

<output_format>
Верни DraftExtractionResult строго по схеме. position_name — название класса продукции из документа.{position_name_hint}
</output_format>"""


def _extract_from_chunk(
    service: LLMService,
    chunk: PageChunk,
    chunk_index: int,
    position_name: str | None = None,
) -> DraftExtractionResult | None:
    """Извлекает атрибуты из одного чанка ТУ."""
    hint = (
        f"\nИспользуй position_name: \"{position_name}\""
        if position_name
        else ""
    )
    prompt = DRAFT_EXTRACTION_PROMPT.format(
        chunk_index=chunk_index,
        chunk_text=chunk.text,
        position_name_hint=hint,
    )
    logger.info(
        "Chunk %d: pages=%s, text_len=%d chars",
        chunk_index,
        chunk.page_numbers,
        len(chunk.text),
    )
    try:
        result = service.structured(
            stage="tu_draft_extraction",
            response_model=DraftExtractionResult,
            messages=[{"role": "user", "content": prompt}],
        )
        logger.info(
            "Chunk %d: extracted %d attributes, confidence=%s",
            chunk_index,
            len(result.attributes),
            result.extraction_confidence,
        )
        return result
    except Exception as exc:
        logger.warning(
            "Extraction failed for chunk %d (pages %s): %s [%s]",
            chunk_index,
            chunk.page_numbers,
            exc,
            type(exc).__name__,
        )
        return None


def extract_drafts(
    service: LLMService, chunks: list[PageChunk]
) -> list[tuple[int, DraftExtractionResult]]:
    """Map-фаза: извлекает атрибуты из каждого чанка.

    Первый чанк обрабатывается синхронно для определения position_name.
    Остальные — параллельно, с передачей position_name в промпт.

    Returns:
        Список пар (chunk_index_0based, draft) для маппинга атрибутов на чанки.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from src.llm_service import LLMService as _LLMService

    service.start_span("draft_extraction")
    drafts: list[tuple[int, DraftExtractionResult]] = []
    eligible = [
        (i, chunk)
        for i, chunk in enumerate(chunks)
        if len(chunk.text.strip()) >= 100
    ]

    if not eligible:
        service.end_span(output={"chunks_processed": 0, "drafts_with_attributes": 0})
        return drafts

    # Первый чанк — синхронно, чтобы получить position_name
    first_index, first_chunk = eligible[0]
    first_result = _extract_from_chunk(service, first_chunk, first_index + 1)
    position_name: str | None = None
    if first_result:
        position_name = first_result.position_name
        if first_result.attributes:
            drafts.append((first_index, first_result))

    remaining = eligible[1:]

    def _run(index: int, chunk: PageChunk) -> tuple[int, DraftExtractionResult | None]:
        thread_service = _LLMService(service.config)
        thread_service.current_trace = service.current_trace
        thread_service._span_stack = list(service._span_stack)
        return index, _extract_from_chunk(thread_service, chunk, index + 1, position_name)

    try:
        if remaining:
            with ThreadPoolExecutor(max_workers=min(len(remaining), 5)) as executor:
                futures = {
                    executor.submit(_run, idx, ch): idx for idx, ch in remaining
                }
                for future in as_completed(futures):
                    chunk_idx, result = future.result()
                    if result and result.attributes:
                        drafts.append((chunk_idx, result))
        return drafts
    finally:
        service.end_span(
            output={
                "chunks_processed": len(eligible),
                "drafts_with_attributes": len(drafts),
            }
        )
