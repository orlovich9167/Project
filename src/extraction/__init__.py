# src/extraction/__init__.py
"""Извлечение атрибутов: динамическая Pydantic-модель + instructor."""

from src.extraction.models import slugify, build_extraction_model
from src.extraction.extract import extract_attributes_chunked

__all__ = ["slugify", "build_extraction_model", "extract_attributes_chunked"]
