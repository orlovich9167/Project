# tests/test_matcher.py


def test_normalize():
    from src.matching import normalize

    assert normalize("M20×1,5") == normalize("M20x1.5")
    assert normalize("  IP 54  ") == normalize("ip54")


def test_total_score_pass():
    from src.matching import calculate_total_score

    results = [
        {"attribute": "A", "score": 1.0},
        {"attribute": "B", "score": 0.8},
        {"attribute": "C", "score": 0.6},
    ]
    t = calculate_total_score(results)
    assert t["total_score"] == 80.0  # (1.0 + 0.8 + 0.6) / 3 * 100
    assert "failed_required" not in t
    assert t["recommendation"] == "Допустим с оговорками"


def test_total_score_fail():
    from src.matching import calculate_total_score

    results = [{"attribute": "A", "score": 0.3}, {"attribute": "B", "score": 1.0}]
    t = calculate_total_score(results)
    assert t["total_score"] == 65.0  # (0.3 + 1.0) / 2 * 100
    assert t["recommendation"] == "Допустим с оговорками"


def test_match_select_direct():
    from src.matching import match_select

    r = match_select(
        "Манометр показывающий", ["Манометр показывающий", "Напоромер", "Тягомер"]
    )
    assert r["score"] == 1.0
    assert r["status"] == "match"


def test_match_select_normalized():
    from src.matching import match_select

    r = match_select("манометр показывающий", ["Манометр показывающий", "Напоромер"])
    assert r["score"] == 1.0


def test_match_select_no_match_escalates():
    from src.matching import match_select

    assert match_select("IP65", ["IP40", "IP54"]) is None


def test_match_select_not_found():
    from src.matching import match_select

    r = match_select("", ["IP40", "IP54"])
    assert r["score"] == 0
    assert r["status"] == "not_found"


def test_match_select_with_unit():
    from src.matching import match_select

    r = match_select("100", ["40", "50", "100", "150"], unit="мм", extracted_unit="мм")
    assert r["score"] == 1.0


def test_match_select_unit_mismatch_escalates():
    from src.matching import match_select

    assert match_select("100", ["100"], unit="мм", extracted_unit="см") is None


def test_match_range_exact_cover():
    from src.matching import match_range

    r = match_range(0, 0.25, "МПа", 0, 0.25, "МПа")
    assert r["score"] == 1.0


def test_match_range_wider_cover():
    from src.matching import match_range

    r = match_range(-70, 120, "°C", -65, 100, "°C")
    assert r["score"] == 1.0


def test_match_range_partial_overlap():
    from src.matching import match_range

    r = match_range(0, 0.16, "МПа", 0, 0.25, "МПа")
    assert 0 < r["score"] < 1.0
    assert r["status"] == "partial"


def test_match_range_no_overlap():
    from src.matching import match_range

    r = match_range(0.5, 1.0, "МПа", 0, 0.25, "МПа")
    assert r["score"] == 0.0
    assert r["status"] == "mismatch"


def test_match_range_unit_mismatch_escalates():
    from src.matching import match_range

    assert match_range(0, 250, "кПа", 0, 0.25, "МПа") is None


def test_match_range_not_found():
    from src.matching import match_range

    r = match_range(None, None, None, 0, 0.25, "МПа")
    assert r["score"] == 0
    assert r["status"] == "not_found"


def test_match_multi_select_full():
    from src.matching import match_multi_select

    r = match_multi_select(
        ["Газ", "Жидкость", "Пар"], ["Газ", "Жидкость", "Пар", "Воздух"]
    )
    assert r["score"] == 1.0
    assert r["status"] == "match"


def test_match_multi_select_two_matches():
    from src.matching import match_multi_select

    r = match_multi_select(["Газ", "Жидкость"], ["Газ", "Жидкость", "Пар", "Воздух"])
    assert r["score"] == 1.0


def test_match_multi_select_partial():
    from src.matching import match_multi_select

    r = match_multi_select(["Газ"], ["Газ", "Жидкость", "Пар"])
    assert r["score"] == 0.5
    assert r["status"] == "partial"


def test_match_multi_select_no_match_escalates():
    from src.matching import match_multi_select

    assert match_multi_select(["Кислород"], ["Газ", "Жидкость"]) is None


def test_match_multi_select_not_found():
    from src.matching import match_multi_select

    r = match_multi_select([], ["Газ", "Жидкость"])
    assert r["score"] == 0
    assert r["status"] == "not_found"


def test_match_multi_select_normalized():
    from src.matching import match_multi_select

    r = match_multi_select(["газ", "жидкость"], ["Газ", "Жидкость", "Пар"])
    assert r["score"] == 1.0


def test_match_text_contains_direct():
    from src.matching import match_text_contains

    r = match_text_contains("ООО Росма", "Росма")
    assert r["score"] == 1.0


def test_match_text_contains_exact():
    from src.matching import match_text_contains

    r = match_text_contains("КМ-22Р", "КМ-22Р")
    assert r["score"] == 1.0


def test_match_text_contains_normalized():
    from src.matching import match_text_contains

    r = match_text_contains(
        "ТУ 4212-002-4719015564-2008", "ТУ 4212-002-4719015564-2008"
    )
    assert r["score"] == 1.0


def test_match_text_contains_not_found():
    from src.matching import match_text_contains

    r = match_text_contains("", "Росма")
    assert r["score"] == 0


def test_match_text_contains_no_match_escalates():
    from src.matching import match_text_contains

    assert match_text_contains("ВИКА", "Росма") is None


def test_match_number_exact_value():
    from src.matching import match_number

    r = match_number([20], "мм", value=20, unit="мм")
    assert r["score"] == 1.0


def test_match_number_exact_value_in_list():
    from src.matching import match_number

    r = match_number([6, 8, 10, 12, 16, 20, 24], "мм", value=10, unit="мм")
    assert r["score"] == 1.0


def test_match_number_exact_value_not_in_list():
    from src.matching import match_number

    r = match_number([6, 8, 12, 16], "мм", value=10, unit="мм")
    assert r["score"] == 0.0


def test_match_number_min_ok():
    from src.matching import match_number

    r = match_number([60000], "ч", min_val=50000, unit="ч")
    assert r["score"] == 1.0


def test_match_number_min_fail():
    from src.matching import match_number

    r = match_number([30000], "ч", min_val=50000, unit="ч")
    assert r["score"] == 0.0


def test_match_number_max_ok():
    from src.matching import match_number

    r = match_number([0.8], "кг", max_val=1.0, unit="кг")
    assert r["score"] == 1.0


def test_match_number_max_fail():
    from src.matching import match_number

    r = match_number([1.5], "кг", max_val=1.0, unit="кг")
    assert r["score"] == 0.0


def test_match_number_min_max_range():
    from src.matching import match_number

    r = match_number([15], "лет", min_val=10, max_val=30, unit="лет")
    assert r["score"] == 1.0


def test_match_number_unit_mismatch_escalates():
    from src.matching import match_number

    assert match_number([20], "см", value=20, unit="мм") is None


def test_match_number_not_found():
    from src.matching import match_number

    r = match_number(None, None, value=20, unit="мм")
    assert r["score"] == 0


def test_total_score_all_match():
    """Simple average reaches 100% when all attributes match."""
    from src.matching import calculate_total_score

    results = [{"attribute": "A", "score": 1.0}, {"attribute": "B", "score": 1.0}]
    t = calculate_total_score(results)
    assert t["total_score"] == 100.0
    assert t["recommendation"] == "РЕКОМЕНДОВАН"
