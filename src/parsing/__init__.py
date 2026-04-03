# src/parsing/__init__.py
"""PDF-парсинг: PyMuPDF для born-digital, Vision LLM для сканов."""

from src.parsing.text import classify_page, parse_pdf_local
from src.parsing.ocr import parse_pdf

__all__ = ["classify_page", "parse_pdf_local", "parse_pdf"]
