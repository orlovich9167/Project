# src/tu/__init__.py
"""Парсинг PDF с ТУ → JSON-формат требований."""

from src.tu.orchestrator import parse_tu_requirements

__all__ = ["parse_tu_requirements"]
