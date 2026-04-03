# src/tu/dedup.py
"""Алгоритмическая дедупликация атрибутов ТУ."""

import logging
import math
import re
from dataclasses import dataclass
from typing import Any

from src.tu.models import ValidationResult

logger = logging.getLogger(__name__)


def _normalize_attr_name(name: str) -> str:
    return " ".join(name.lower().strip().split())


# ── Dedup helpers ────────────────────────────────────────────────────────────

_SUPERSCRIPT_MAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")


def _normalize_unit(unit: str | None) -> str:
    """Нормализация единицы измерения: lowercase, strip dots/spaces, unicode superscripts."""
    if not unit:
        return ""
    result = unit.lower().strip()
    result = result.translate(_SUPERSCRIPT_MAP)
    result = result.rstrip(".")
    result = result.replace(" ", "")
    return result


_STANDARD_RE = re.compile(
    r"(ГОСТ\s*Р?\s*|ТР\s*ТС\s*|ISO\s*|СТО\s*|ОСТ\s*|РД\s*)([\d]+[\d./\-]*)",
    re.IGNORECASE,
)
_YEAR_SUFFIX_RE = re.compile(r"[—\-/](\d{2}|\d{4})$")


def _extract_standard_ref(value: str | None) -> str | None:
    """Извлекает и нормализует ссылку на стандарт из value.

    'ГОСТ 17314—81' → 'гост 17314'
    'требования п. 3.2 ГОСТ 34347' → 'гост 34347'
    """
    if not value:
        return None
    match = _STANDARD_RE.search(value)
    if not match:
        return None
    prefix = re.sub(r"\s+", " ", match.group(1)).strip()
    number = match.group(2).rstrip("-—/")
    number = _YEAR_SUFFIX_RE.sub("", number)
    return f"{prefix} {number}".lower().strip()


_NGRAM_SIZE = 4


def _char_ngrams(text: str) -> list[str]:
    """Извлекает символьные n-граммы из текста. Устойчиво к словоформам."""
    return [text[i : i + _NGRAM_SIZE] for i in range(len(text) - _NGRAM_SIZE + 1)]


def _build_idf(names: list[str]) -> dict[str, float]:
    """Строит IDF-веса по корпусу нормализованных имён (символьные n-граммы).

    Символьные n-граммы вместо токенов: устойчивы к словоформам
    ("емкостей"/"емкости" делят n-граммы "емко", "мкос", "кост").
    Частые n-граммы получают низкий вес.
    """
    n = len(names)
    if n == 0:
        return {}
    df: dict[str, int] = {}
    for name in names:
        for ngram in set(_char_ngrams(name)):
            df[ngram] = df.get(ngram, 0) + 1
    return {ngram: math.log(n / count) for ngram, count in df.items()}


def _tfidf_cosine(name_a: str, name_b: str, idf: dict[str, float]) -> float:
    """TF-IDF cosine similarity на символьных n-граммах."""
    ngrams_a = _char_ngrams(name_a)
    ngrams_b = _char_ngrams(name_b)
    if not ngrams_a or not ngrams_b:
        return 0.0

    tf_a: dict[str, int] = {}
    for ng in ngrams_a:
        tf_a[ng] = tf_a.get(ng, 0) + 1
    tf_b: dict[str, int] = {}
    for ng in ngrams_b:
        tf_b[ng] = tf_b.get(ng, 0) + 1

    all_ngrams = set(tf_a) | set(tf_b)
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for ngram in all_ngrams:
        w = idf.get(ngram, 0.0)
        va = tf_a.get(ngram, 0) * w
        vb = tf_b.get(ngram, 0) * w
        dot += va * vb
        norm_a += va * va
        norm_b += vb * vb

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


_DEDUP_COSINE_THRESHOLD = 0.5
_DEDUP_COMPLIANCE_COSINE_THRESHOLD = 0.3


def _are_duplicates(
    a: dict[str, Any],
    b: dict[str, Any],
    idf: dict[str, float],
    corpus_size: int = 0,
) -> bool:
    """Определяет, являются ли два атрибута дубликатами.

    Использует TF-IDF cosine similarity для сравнения имён.
    Одинаковый ГОСТ в compliance-атрибутах снижает порог (но не обнуляет).
    Safety guards блокируют мердж при конфликте type/unit/числовых значений/options.
    При corpus_size < 10 — fallback на SequenceMatcher (IDF не информативен).
    """
    name_a = _normalize_attr_name(a["name"])
    name_b = _normalize_attr_name(b["name"])
    type_a, type_b = a.get("type", ""), b.get("type", "")

    # Standard bonus: одинаковый ГОСТ в text-атрибутах снижает порог cosine
    same_standard = False
    if type_a == "text" and type_b == "text":
        ref_a = _extract_standard_ref(
            a.get("value") if isinstance(a.get("value"), str) else None
        )
        ref_b = _extract_standard_ref(
            b.get("value") if isinstance(b.get("value"), str) else None
        )
        if ref_a and ref_b and ref_a == ref_b:
            same_standard = True

    # Type guard (не применяется при одинаковом стандарте — оба text)
    if type_a != type_b and not same_standard:
        return False

    # Unit guard
    unit_a = _normalize_unit(a.get("unit"))
    unit_b = _normalize_unit(b.get("unit"))
    if unit_a and unit_b and unit_a != unit_b:
        return False

    # Numeric conflict guard
    for field in ("min", "max", "value"):
        val_a = a.get(field)
        val_b = b.get(field)
        if isinstance(val_a, (int, float)) and isinstance(val_b, (int, float)):
            denom = max(abs(val_a), abs(val_b), 1e-9)
            if abs(val_a - val_b) / denom > 0.3:
                return False

    # Text value conflict guard: если оба value содержат числа и множества чисел
    # полностью различаются — это разные атрибуты (например, разные габариты)
    val_a_str = a.get("value") if isinstance(a.get("value"), str) else None
    val_b_str = b.get("value") if isinstance(b.get("value"), str) else None
    if val_a_str and val_b_str:
        nums_a = set(re.findall(r"\d+(?:[.,]\d+)?", val_a_str))
        nums_b = set(re.findall(r"\d+(?:[.,]\d+)?", val_b_str))
        if nums_a and nums_b and not (nums_a & nums_b):
            return False

    # Options guard (case-insensitive comparison)
    opts_a = a.get("options")
    opts_b = b.get("options")
    if type_a == "select" and type_b == "select" and opts_a and opts_b:
        set_a = {o.lower().strip() for o in opts_a}
        set_b = {o.lower().strip() for o in opts_b}
        union = set_a | set_b
        if union and len(set_a & set_b) / len(union) < 0.5:
            return False

    # Substring check: если короткое имя целиком входит в длинное как словесный префикс —
    # это дубль ("Материал" ⊂ "Материал изготовления"). Safety guards выше уже отсекли
    # пары с конфликтом type/unit/числовых значений/options.
    # Но: если короткое имя — 1-2 слова, а суффикс длинного содержит ≥2 слов с конкретикой,
    # это разные атрибуты ("Материал" vs "Материал верхней горизонтальной части емкости").
    shorter, longer = (name_a, name_b) if len(name_a) <= len(name_b) else (name_b, name_a)
    if len(shorter) >= 2 and longer.startswith(shorter) and (
        len(shorter) == len(longer)
        or longer[len(shorter)] == " "
    ):
        suffix_words = longer[len(shorter):].split()
        shorter_words = shorter.split()
        if len(shorter_words) <= 2 and len(suffix_words) >= 2:
            pass  # слишком длинный уточняющий суффикс — не считаем дублем
        else:
            return True

    # Divergent suffix guard: общий словесный префикс, но разные суффиксы
    # → разные параметры одного типа для разных компонентов.
    # "Диаметр условного прохода патрубка циркуляции" vs "...линии наполнения" — разные позиции.
    words_a = name_a.split()
    words_b = name_b.split()
    common_prefix_len = 0
    for word_a, word_b in zip(words_a, words_b):
        if word_a == word_b:
            common_prefix_len += 1
        else:
            break
    if common_prefix_len >= 2:
        suffix_a = set(words_a[common_prefix_len:])
        suffix_b = set(words_b[common_prefix_len:])
        if suffix_a and suffix_b and not (suffix_a & suffix_b):
            return False

    # Subsequence guard: одно имя содержит все слова другого + дополнительные слова
    # "Количество затворов линии наполнения" содержит "Количество линии наполнения" + "затворов"
    # Вставка уточняет смысл → разные атрибуты (не путать с suffix-дублями типа
    # "Материальное исполнение" ⊂ "Материальное исполнение емкости" — это ловит substring check выше)
    set_a, set_b = set(words_a), set(words_b)
    if set_a != set_b and (set_a < set_b or set_b < set_a):
        # Строгое подмножество: все слова короткого входят в длинное
        shorter_set, longer_words = (set_a, words_b) if len(set_a) < len(set_b) else (set_b, words_a)
        extra_words = [w for w in longer_words if w not in shorter_set]
        if extra_words:
            return False

    # TF-IDF cosine similarity
    # При маленьком корпусе (< 10 имён) IDF не информативен → fallback на SequenceMatcher
    if corpus_size >= 10:
        cosine = _tfidf_cosine(name_a, name_b, idf)
        threshold = (
            _DEDUP_COMPLIANCE_COSINE_THRESHOLD
            if same_standard
            else _DEDUP_COSINE_THRESHOLD
        )
        return cosine >= threshold

    from difflib import SequenceMatcher

    ratio = SequenceMatcher(None, name_a, name_b).ratio()
    threshold = 0.6 if same_standard else 0.85
    return ratio >= threshold


_SECTION_REF_RE = re.compile(r"п\.\s*[\dА-Яа-я]+\.")


def _score_attribute(attr: dict[str, Any]) -> int:
    """Оценка 'конкретности' атрибута для выбора победителя в группе дублей."""
    score = 0
    value = attr.get("value")
    if value is not None and value != "":
        score += 3
    if attr.get("min") is not None or attr.get("max") is not None:
        score += 2
    options = attr.get("options")
    if options and len(options) > 0:
        score += 2
    if attr.get("unit"):
        score += 1
    source_ref = attr.get("source_ref", "")
    if _SECTION_REF_RE.search(source_ref) and "Страница" not in source_ref:
        score += 1
    return score


@dataclass
class DeduplicationInfo:
    """Результат программной дедупликации."""

    attributes: list[dict[str, Any]]
    merged_groups: list[dict[str, Any]]


def deduplicate_attributes(attributes: list[dict[str, Any]]) -> DeduplicationInfo:
    """Программная дедупликация атрибутов.

    Union-Find для группировки дублей, scoring для выбора победителя.
    Идемпотентна — повторный вызов не меняет результат.
    """
    if len(attributes) <= 1:
        return DeduplicationInfo(attributes=list(attributes), merged_groups=[])

    n = len(attributes)

    # Build IDF from corpus of attribute names
    names = [_normalize_attr_name(a["name"]) for a in attributes]
    idf = _build_idf(names)

    # Union-Find
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: int, y: int) -> None:
        px, py = find(x), find(y)
        if px != py:
            parent[px] = py

    # Build edges
    for i in range(n):
        for j in range(i + 1, n):
            if _are_duplicates(attributes[i], attributes[j], idf, corpus_size=n):
                union(i, j)

    # Group by component
    groups: dict[int, list[int]] = {}
    for i in range(n):
        root = find(i)
        groups.setdefault(root, []).append(i)

    # Merge each group
    result: list[dict[str, Any]] = []
    merged_groups: list[dict[str, Any]] = []
    for indices in groups.values():
        if len(indices) == 1:
            result.append(attributes[indices[0]])
            continue

        # Safety valve: skip groups > 5
        if len(indices) > 5:
            logger.warning(
                "Dedup: skipping group of %d (too large): %s",
                len(indices),
                [attributes[i]["name"] for i in indices],
            )
            for i in indices:
                result.append(attributes[i])
            continue

        # Score and select winner
        scored = [(i, _score_attribute(attributes[i])) for i in indices]
        scored.sort(key=lambda x: (-x[1], -len(attributes[x[0]].get("name", "")), x[0]))
        winner_idx = scored[0][0]
        winner = dict(attributes[winner_idx])
        losers = [attributes[i] for i, _ in scored[1:]]

        # Merge source_ref
        all_refs = set()
        for ref_str in [winner.get("source_ref", "")] + [
            loser.get("source_ref", "") for loser in losers
        ]:
            for part in ref_str.split(", "):
                stripped = part.strip()
                if stripped:
                    all_refs.add(stripped)
        if all_refs:
            winner["source_ref"] = ", ".join(sorted(all_refs))

        # Merge quotes
        all_quotes = list(dict.fromkeys(
            q for attr in [winner] + losers
            for q in attr.get("quotes", [])
        ))
        if all_quotes:
            winner["quotes"] = all_quotes

        # Merge unit (fill if empty)
        if not winner.get("unit"):
            for loser in losers:
                if loser.get("unit"):
                    winner["unit"] = loser["unit"]
                    break

        # Log
        loser_details = []
        for loser in losers:
            ref = _extract_standard_ref(
                loser.get("value") if isinstance(loser.get("value"), str) else None
            )
            match_type = f"compliance match: {ref}" if ref else "name similarity"
            loser_details.append(f'  - "{loser["name"]}" ({match_type})')
        logger.info(
            'Dedup: merged %d attrs into "%s":\n%s',
            len(indices),
            winner["name"],
            "\n".join(loser_details),
        )

        merged_groups.append({
            "canonical": winner["name"],
            "removed": [loser["name"] for loser in losers],
        })
        result.append(winner)

    return DeduplicationInfo(attributes=result, merged_groups=merged_groups)


def validate_merged(attributes: list[dict[str, Any]]) -> ValidationResult:
    """Salvage-валидация: собирает проблемы без исключений."""
    valid, invalid = [], []
    for attr in attributes:
        issues: list[str] = []
        attr_type = attr.get("type", "")
        match attr_type:
            case "select":
                if not attr.get("options"):
                    issues.append("select requires options")
            case "range":
                if attr.get("min") is None or attr.get("max") is None:
                    issues.append("range requires min and max")
                elif attr["min"] >= attr["max"]:
                    issues.append("range min must be < max")
                if not attr.get("unit"):
                    issues.append("range requires unit")
            case "number":
                if (
                    attr.get("value") is None
                    and attr.get("min") is None
                    and attr.get("max") is None
                ):
                    issues.append("number requires value, min, or max")
                if not attr.get("unit"):
                    issues.append("number requires unit")
            case "text":
                if not attr.get("value"):
                    issues.append("text requires value")
        if issues:
            invalid.append((attr, issues))
        else:
            valid.append(attr)
    return ValidationResult(valid, invalid)
