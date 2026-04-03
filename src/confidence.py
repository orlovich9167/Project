"""Категориальные уровни уверенности для LLM-ответов."""

from enum import IntEnum


class ConfidenceLevel(IntEnum):
    """Уровень уверенности LLM. IntEnum для поддержки сравнений и max()."""

    high = 3
    medium = 2
    low = 1
