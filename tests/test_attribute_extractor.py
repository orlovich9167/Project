# tests/test_attribute_extractor.py


def test_slugify():
    from src.extraction.models import slugify

    assert slugify("Диаметр корпуса") == "diametr_korpusa"
    assert slugify("Класс точности") == "klass_tochnosti"


def test_build_extraction_model_type_based():
    from src.extraction.models import build_extraction_model

    attrs = [
        {"name": "Тип прибора", "type": "select", "options": ["Манометр", "Напоромер"]},
        {
            "name": "Диапазон измерения",
            "type": "range",
            "min": 0,
            "max": 0.25,
            "unit": "МПа",
        },
        {
            "name": "Измеряемая среда",
            "type": "multiSelect",
            "options": ["Газ", "Жидкость"],
        },
        {"name": "Производитель", "type": "text", "value": "Росма"},
        {"name": "Диаметр штуцера", "type": "number", "value": 20, "unit": "мм"},
    ]
    Model = build_extraction_model(attrs)
    fields = set(Model.model_fields.keys())
    # select → slug
    assert "tip_pribora" in fields
    # range → _min, _max, _unit
    assert "diapazon_izmereniya_min" in fields
    assert "diapazon_izmereniya_max" in fields
    assert "diapazon_izmereniya_unit" in fields
    # multiSelect → _list
    assert "izmeryaemaya_sreda_list" in fields
    # text → slug
    assert "proizvoditel" in fields
    # number → _values, _unit
    assert "diametr_shtutsera_values" in fields
    assert "diametr_shtutsera_unit" in fields
    # meta
    assert "extraction_confidence" in fields


def test_build_extraction_model_slug_collision_type_based():
    from src.extraction.models import build_extraction_model

    attrs = [
        {
            "name": "Диаметр корпуса (внешний)",
            "type": "number",
            "value": 100,
            "unit": "мм",
        },
        {
            "name": "Диаметр корпуса, внешний",
            "type": "number",
            "value": 80,
            "unit": "мм",
        },
    ]
    Model = build_extraction_model(attrs)
    fields = set(Model.model_fields.keys())
    values_fields = [f for f in fields if f.endswith("_values")]
    assert len(values_fields) == 2


ATTRS_FIXTURE = [
    {"name": "Давление", "type": "range", "min": 0, "max": 0.25, "unit": "МПа"},
    {"name": "Материал", "type": "multiSelect", "options": ["Сталь", "Латунь"]},
    {"name": "Резьба", "type": "select", "options": ["M20x1.5", "G1/2"]},
]


def test_merge_none_vs_value():
    from src.extraction.extract import _merge_extractions

    partial_a = {
        "davlenie_min": None,
        "davlenie_max": None,
        "davlenie_unit": None,
        "material_list": ["сталь"],
        "rezba": None,
        "extraction_confidence": "medium",
        "uncertain_fields": [],
    }
    partial_b = {
        "davlenie_min": 0.0,
        "davlenie_max": 0.25,
        "davlenie_unit": "МПа",
        "material_list": None,
        "rezba": "M20x1.5",
        "extraction_confidence": "high",
        "uncertain_fields": [],
    }
    merged = _merge_extractions(
        [partial_a, partial_b], ATTRS_FIXTURE
    )
    assert merged["davlenie_min"] == 0.0
    assert merged["davlenie_max"] == 0.25
    assert merged["davlenie_unit"] == "МПа"
    assert merged["material_list"] == ["сталь"]
    assert merged["rezba"] == "M20x1.5"
    assert merged["extraction_confidence"] == "high"


def test_merge_conflict_by_confidence():
    from src.extraction.extract import _merge_extractions

    partial_low = {
        "davlenie_min": 0.0,
        "davlenie_max": 0.16,
        "davlenie_unit": "кПа",
        "material_list": None,
        "rezba": None,
        "extraction_confidence": "low",
        "uncertain_fields": [],
    }
    partial_high = {
        "davlenie_min": 0.0,
        "davlenie_max": 0.25,
        "davlenie_unit": "МПа",
        "material_list": None,
        "rezba": None,
        "extraction_confidence": "high",
        "uncertain_fields": [],
    }
    merged = _merge_extractions(
        [partial_low, partial_high], ATTRS_FIXTURE
    )
    assert merged["davlenie_max"] == 0.25
    assert merged["davlenie_unit"] == "МПа"


def test_merge_range_group_coherence():
    """min, max и unit всегда из одного источника."""
    from src.extraction.extract import _merge_extractions

    partial_a = {
        "davlenie_min": 0.0,
        "davlenie_max": 250.0,
        "davlenie_unit": "кПа",
        "material_list": None,
        "rezba": None,
        "extraction_confidence": "medium",
        "uncertain_fields": [],
    }
    partial_b = {
        "davlenie_min": 0.0,
        "davlenie_max": 0.25,
        "davlenie_unit": "МПа",
        "material_list": None,
        "rezba": None,
        "extraction_confidence": "high",
        "uncertain_fields": [],
    }
    merged = _merge_extractions(
        [partial_a, partial_b], ATTRS_FIXTURE
    )
    assert merged["davlenie_max"] == 0.25
    assert merged["davlenie_unit"] == "МПа"


def test_merge_list_union():
    from src.extraction.extract import _merge_extractions

    partial_a = {
        "davlenie_min": None,
        "davlenie_max": None,
        "davlenie_unit": None,
        "material_list": ["сталь 12Х18Н10Т"],
        "rezba": None,
        "extraction_confidence": "high",
        "uncertain_fields": [],
    }
    partial_b = {
        "davlenie_min": None,
        "davlenie_max": None,
        "davlenie_unit": None,
        "material_list": ["сталь 12Х18Н10Т", "латунь Л63"],
        "rezba": None,
        "extraction_confidence": "medium",
        "uncertain_fields": [],
    }
    merged = _merge_extractions(
        [partial_a, partial_b], ATTRS_FIXTURE
    )
    assert merged["material_list"] == ["сталь 12Х18Н10Т", "латунь Л63"]


def test_merge_uncertain_fields_resolved():
    from src.extraction.extract import _merge_extractions

    partial_a = {
        "davlenie_min": None,
        "davlenie_max": None,
        "davlenie_unit": None,
        "material_list": None,
        "rezba": None,
        "extraction_confidence": "low",
        "uncertain_fields": ["Давление", "Материал"],
    }
    partial_b = {
        "davlenie_min": 0.0,
        "davlenie_max": 0.25,
        "davlenie_unit": "МПа",
        "material_list": None,
        "rezba": None,
        "extraction_confidence": "high",
        "uncertain_fields": [],
    }
    merged = _merge_extractions(
        [partial_a, partial_b], ATTRS_FIXTURE
    )
    assert "Давление" not in merged["uncertain_fields"]
    assert "Материал" in merged["uncertain_fields"]


def test_validate_evidence_correct_page():
    """Quote найден на заявленной странице — verified=True, page не меняется."""
    from src.extraction.verify import _validate_source_evidence

    pages = {
        1: "Масса прибора не более 0.5 кг",
        2: "Диапазон измерения от 0 до 0.25 МПа",
    }
    evidence = {
        "massa_values": {"page": 1, "quote": "Масса прибора не более 0.5 кг"},
    }
    result = _validate_source_evidence(evidence, pages)
    assert result["massa_values"]["verified"] is True
    assert result["massa_values"]["page"] == 1


def test_validate_evidence_wrong_page_fixed():
    """Quote не на заявленной странице, но найден на другой — page исправлен."""
    from src.extraction.verify import _validate_source_evidence

    pages = {
        1: "Общие сведения о приборе",
        2: "Масса прибора не более 0.5 кг",
    }
    evidence = {
        "massa_values": {"page": 1, "quote": "Масса прибора не более 0.5 кг"},
    }
    result = _validate_source_evidence(evidence, pages)
    assert result["massa_values"]["verified"] is True
    assert result["massa_values"]["page"] == 2


def test_validate_evidence_not_found():
    """Quote нет нигде в документе — verified=False."""
    from src.extraction.verify import _validate_source_evidence

    pages = {
        1: "Общие сведения о приборе",
        2: "Диапазон измерения от 0 до 0.25 МПа",
    }
    evidence = {
        "massa_values": {"page": 1, "quote": "Масса прибора не более 0.5 кг"},
    }
    result = _validate_source_evidence(evidence, pages)
    assert result["massa_values"]["verified"] is False
    assert result["massa_values"]["page"] == 1


def test_validate_evidence_whitespace_normalization():
    """Лишние пробелы/переносы строк — нормализуются, verified=True."""
    from src.extraction.verify import _validate_source_evidence

    pages = {
        1: "Масса   прибора\nне  более   0.5 кг",
    }
    evidence = {
        "massa_values": {"page": 1, "quote": "Масса прибора не более 0.5 кг"},
    }
    result = _validate_source_evidence(evidence, pages)
    assert result["massa_values"]["verified"] is True


def test_validate_evidence_case_insensitive():
    """Разный регистр — verified=True."""
    from src.extraction.verify import _validate_source_evidence

    pages = {
        1: "МАССА ПРИБОРА НЕ БОЛЕЕ 0.5 КГ",
    }
    evidence = {
        "massa_values": {"page": 1, "quote": "Масса прибора не более 0.5 кг"},
    }
    result = _validate_source_evidence(evidence, pages)
    assert result["massa_values"]["verified"] is True
