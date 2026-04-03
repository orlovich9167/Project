# src/parsing/text.py
"""PyMuPDF extraction: born-digital PDF → текст с таблицами."""

import logging
from pathlib import Path

import fitz

from src.chunking import format_page

logger = logging.getLogger(__name__)


# Порог доли изображений на странице. Если изображения занимают больше этой доли,
# страница считается смешанной/сканом — PyMuPDF может потерять данные из картинок.
IMAGE_COVERAGE_THRESHOLD = 0.4

# Минимальное количество символов текста, при котором PyMuPDF считается достаточным.
MIN_TEXT_CHARS = 50


def _image_coverage_ratio(page: fitz.Page) -> float:
    """Доля площади страницы, занятая изображениями (0.0-1.0)."""
    page_area = page.rect.width * page.rect.height
    if page_area == 0:
        return 0.0
    image_area = 0.0
    for img in page.get_images():
        xref = img[0]
        for rect in page.get_image_rects(xref):
            image_area += rect.width * rect.height
    return image_area / page_area


def classify_page(page: fitz.Page) -> str:
    """Классифицирует страницу: извлекать текст PyMuPDF или отправить на OCR.

    Логика:
    - Скан (нет шрифтов или текста < 50 символов) → ocr
    - Смешанная (текст есть, но изображения занимают > 40% площади) → ocr,
      потому что изображения могут содержать таблицы, схемы, подписи
    - Born-digital (шрифты, достаточно текста, мало изображений) → pymupdf
    """
    has_fonts = len(page.get_fonts()) > 0
    char_count = len(page.get_text().strip())

    if not has_fonts or char_count < MIN_TEXT_CHARS:
        return "ocr"

    if _image_coverage_ratio(page) > IMAGE_COVERAGE_THRESHOLD:
        return "ocr"

    return "pymupdf"


def _format_rows(rows: list[list]) -> str:
    """Форматирует список строк таблицы в markdown."""
    if not rows:
        return ""
    lines = []
    for row_index, row in enumerate(rows):
        cells = [str(cell).replace("\n", " ").strip() if cell else "" for cell in row]
        lines.append("| " + " | ".join(cells) + " |")
        if row_index == 0:
            lines.append("|" + "|".join(["---"] * len(cells)) + "|")
    return "\n".join(lines)


def _format_table(table) -> str:
    return _format_rows(table.extract())


def _blocks_overlap(block_rect: fitz.Rect, table_rect: fitz.Rect) -> bool:
    """Проверяет, перекрывается ли текстовый блок с таблицей (>50% площади блока)."""
    intersection = block_rect & table_rect
    if intersection.is_empty:
        return False
    block_area = block_rect.width * block_rect.height
    if block_area == 0:
        return True
    return (intersection.width * intersection.height) / block_area > 0.5


def _extract_text_without_tables(page: fitz.Page, tables) -> str:
    """Извлекает текст страницы, исключая области, покрытые таблицами."""
    if not tables:
        return page.get_text()
    table_rects = [fitz.Rect(table.bbox) for table in tables]
    blocks = page.get_text("blocks")
    text_parts = []
    for block in blocks:
        # block: (x0, y0, x1, y1, text, block_no, type)
        if block[6] != 0:  # пропускаем изображения
            continue
        block_rect = fitz.Rect(block[:4])
        if any(_blocks_overlap(block_rect, tr) for tr in table_rects):
            continue
        text_parts.append(block[4])
    return "".join(text_parts)


def _is_continuation_table(
    prev_table_bbox: tuple, prev_page_height: float, current_table_bbox: tuple
) -> bool:
    """Проверяет, является ли таблица продолжением таблицы с предыдущей страницы.

    Эвристика: предыдущая таблица заканчивалась у нижнего края страницы,
    а текущая начинается у верхнего края.
    """
    margin_ratio = 0.15
    prev_ends_near_bottom = prev_table_bbox[3] > prev_page_height * (1 - margin_ratio)
    current_starts_near_top = current_table_bbox[1] < prev_page_height * margin_ratio
    return prev_ends_near_bottom and current_starts_near_top


def _flush_pending_table(pending: dict, pages: dict) -> None:
    """Записывает накопленную таблицу в текст страницы, где она началась."""
    formatted = _format_rows(pending["rows"])
    if not formatted:
        return
    start = pending["start_page"]
    end = pending["end_page"]
    if start == end:
        label = f"ТАБЛИЦА стр.{start}"
    else:
        label = f"ТАБЛИЦА стр.{start}-{end}"
    pages[start] = pages.get(start, "") + f"\n[{label}]\n{formatted}\n[/ТАБЛИЦА]\n"


def parse_pdf_local(pdf_path: Path) -> dict:
    """Парсинг PDF только через PyMuPDF (без OCR)."""
    doc = fitz.open(str(pdf_path))
    pages = {}
    needs_ocr = []
    prev_last_table_bbox = None
    prev_page_height = None
    # Буфер для объединения многостраничных таблиц
    pending_table: dict | None = None
    for page_index in range(len(doc)):
        page = doc[page_index]
        page_num = page_index + 1
        if classify_page(page) == "pymupdf":
            found_tables = page.find_tables()
            text = _extract_text_without_tables(page, found_tables.tables)
            pages[page_num] = text.strip()
            for table_index, table in enumerate(found_tables.tables):
                rows = table.extract()
                if not rows:
                    continue
                is_continuation = (
                    table_index == 0
                    and prev_last_table_bbox is not None
                    and prev_page_height is not None
                    and pending_table is not None
                    and _is_continuation_table(
                        prev_last_table_bbox, prev_page_height, table.bbox
                    )
                )
                if is_continuation and pending_table is not None:
                    pending_table["rows"].extend(rows)
                    pending_table["end_page"] = page_num
                else:
                    if pending_table is not None:
                        _flush_pending_table(pending_table, pages)
                    pending_table = {
                        "rows": list(rows),
                        "start_page": page_num,
                        "end_page": page_num,
                    }
            if found_tables.tables:
                prev_last_table_bbox = found_tables.tables[-1].bbox
                prev_page_height = page.rect.height
            else:
                if pending_table is not None:
                    _flush_pending_table(pending_table, pages)
                    pending_table = None
                prev_last_table_bbox = None
                prev_page_height = None
        else:
            needs_ocr.append(page_num)
            pages[page_num] = ""
            if pending_table is not None:
                _flush_pending_table(pending_table, pages)
                pending_table = None
            prev_last_table_bbox = None
            prev_page_height = None
    if pending_table is not None:
        _flush_pending_table(pending_table, pages)
    doc.close()
    full_text = "\n\n".join(
        format_page(page_num, text) for page_num, text in sorted(pages.items()) if text
    )
    return {
        "pages": pages,
        "full_text": full_text,
        "page_count": len(pages),
        "needs_ocr_pages": needs_ocr,
    }
