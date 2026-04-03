# src/matching/scoring.py
"""Расчёт итогового балла поставщика."""


def calculate_total_score(match_results, found_attrs: set[str] | None = None):
    """Рассчитывает итоговый балл поставщика.

    Args:
        match_results: Результаты сопоставления атрибутов.
        found_attrs: Атрибуты, найденные хотя бы у одного поставщика.
            not_found атрибуты из этого множества учитываются как score=0.
            not_found атрибуты вне множества — исключаются из расчёта.
            Если None — поведение по умолчанию (все not_found исключаются).
    """
    scores = []
    for match in match_results:
        if match.get("status") != "not_found":
            scores.append(match["score"])
        elif found_attrs is not None and match.get("attribute") in found_attrs:
            scores.append(0)
        # else: not_found и нет ни у кого — не влияет

    avg = sum(scores) / len(scores) if scores else 0
    total = round(avg * 100, 1)

    if total >= 85:
        recommendation = "РЕКОМЕНДОВАН"
    elif total >= 65:
        recommendation = "Допустим с оговорками"
    else:
        recommendation = "Не соответствует"
    return {"total_score": total, "recommendation": recommendation}
