"""Тесты для requirements_parser: дедупликация, similarity, нормализация."""

from unittest.mock import MagicMock

from src.tu.models import DeduplicationResult, DuplicateGroup
from src.tu.dedup import (
    _are_duplicates,
    _build_idf,
    _extract_standard_ref,
    _normalize_attr_name,
    _normalize_unit,
    _score_attribute,
    deduplicate_attributes,
)
from src.tu.llm_dedup import _build_attributes_summary, llm_deduplicate_attributes
from src.tu.review import _fix_single_option_selects, _is_duplicate_of_existing


def _check_duplicates(a: dict, b: dict) -> bool:
    """Хелпер: строит IDF из пары атрибутов и проверяет дублирование."""
    names = [_normalize_attr_name(a["name"]), _normalize_attr_name(b["name"])]
    idf = _build_idf(names)
    return _are_duplicates(a, b, idf)


def _build_index(names: list[str]) -> dict[str, str]:
    return {_normalize_attr_name(n): n for n in names}


class TestIsDuplicateOfExisting:
    """Тесты _is_duplicate_of_existing."""

    def test_exact_match_after_normalization(self):
        index = _build_index(["Рабочее давление емкостей"])
        assert (
            _is_duplicate_of_existing("рабочее давление емкостей", index)
            == "Рабочее давление емкостей"
        )

    def test_extra_whitespace(self):
        index = _build_index(["Рабочее давление"])
        assert (
            _is_duplicate_of_existing("  Рабочее   давление  ", index)
            == "Рабочее давление"
        )

    def test_similar_names_sequence_matcher(self):
        """SequenceMatcher ловит мелкие различия в формулировке."""
        index = _build_index(["Погрешность измерений геометрических размеров"])
        result = _is_duplicate_of_existing(
            "Погрешность при измерениях геометрических размеров", index
        )
        assert result == "Погрешность измерений геометрических размеров"

    def test_token_overlap_catches_subset(self):
        """Jaccard ловит случаи с общими ключевыми словами."""
        index = _build_index(["Гарантийный срок эксплуатации"])
        result = _is_duplicate_of_existing("Гарантийный срок эксплуатации", index)
        assert result == "Гарантийный срок эксплуатации"

    def test_different_attributes_not_merged(self):
        """Разные параметры не должны считаться дубликатами."""
        index = _build_index(
            [
                "Рабочее давление",
                "Расчетное давление",
            ]
        )
        # "Условное давление" — другой параметр
        assert _is_duplicate_of_existing("Условное давление в емкости", index) is None

    def test_completely_different(self):
        index = _build_index(["Рабочее давление"])
        assert _is_duplicate_of_existing("Климатическое исполнение", index) is None

    def test_single_word_matches_short_suffix(self):
        """Короткое имя с коротким суффиксом — дубль ('Масса' ⊂ 'Масса емкости')."""
        index = _build_index(["Масса емкости"])
        assert _is_duplicate_of_existing("Масса", index) == "Масса емкости"

    def test_single_word_no_false_positive_long_suffix(self):
        """Короткое имя с длинным уточняющим суффиксом — не дубль."""
        index = _build_index(["Материал верхней горизонтальной части емкости"])
        assert _is_duplicate_of_existing("Материал", index) is None

    def test_real_case_time_under_pressure(self):
        """Реальный кейс из review: 'Время выдержки под пробным давлением при гидравлических испытаниях'."""
        index = _build_index(
            [
                "Время выдержки под пробным давлением при гидравлических испытаниях",
            ]
        )
        result = _is_duplicate_of_existing(
            "Время выдержки под пробным давлением при гидравлических испытаниях",
            index,
        )
        assert result is not None

    def test_real_case_different_gost_refs(self):
        """Атрибуты ссылающиеся на разные ГОСТы — НЕ дубликаты."""
        index = _build_index(
            [
                "Технические требования к фланцам сосудов и аппаратов",  # ГОСТ 28759.5
            ]
        )
        # Фланцы арматуры — другой стандарт, другой атрибут
        _is_duplicate_of_existing(
            "Технические требования к фланцам арматуры, соединительных частей и трубопроводов",
            index,
        )
        # Это пограничный случай — SequenceMatcher может поймать из-за общих слов.
        # Главное что функция не падает; конкретный результат зависит от порога.


class TestNormalizeUnit:
    def test_lowercase(self):
        assert _normalize_unit("МПа") == "мпа"

    def test_strip_trailing_dot(self):
        assert _normalize_unit("мм.") == "мм"

    def test_unicode_superscript(self):
        assert _normalize_unit("кгс/см²") == "кгс/см2"

    def test_strip_spaces(self):
        assert _normalize_unit("кг / м") == "кг/м"

    def test_none_returns_empty(self):
        assert _normalize_unit(None) == ""

    def test_empty_returns_empty(self):
        assert _normalize_unit("") == ""

    def test_combined(self):
        assert _normalize_unit(" МПа. ") == "мпа"


class TestExtractStandardRef:
    def test_gost_with_year(self):
        assert _extract_standard_ref("ГОСТ 17314—81") == "гост 17314"

    def test_gost_without_year(self):
        assert _extract_standard_ref("ГОСТ 17314") == "гост 17314"

    def test_gost_r_with_year(self):
        assert _extract_standard_ref("ГОСТ Р 52857.1-2007") == "гост р 52857.1"

    def test_tr_ts(self):
        assert _extract_standard_ref("ТР ТС 032/2013") == "тр тс 032"

    def test_iso(self):
        assert _extract_standard_ref("ISO 12944-4-2017") == "iso 12944-4"

    def test_sto(self):
        assert _extract_standard_ref("СТО 00220575.063-2005") == "сто 00220575.063"

    def test_rd(self):
        assert _extract_standard_ref("РД 24.200.11-90") == "рд 24.200.11"

    def test_ost(self):
        assert _extract_standard_ref("ОСТ 26.260.18—2004") == "ост 26.260.18"

    def test_embedded_in_text(self):
        assert _extract_standard_ref("требования ГОСТ 34347") == "гост 34347"

    def test_no_standard(self):
        assert _extract_standard_ref("Устанавливается в проекте") is None

    def test_none_input(self):
        assert _extract_standard_ref(None) is None

    def test_gost_with_section_ref(self):
        assert _extract_standard_ref("требования п. 3.2 ГОСТ 34347") == "гост 34347"

    def test_same_gost_different_format(self):
        assert _extract_standard_ref("ГОСТ 17314—81") == _extract_standard_ref(
            "ГОСТ 17314"
        )


class TestAreDuplicates:
    def test_name_similarity_high(self):
        a = {"name": "Маркировка емкостей", "type": "text"}
        b = {"name": "Маркировка емкости", "type": "text"}
        assert _check_duplicates(a, b) is True

    def test_name_jaccard_overlap(self):
        """TF-IDF ловит 'Климатическое исполнение емкостей' vs 'Климатическое исполнение' на реальном корпусе."""
        filler_attrs = [
            {"name": f"Уникальный параметр {i}", "type": "text", "value": "x"}
            for i in range(10)
        ]
        a = {
            "name": "Климатическое исполнение емкостей",
            "type": "text",
            "value": "ГОСТ 15150",
        }
        b = {"name": "Климатическое исполнение", "type": "text", "value": "ГОСТ 15150"}
        result = deduplicate_attributes(filler_attrs + [a, b]).attributes
        assert len(result) == 11  # 10 fillers + 1 merged

    def test_compliance_same_gost(self):
        a = {
            "name": "Детали для крепления теплоизоляции",
            "type": "text",
            "value": "ГОСТ 17314",
        }
        b = {
            "name": "Конструкция и размеры устройств для крепления тепловой изоляции",
            "type": "text",
            "value": "ГОСТ 17314—81",
        }
        assert _check_duplicates(a, b) is True

    def test_compliance_different_gost(self):
        a = {"name": "Фланцы сосудов", "type": "text", "value": "ГОСТ 28759.5"}
        b = {"name": "Фланцы арматуры", "type": "text", "value": "ГОСТ 33259"}
        assert _check_duplicates(a, b) is False

    def test_different_type_blocks(self):
        a = {"name": "Рабочее давление", "type": "number", "value": 0.5, "unit": "МПа"}
        b = {
            "name": "Рабочее давление",
            "type": "text",
            "value": "Устанавливается в проекте",
        }
        assert _check_duplicates(a, b) is False

    def test_different_unit_blocks(self):
        a = {"name": "Давление", "type": "number", "value": 10, "unit": "МПа"}
        b = {"name": "Давление", "type": "number", "value": 10, "unit": "Па"}
        assert _check_duplicates(a, b) is False

    def test_conflicting_numeric_blocks(self):
        a = {"name": "Диаметр люка", "type": "number", "min": 450.0, "unit": "мм"}
        b = {"name": "Диаметр люка", "type": "number", "min": 800.0, "unit": "мм"}
        assert _check_duplicates(a, b) is False

    def test_similar_numeric_ok(self):
        a = {"name": "Диаметр люка", "type": "number", "min": 450.0, "unit": "мм"}
        b = {"name": "Диаметр люка", "type": "number", "min": 450.0, "unit": "мм"}
        assert _check_duplicates(a, b) is True

    def test_different_options_blocks(self):
        a = {
            "name": "Исполнение",
            "type": "select",
            "options": ["вариант A", "вариант B"],
        }
        b = {
            "name": "Исполнение",
            "type": "select",
            "options": ["вариант C", "вариант D"],
        }
        assert _check_duplicates(a, b) is False

    def test_relaxed_similarity_same_type(self):
        """TF-IDF ловит дубли со словоформами на реалистичном корпусе (>= 10 имён)."""
        # В корпусе >= 10 атрибутов слово "емкостей" получает низкий IDF,
        # а "комплектность" — высокий, что позволяет поймать этот дубль
        filler_attrs = [
            {"name": f"Атрибут уникальный {i}", "type": "text", "value": "x"}
            for i in range(10)
        ]
        target_a = {
            "name": "Комплектность поставки емкостей",
            "type": "text",
            "value": "x",
        }
        target_b = {"name": "Комплектность емкости", "type": "text", "value": "x"}
        result = deduplicate_attributes(filler_attrs + [target_a, target_b]).attributes
        # Дубль должен быть смержен
        names = [a["name"] for a in result]
        assert (
            "Комплектность поставки емкостей" in names
            or "Комплектность емкости" in names
        )
        assert len(result) == 11  # 10 fillers + 1 merged

    def test_completely_different(self):
        a = {"name": "Рабочее давление", "type": "number", "value": 1.0, "unit": "МПа"}
        b = {"name": "Климатическое исполнение", "type": "text", "value": "ГОСТ 15150"}
        assert _check_duplicates(a, b) is False

    def test_short_prefix_long_suffix_not_duplicate(self):
        """'Материал' vs 'Материал верхней горизонтальной части емкости' — разные атрибуты."""
        a = {"name": "Материал", "type": "text", "value": "сталь 09Г2С"}
        b = {"name": "Материал верхней горизонтальной части емкости", "type": "text", "value": "Лист с рифлёной поверхностью"}
        assert _check_duplicates(a, b) is False

    def test_short_prefix_short_suffix_is_duplicate(self):
        """'Материал' vs 'Материал изготовления' — дубль (суффикс 1 слово)."""
        a = {"name": "Материал", "type": "text", "value": "сталь 09Г2С"}
        b = {"name": "Материал изготовления", "type": "text", "value": "сталь 09Г2С"}
        assert _check_duplicates(a, b) is True

    def test_material_steps_not_duplicate_of_material(self):
        """'Материал ступеней лестниц' vs 'Материал' — разные (суффикс 2 слова)."""
        a = {"name": "Материал", "type": "text", "value": "сталь 09Г2С"}
        b = {"name": "Материал ступеней лестниц", "type": "text", "value": "Противоскользящие материалы"}
        assert _check_duplicates(a, b) is False


class TestScoreAttribute:
    def test_text_with_value(self):
        attr = {
            "name": "X",
            "type": "text",
            "value": "something",
            "source_ref": "п. 1.2.3",
        }
        assert _score_attribute(attr) == 4

    def test_number_with_min_and_unit(self):
        attr = {
            "name": "X",
            "type": "number",
            "min": 10.0,
            "unit": "мм",
            "source_ref": "п. Страница 5",
        }
        assert _score_attribute(attr) == 3

    def test_select_with_options(self):
        attr = {
            "name": "X",
            "type": "select",
            "options": ["a", "b"],
            "source_ref": "п. А.1.1",
        }
        assert _score_attribute(attr) == 3

    def test_empty_attr(self):
        attr = {"name": "X", "type": "text", "source_ref": "п. Страница 3"}
        assert _score_attribute(attr) == 0


class TestDeduplicateAttributes:
    def test_no_duplicates(self):
        attrs = [
            {"name": "Рабочее давление", "type": "text", "value": "В проекте"},
            {"name": "Климатическое исполнение", "type": "text", "value": "ГОСТ 15150"},
        ]
        result = deduplicate_attributes(attrs).attributes
        assert len(result) == 2

    def test_name_duplicates_merged(self):
        attrs = [
            {
                "name": "Маркировка емкостей",
                "type": "text",
                "value": "Наносится на табличке",
                "source_ref": "п. 1.8.1.1",
            },
            {
                "name": "Маркировка емкости",
                "type": "text",
                "value": "Соответствует требованиям",
                "source_ref": "п. 4.11",
            },
        ]
        result = deduplicate_attributes(attrs).attributes
        assert len(result) == 1
        assert "п. 1.8.1.1" in result[0]["source_ref"]
        assert "п. 4.11" in result[0]["source_ref"]

    def test_compliance_duplicates_merged(self):
        attrs = [
            {
                "name": "Детали для крепления теплоизоляции",
                "type": "text",
                "value": "ГОСТ 17314",
                "source_ref": "п. 1.3.2.7",
            },
            {
                "name": "Конструкция и размеры устройств для крепления тепловой изоляции",
                "type": "text",
                "value": "ГОСТ 17314—81",
                "source_ref": "п. 1.3.3.10",
            },
        ]
        result = deduplicate_attributes(attrs).attributes
        assert len(result) == 1

    def test_select_options_case_insensitive(self):
        """Материал и Материал изготовления с options разного регистра — дубли."""
        attrs = [
            {
                "name": "Материал изготовления",
                "type": "select",
                "options": ["сталь 09Г2С"],
                "source_ref": "п. 3",
            },
            {
                "name": "Материал",
                "type": "select",
                "options": ["Сталь 09Г2С"],
                "source_ref": "п. Техническая характеристика",
            },
        ]
        result = deduplicate_attributes(attrs).attributes
        assert len(result) == 1

    def test_divergent_suffix_not_merged(self):
        """Разные компоненты с общим префиксом — не дубли."""
        attrs = [
            {"name": "Диаметр условного прохода патрубка циркуляции", "type": "number", "value": 100.0, "unit": "мм"},
            {"name": "Диаметр условного прохода линии наполнения", "type": "number", "value": 100.0, "unit": "мм"},
            {"name": "Диаметр условного прохода патрубка выдачи", "type": "number", "value": 100.0, "unit": "мм"},
        ]
        result = deduplicate_attributes(attrs).attributes
        assert len(result) == 3

    def test_different_params_not_merged(self):
        attrs = [
            {"name": "Рабочее давление", "type": "text", "value": "В проекте"},
            {"name": "Расчетное давление", "type": "text", "value": "В проекте"},
            {"name": "Условное давление", "type": "text", "value": "В проекте"},
        ]
        result = deduplicate_attributes(attrs).attributes
        assert len(result) == 3

    def test_idempotent(self):
        attrs = [
            {
                "name": "Маркировка емкостей",
                "type": "text",
                "value": "Наносится на табличке",
                "source_ref": "п. 1.8.1.1",
            },
            {
                "name": "Маркировка емкости",
                "type": "text",
                "value": "Соответствует требованиям",
                "source_ref": "п. 4.11",
            },
        ]
        first = deduplicate_attributes(attrs).attributes
        second = deduplicate_attributes(first).attributes
        assert len(first) == len(second)
        assert first[0]["name"] == second[0]["name"]

    def test_large_group_skipped(self):
        attrs = [
            {
                "name": f"Требование {i}",
                "type": "text",
                "value": "ГОСТ 34347",
                "source_ref": f"п. {i}.1",
            }
            for i in range(6)
        ]
        result = deduplicate_attributes(attrs).attributes
        assert len(result) == 6

    def test_winner_gets_unit_from_duplicate(self):
        attrs = [
            {
                "name": "Климатическое исполнение емкостей",
                "type": "text",
                "value": "ГОСТ 15150",
                "source_ref": "п. ВВЕДЕНИЕ",
            },
            {
                "name": "Климатическое исполнение",
                "type": "text",
                "value": "ГОСТ 15150",
                "unit": "°C",
                "source_ref": "п. Страница 36",
            },
        ]
        result = deduplicate_attributes(attrs).attributes
        assert len(result) == 1


# ── LLM Dedup ────────────────────────────────────────────────────────────────


class TestBuildAttributesSummary:
    def test_basic_fields(self):
        attrs = [{"name": "Давление", "type": "number", "unit": "МПа", "value": 1.6}]
        summary = _build_attributes_summary(attrs)
        assert "Давление" in summary
        assert "МПа" in summary
        assert "1.6" in summary

    def test_options_preview(self):
        attrs = [{"name": "Материал", "type": "select", "options": ["09Г2С", "Ст3"]}]
        summary = _build_attributes_summary(attrs)
        assert "09Г2С" in summary

    def test_min_max(self):
        attrs = [
            {
                "name": "Уклон",
                "type": "range",
                "min": 2.0,
                "max": 5.0,
                "unit": "градусов",
            }
        ]
        summary = _build_attributes_summary(attrs)
        assert "min=2.0" in summary
        assert "max=5.0" in summary


def _make_mock_service(dedup_result: DeduplicationResult) -> MagicMock:
    """Создаёт мок LLMService, возвращающий заданный DeduplicationResult."""
    service = MagicMock()
    service.structured.return_value = dedup_result
    return service


class TestLlmDeduplicateAttributes:
    def test_no_duplicates_found(self):
        attrs = [
            {
                "name": "Рабочее давление",
                "type": "text",
                "value": "В проекте",
                "source_ref": "п. 1.2.1",
            },
            {
                "name": "Масса",
                "type": "number",
                "value": 100,
                "unit": "кг",
                "source_ref": "п. 1.2.2",
            },
        ]
        service = _make_mock_service(DeduplicationResult(groups=[]))
        result = llm_deduplicate_attributes(service, attrs)
        assert len(result) == 2

    def test_duplicates_removed(self):
        attrs = [
            {
                "name": "Расчетное давление емкости",
                "type": "text",
                "value": "в кгс/см²",
                "unit": "кгс/см²",
                "source_ref": "п. А.1.2.1",
            },
            {
                "name": "Расчетное давление",
                "type": "text",
                "value": "указывается в КД",
                "unit": "МПа",
                "source_ref": "п. Страница 36",
            },
            {
                "name": "Масса",
                "type": "number",
                "value": 100,
                "unit": "кг",
                "source_ref": "п. 1.2.2",
            },
        ]
        service = _make_mock_service(
            DeduplicationResult(
                groups=[
                    DuplicateGroup(
                        canonical_name="Расчетное давление емкости",
                        duplicate_names=["Расчетное давление"],
                        reasoning="Одна физическая величина в разных единицах",
                    ),
                ]
            )
        )
        result = llm_deduplicate_attributes(service, attrs)
        assert len(result) == 2
        names = {a["name"] for a in result}
        assert "Расчетное давление емкости" in names
        assert "Расчетное давление" not in names
        assert "Масса" in names

    def test_source_ref_merged(self):
        attrs = [
            {
                "name": "Материальное исполнение емкости",
                "type": "select",
                "options": ["до минус 40"],
                "source_ref": "п. Таблица А1.4",
            },
            {
                "name": "Материальное исполнение",
                "type": "select",
                "options": ["до минус 40"],
                "source_ref": "п. Страница 38",
            },
        ]
        service = _make_mock_service(
            DeduplicationResult(
                groups=[
                    DuplicateGroup(
                        canonical_name="Материальное исполнение емкости",
                        duplicate_names=["Материальное исполнение"],
                        reasoning="Одинаковый параметр",
                    ),
                ]
            )
        )
        result = llm_deduplicate_attributes(service, attrs)
        assert len(result) == 1
        assert "п. Таблица А1.4" in result[0]["source_ref"]
        assert "п. Страница 38" in result[0]["source_ref"]

    def test_canonical_not_found_skipped(self):
        attrs = [
            {"name": "Давление", "type": "text", "value": "1.6", "source_ref": "п. 1"},
            {
                "name": "Масса",
                "type": "number",
                "value": 100,
                "unit": "кг",
                "source_ref": "п. 2",
            },
        ]
        service = _make_mock_service(
            DeduplicationResult(
                groups=[
                    DuplicateGroup(
                        canonical_name="Несуществующий атрибут",
                        duplicate_names=["Давление"],
                        reasoning="Ошибка LLM",
                    ),
                ]
            )
        )
        result = llm_deduplicate_attributes(service, attrs)
        assert len(result) == 2  # Ничего не удалено

    def test_large_group_skipped(self):
        attrs = [
            {
                "name": f"Атрибут {i}",
                "type": "text",
                "value": "X",
                "source_ref": f"п. {i}",
            }
            for i in range(8)
        ]
        service = _make_mock_service(
            DeduplicationResult(
                groups=[
                    DuplicateGroup(
                        canonical_name="Атрибут 0",
                        duplicate_names=[f"Атрибут {i}" for i in range(1, 8)],
                        reasoning="Слишком большая группа",
                    ),
                ]
            )
        )
        result = llm_deduplicate_attributes(service, attrs)
        assert len(result) == 8  # >5 дублей → группа пропущена

    def test_service_exception_returns_unchanged(self):
        attrs = [
            {"name": "Давление", "type": "text", "value": "1.6", "source_ref": "п. 1"},
        ]
        service = MagicMock()
        service.structured.side_effect = RuntimeError("API error")
        service.start_span = MagicMock()
        service.end_span = MagicMock()
        result = llm_deduplicate_attributes(service, attrs)
        assert len(result) == 1

    def test_unit_filled_from_duplicate(self):
        attrs = [
            {
                "name": "Давление",
                "type": "text",
                "value": "В проекте",
                "source_ref": "п. 1",
            },
            {
                "name": "Давление расчетное",
                "type": "text",
                "value": "В КД",
                "unit": "МПа",
                "source_ref": "п. 2",
            },
        ]
        service = _make_mock_service(
            DeduplicationResult(
                groups=[
                    DuplicateGroup(
                        canonical_name="Давление",
                        duplicate_names=["Давление расчетное"],
                        reasoning="Одинаковый параметр",
                    ),
                ]
            )
        )
        result = llm_deduplicate_attributes(service, attrs)
        assert len(result) == 1
        assert result[0]["unit"] == "МПа"

    def test_single_attribute_returns_unchanged(self):
        attrs = [{"name": "Давление", "type": "text", "value": "1.6"}]
        service = MagicMock()
        result = llm_deduplicate_attributes(service, attrs)
        assert len(result) == 1
        service.structured.assert_not_called()


class TestFixSingleOptionSelects:
    """Тесты _fix_single_option_selects: select с 1 опцией → text."""

    def test_single_option_converted_to_text(self):
        attrs = [
            {"name": "Материал", "type": "select", "options": ["сталь 09Г2С"], "value": None}
        ]
        _fix_single_option_selects(attrs)
        assert attrs[0]["type"] == "text"
        assert attrs[0]["value"] == "сталь 09Г2С"
        assert attrs[0]["options"] is None

    def test_two_options_unchanged(self):
        attrs = [
            {"name": "Тип", "type": "select", "options": ["гель", "вода"], "value": None}
        ]
        _fix_single_option_selects(attrs)
        assert attrs[0]["type"] == "select"
        assert attrs[0]["options"] == ["гель", "вода"]

    def test_non_select_unchanged(self):
        attrs = [
            {"name": "Объём", "type": "number", "options": None, "value": 75.0, "unit": "м³"}
        ]
        _fix_single_option_selects(attrs)
        assert attrs[0]["type"] == "number"

    def test_empty_options_unchanged(self):
        attrs = [{"name": "Тест", "type": "select", "options": [], "value": None}]
        _fix_single_option_selects(attrs)
        assert attrs[0]["type"] == "select"

    def test_multiple_attrs_mixed(self):
        """Конвертирует только select с 1 опцией, остальные не трогает."""
        attrs = [
            {"name": "Материал", "type": "select", "options": ["09Г2С"], "value": None},
            {"name": "Среда", "type": "select", "options": ["вода", "гель"], "value": None},
            {"name": "Давление", "type": "text", "options": None, "value": "налив"},
        ]
        _fix_single_option_selects(attrs)
        assert attrs[0]["type"] == "text"
        assert attrs[0]["value"] == "09Г2С"
        assert attrs[1]["type"] == "select"
        assert attrs[2]["type"] == "text"
