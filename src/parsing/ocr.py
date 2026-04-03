# src/parsing/ocr.py
"""Vision OCR: сканы → текст через LLM + кеширование."""

import base64
import hashlib
import logging
from pathlib import Path

import fitz

from src.chunking import format_page
from src.parsing.text import parse_pdf_local

logger = logging.getLogger(__name__)


OCR_VISION_PROMPT = (
    "Извлеки весь текст с этого изображения страницы документа. "
    "Верни результат в формате markdown. "
    "Таблицы оформляй как markdown-таблицы. "
    "Сохраняй структуру: заголовки, списки, абзацы. "
    "Не добавляй пояснений — только текст со страницы."
)


def _render_page_to_base64(pdf_path: Path, page_index: int, dpi: int = 200) -> str:
    """Рендерит одну страницу PDF в PNG и возвращает base64."""
    doc = fitz.open(str(pdf_path))
    page = doc[page_index]
    pix = page.get_pixmap(dpi=dpi)
    png_bytes = pix.tobytes("png")
    doc.close()
    return base64.b64encode(png_bytes).decode("utf-8")


def _pdf_hash(pdf_path: Path) -> str:
    """SHA-256 от содержимого PDF (первые 16 символов)."""
    return hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:16]


OCR_CACHE_DIR = Path("ocr_cache")


def _load_ocr_cache(pdf_hash: str, page_num: int) -> str | None:
    cache_file = OCR_CACHE_DIR / f"{pdf_hash}_p{page_num}.md"
    if cache_file.exists():
        return cache_file.read_text(encoding="utf-8")
    return None


def _save_ocr_cache(pdf_hash: str, page_num: int, text: str) -> None:
    OCR_CACHE_DIR.mkdir(exist_ok=True)
    cache_file = OCR_CACHE_DIR / f"{pdf_hash}_p{page_num}.md"
    cache_file.write_text(text, encoding="utf-8")


def _ocr_pages_vision(
    service, pdf_path: Path, page_numbers: list[int]
) -> dict[int, str]:
    """OCR указанных страниц PDF через Vision LLM. Кеширует каждую страницу.

    Args:
        service: LLMService
        pdf_path: путь к PDF-файлу
        page_numbers: номера страниц (1-indexed)

    Returns:
        dict[int, str]: маппинг номер_страницы → распознанный текст (markdown)
    """
    pdf_hash = _pdf_hash(pdf_path)
    ocr_results: dict[int, str] = {}
    for page_num in page_numbers:
        cached_text = _load_ocr_cache(pdf_hash, page_num)
        if cached_text is not None:
            logger.debug("OCR cache hit: %s page %d", pdf_path.name, page_num)
            ocr_results[page_num] = cached_text
            continue
        try:
            page_base64 = _render_page_to_base64(pdf_path, page_num - 1)
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": OCR_VISION_PROMPT},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{page_base64}"
                            },
                        },
                    ],
                }
            ]
            result = service.completion(
                stage="ocr_vision", messages=messages, max_tokens=4096
            )
            text = result.choices[0].message.content
            _save_ocr_cache(pdf_hash, page_num, text)
            ocr_results[page_num] = text
        except Exception as exc:
            logger.warning(
                "OCR failed for %s page %d: %s — skipping", pdf_path.name, page_num, exc
            )
    return ocr_results


def parse_pdf(service, pdf_path: Path) -> dict:
    """Полный парсинг: PyMuPDF + Vision LLM для сканов."""
    result = parse_pdf_local(pdf_path)
    if result["needs_ocr_pages"]:
        service.start_span(
            "pdf_ocr",
            input={"pdf": pdf_path.name, "ocr_pages": result["needs_ocr_pages"]},
        )
        logger.info(
            "OCR pages %s of %s via Vision LLM",
            result["needs_ocr_pages"],
            pdf_path.name,
        )
        ocr_results = _ocr_pages_vision(service, pdf_path, result["needs_ocr_pages"])
        for page_num, ocr_text in ocr_results.items():
            result["pages"][page_num] = ocr_text
        service.end_span(output={"ocr_pages_processed": len(ocr_results)})
        result["full_text"] = "\n\n".join(
            format_page(page_num, text)
            for page_num, text in sorted(result["pages"].items())
            if text
        )
    return result
