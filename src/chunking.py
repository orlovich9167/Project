# src/chunking.py
"""Группировка страниц PDF в чанки для постраничной LLM-обработки."""

from dataclasses import dataclass

from pydantic import BaseModel, Field


@dataclass
class PageChunk:
    page_numbers: list[int]
    text: str


class DocumentSection(BaseModel):
    """Одна смысловая секция документа."""

    title: str = Field(description="Название секции")
    page_numbers: list[int] = Field(description="Номера страниц, на которых расположена секция")
    start_marker: str = Field(
        description="Первые слова секции в тексте документа — для определения точной границы начала секции на странице"
    )
    description: str = Field(description="Краткое описание содержимого секции (1 предложение)")


class DocumentSegmentation(BaseModel):
    """Результат LLM-сегментации документа."""

    summary: str = Field(description="Краткое описание документа (2-3 предложения): тип документа, продукция, область применения")
    sections: list[DocumentSection] = Field(description="Смысловые секции документа в порядке следования")


def format_page(page_num: int, page_text: str) -> str:
    """Форматирует страницу с заголовком. Единый формат для всех модулей."""
    return f"--- Страница {page_num} ---\n{page_text}"


def build_page_chunks(
    pages: dict[int, str],
    chunk_max_chars: int,
    page_subset: list[int] | None = None,
    max_pages_per_chunk: int | None = None,
) -> list[PageChunk]:
    """Группирует страницы в чанки, помещающиеся в chunk_max_chars.

    Пустые страницы пропускаются. Если одна страница > лимита,
    она идёт отдельным чанком без обрезки.

    Args:
        max_pages_per_chunk: Максимум страниц в одном чанке. Если задан,
            чанк разбивается при достижении этого лимита даже если
            chunk_max_chars не превышен.
    """
    target_pages = sorted(page_subset) if page_subset else sorted(pages.keys())

    non_empty = [
        (page_num, pages[page_num])
        for page_num in target_pages
        if page_num in pages and pages[page_num].strip()
    ]

    if not non_empty:
        return []

    chunks: list[PageChunk] = []
    current_numbers: list[int] = []
    current_parts: list[str] = []
    current_chars = 0

    for page_num, page_text in non_empty:
        formatted = format_page(page_num, page_text)
        separator_chars = len("\n\n") if current_parts else 0
        added_chars = separator_chars + len(formatted)

        chars_exceeded = current_parts and current_chars + added_chars > chunk_max_chars
        pages_exceeded = (
            max_pages_per_chunk is not None
            and current_parts
            and len(current_numbers) >= max_pages_per_chunk
        )

        if chars_exceeded or pages_exceeded:
            chunks.append(
                PageChunk(
                    page_numbers=current_numbers,
                    text="\n\n".join(current_parts),
                )
            )
            current_numbers = []
            current_parts = []
            current_chars = 0
            added_chars = len(formatted)

        current_numbers.append(page_num)
        current_parts.append(formatted)
        current_chars += added_chars

    if current_parts:
        chunks.append(
            PageChunk(
                page_numbers=current_numbers,
                text="\n\n".join(current_parts),
            )
        )

    return chunks


def build_semantic_chunks(
    pages: dict[int, str],
    segmentation: DocumentSegmentation,
    chunk_max_chars: int,
    min_section_chars: int = 100,
) -> list[PageChunk]:
    """Строит чанки из LLM-сегментации документа.

    Каждая секция становится чанком с преамбулой (суммари + описание секции).
    Если у секций общая страница — текст разрезается по start_marker.
    Большие секции разбиваются по страницам. Маленькие склеиваются с предыдущей.
    """
    preamble_prefix = f"[Документ: {segmentation.summary}]"

    raw_chunks: list[PageChunk] = []
    for section in segmentation.sections:
        section_preamble = f"{preamble_prefix}\n[Секция: {section.title} — {section.description}]"
        section_pages = _collect_section_pages(pages, section, segmentation.sections)

        if not section_pages:
            continue

        total_text = "\n\n".join(
            format_page(pn, text) for pn, text in section_pages
        )
        preamble_len = len(section_preamble) + 2  # "\n\n"

        if len(total_text) + preamble_len > chunk_max_chars and len(section_pages) > 1:
            for page_num, page_text in section_pages:
                chunk_text = f"{section_preamble}\n\n{format_page(page_num, page_text)}"
                raw_chunks.append(PageChunk(page_numbers=[page_num], text=chunk_text))
        else:
            page_nums = [pn for pn, _ in section_pages]
            chunk_text = f"{section_preamble}\n\n{total_text}"
            raw_chunks.append(PageChunk(page_numbers=page_nums, text=chunk_text))

    if not raw_chunks:
        return []

    merged: list[PageChunk] = [raw_chunks[0]]
    for chunk in raw_chunks[1:]:
        text_without_preamble = chunk.text.split("\n\n", 2)[-1] if "\n\n" in chunk.text else chunk.text
        if len(text_without_preamble) < min_section_chars:
            prev = merged[-1]
            merged[-1] = PageChunk(
                page_numbers=sorted(set(prev.page_numbers + chunk.page_numbers)),
                text=prev.text + "\n\n" + chunk.text,
            )
        else:
            merged.append(chunk)

    return merged


def _collect_section_pages(
    pages: dict[int, str],
    section: DocumentSection,
    all_sections: list[DocumentSection],
) -> list[tuple[int, str]]:
    """Собирает текст страниц для секции, разрезая общие страницы по start_marker."""
    result: list[tuple[int, str]] = []

    shared_pages: dict[int, list[DocumentSection]] = {}
    for page_num in section.page_numbers:
        sharing = [
            s for s in all_sections
            if s is not section and page_num in s.page_numbers
        ]
        if sharing:
            shared_pages[page_num] = sharing

    for page_num in sorted(section.page_numbers):
        if page_num not in pages:
            continue
        page_text = pages[page_num]
        if not page_text.strip():
            continue

        if page_num in shared_pages:
            page_text = _cut_page_by_marker(page_text, section, all_sections, page_num)

        result.append((page_num, page_text))

    return result


def _cut_page_by_marker(
    page_text: str,
    section: DocumentSection,
    all_sections: list[DocumentSection],
    page_num: int,
) -> str:
    """Вырезает часть страницы, принадлежащую секции, по start_marker."""
    my_pos = page_text.find(section.start_marker)

    other_positions: list[int] = []
    for other in all_sections:
        if other is section or page_num not in other.page_numbers:
            continue
        other_pos = page_text.find(other.start_marker)
        if other_pos >= 0:
            other_positions.append(other_pos)

    if my_pos < 0:
        return page_text

    end_pos = len(page_text)
    for pos in sorted(other_positions):
        if pos > my_pos:
            end_pos = pos
            break

    return page_text[my_pos:end_pos].strip()
