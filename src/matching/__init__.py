# src/matching/__init__.py
"""Сопоставление: детерминированные правила + LLM-judge."""

from src.matching.rules import (
    normalize,
    match_select,
    match_range,
    match_multi_select,
    match_text_contains,
    match_number,
)
from src.matching.judge import JudgeResult, llm_judge
from src.matching.scoring import calculate_total_score

__all__ = [
    "normalize",
    "match_select",
    "match_range",
    "match_multi_select",
    "match_text_contains",
    "match_number",
    "JudgeResult",
    "llm_judge",
    "calculate_total_score",
]
