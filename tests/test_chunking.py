# tests/test_chunking.py
from src.chunking import (
    DocumentSection,
    DocumentSegmentation,
    build_page_chunks,
    build_semantic_chunks,
)


def test_single_page():
    pages = {1: "Hello world"}
    chunks = build_page_chunks(pages, chunk_max_chars=5000)
    assert len(chunks) == 1
    assert chunks[0].page_numbers == [1]
    assert "Hello world" in chunks[0].text


def test_all_fit_in_one_chunk():
    pages = {1: "Page one", 2: "Page two", 3: "Page three"}
    chunks = build_page_chunks(pages, chunk_max_chars=5000)
    assert len(chunks) == 1
    assert chunks[0].page_numbers == [1, 2, 3]


def test_splits_correctly():
    pages = {1: "A" * 100, 2: "B" * 100, 3: "C" * 100}
    # Каждая отформатированная страница ~120 символов (с заголовком)
    # Лимит 250 — поместятся 2 страницы, третья в отдельный чанк
    chunks = build_page_chunks(pages, chunk_max_chars=250)
    assert len(chunks) == 2
    assert 1 in chunks[0].page_numbers
    assert 2 in chunks[0].page_numbers
    assert chunks[1].page_numbers == [3]


def test_empty_pages_skipped():
    pages = {1: "Content", 2: "", 3: "   ", 4: "More content"}
    chunks = build_page_chunks(pages, chunk_max_chars=5000)
    assert len(chunks) == 1
    all_page_numbers = chunks[0].page_numbers
    assert 2 not in all_page_numbers
    assert 3 not in all_page_numbers
    assert 1 in all_page_numbers
    assert 4 in all_page_numbers


def test_page_subset():
    pages = {1: "A", 2: "B", 3: "C", 4: "D"}
    chunks = build_page_chunks(pages, chunk_max_chars=5000, page_subset=[2, 4])
    assert len(chunks) == 1
    assert chunks[0].page_numbers == [2, 4]
    assert "A" not in chunks[0].text
    assert "C" not in chunks[0].text


def test_oversized_page_not_truncated():
    huge_text = "X" * 20000
    pages = {1: huge_text}
    chunks = build_page_chunks(pages, chunk_max_chars=5000)
    assert len(chunks) == 1
    assert huge_text in chunks[0].text


def test_preserves_page_order():
    pages = {5: "E", 1: "A", 3: "C"}
    chunks = build_page_chunks(pages, chunk_max_chars=5000)
    assert chunks[0].page_numbers == [1, 3, 5]


def test_empty_document():
    pages = {1: "", 2: "  "}
    chunks = build_page_chunks(pages, chunk_max_chars=5000)
    assert chunks == []


def test_missing_pages_in_subset_ignored():
    pages = {1: "A", 3: "C"}
    chunks = build_page_chunks(pages, chunk_max_chars=5000, page_subset=[1, 2, 3])
    assert len(chunks) == 1
    assert chunks[0].page_numbers == [1, 3]


# ── DocumentSection / DocumentSegmentation ─────────────────────────────────


def test_document_section_creation():
    """DocumentSection создаётся с обязательными полями."""
    section = DocumentSection(
        title="Технические характеристики",
        page_numbers=[2],
        start_marker="Рабочее положение",
        description="Таблица с параметрами",
    )
    assert section.title == "Технические характеристики"
    assert section.page_numbers == [2]
    assert section.start_marker == "Рабочее положение"


def test_document_segmentation_creation():
    """DocumentSegmentation содержит summary и список секций."""
    seg = DocumentSegmentation(
        summary="ТЗ на ёмкость 75м3",
        sections=[
            DocumentSection(
                title="Назначение",
                page_numbers=[1],
                start_marker="Изделие предназначено",
                description="Описание назначения",
            ),
        ],
    )
    assert seg.summary == "ТЗ на ёмкость 75м3"
    assert len(seg.sections) == 1


# ── build_semantic_chunks ──────────────────────────────────────────────────


def test_semantic_chunks_basic():
    """Каждая секция становится отдельным чанком с преамбулой."""
    pages = {
        1: "Титульная страница\nТехнические условия на ёмкость вертикальную стальную объёмом 75 м3 для хранения жидкостей при ГРП",
        2: "Рабочее положение Вертикальное\nОбъём 75 м3\nТемпература от минус 40 до плюс 40 градусов Цельсия\nДавление рабочее 1.6 МПа",
        3: "Изделие состоит из ёмкости цилиндрической, рамы опорной, лестницы с площадкой обслуживания и комплекта арматуры запорной",
    }
    segmentation = DocumentSegmentation(
        summary="ТЗ на ёмкость 75м3",
        sections=[
            DocumentSection(
                title="Титульная страница",
                page_numbers=[1],
                start_marker="Титульная",
                description="Титульный лист",
            ),
            DocumentSection(
                title="Технические характеристики",
                page_numbers=[2],
                start_marker="Рабочее положение",
                description="Таблица параметров",
            ),
            DocumentSection(
                title="Состав изделия",
                page_numbers=[3],
                start_marker="Изделие состоит",
                description="Перечень составных частей",
            ),
        ],
    )
    chunks = build_semantic_chunks(pages, segmentation, chunk_max_chars=50000)
    assert len(chunks) == 3
    assert "[Документ: ТЗ на ёмкость 75м3]" in chunks[0].text
    assert "[Секция: Титульная страница — Титульный лист]" in chunks[0].text
    assert "[Секция: Технические характеристики — Таблица параметров]" in chunks[1].text
    assert "Рабочее положение" in chunks[1].text
    assert chunks[1].page_numbers == [2]


def test_semantic_chunks_shared_page_split_by_marker():
    """Две секции на одной странице разрезаются по start_marker."""
    pages = {
        2: "Объём 75 м3\nТемпература от минус 40 до плюс 40 градусов Цельсия\nДавление рабочее 1.6 МПа\nМасса не более 5000 кг\nСостав изделия\nЁмкость цилиндрическая вертикальная, рама опорная, лестница с площадкой обслуживания, комплект арматуры",
    }
    segmentation = DocumentSegmentation(
        summary="ТЗ на ёмкость",
        sections=[
            DocumentSection(
                title="Характеристики",
                page_numbers=[2],
                start_marker="Объём 75",
                description="Параметры",
            ),
            DocumentSection(
                title="Состав",
                page_numbers=[2],
                start_marker="Состав изделия",
                description="Части",
            ),
        ],
    )
    chunks = build_semantic_chunks(pages, segmentation, chunk_max_chars=50000)
    assert len(chunks) == 2
    # Первый чанк: текст до "Состав изделия"
    assert "Объём 75" in chunks[0].text
    assert "Ёмкость цилиндрическая" not in chunks[0].text
    # Второй чанк: текст начиная с "Состав изделия"
    assert "Состав изделия" in chunks[1].text
    assert "Ёмкость цилиндрическая" in chunks[1].text


def test_semantic_chunks_marker_not_found_fallback():
    """Если start_marker не найден — отдаём полный текст страницы."""
    pages = {
        2: "Объём 75 м3\nТемпература -40",
    }
    segmentation = DocumentSegmentation(
        summary="ТЗ",
        sections=[
            DocumentSection(
                title="Характеристики",
                page_numbers=[2],
                start_marker="НЕСУЩЕСТВУЮЩИЙ МАРКЕР",
                description="Параметры",
            ),
        ],
    )
    chunks = build_semantic_chunks(pages, segmentation, chunk_max_chars=50000)
    assert len(chunks) == 1
    assert "Объём 75" in chunks[0].text


def test_semantic_chunks_large_section_split_by_pages():
    """Секция больше chunk_max_chars разбивается по страницам внутри."""
    pages = {
        1: "A" * 200,
        2: "B" * 200,
    }
    segmentation = DocumentSegmentation(
        summary="Док",
        sections=[
            DocumentSection(
                title="Большая секция",
                page_numbers=[1, 2],
                start_marker="A",
                description="Много текста",
            ),
        ],
    )
    # Лимит маленький — каждая страница в свой чанк
    chunks = build_semantic_chunks(pages, segmentation, chunk_max_chars=250)
    assert len(chunks) == 2
    assert chunks[0].page_numbers == [1]
    assert chunks[1].page_numbers == [2]
    # Преамбула есть в обоих
    assert "[Документ: Док]" in chunks[0].text
    assert "[Документ: Док]" in chunks[1].text


def test_semantic_chunks_small_section_merged():
    """Маленькая секция (<100 символов) склеивается с предыдущей."""
    pages = {
        1: "Назначение\nХранение жидкостей для ГРП операций на нефтяных скважинах. Применяется широко.",
        2: "Тип\nA",  # Короткая секция
        3: "Описание\nПодробное описание конструкции вертикальной ёмкости с пониженным центром тяжести.",
    }
    segmentation = DocumentSegmentation(
        summary="Док",
        sections=[
            DocumentSection(
                title="Назначение",
                page_numbers=[1],
                start_marker="Назначение",
                description="Назначение",
            ),
            DocumentSection(
                title="Тип",
                page_numbers=[2],
                start_marker="Тип",
                description="Тип",
            ),
            DocumentSection(
                title="Описание",
                page_numbers=[3],
                start_marker="Описание",
                description="Описание конструкции",
            ),
        ],
    )
    chunks = build_semantic_chunks(pages, segmentation, chunk_max_chars=50000)
    # Секция "Тип" слишком короткая — склеивается с "Назначение"
    assert len(chunks) == 2
    assert "Тип" in chunks[0].text
    assert "Описание" in chunks[1].text


def test_semantic_chunks_empty_pages_skipped():
    """Пустые страницы в секции пропускаются."""
    pages = {
        1: "Контент",
        2: "",
        3: "   ",
    }
    segmentation = DocumentSegmentation(
        summary="Док",
        sections=[
            DocumentSection(
                title="Секция",
                page_numbers=[1, 2, 3],
                start_marker="Контент",
                description="Описание",
            ),
        ],
    )
    chunks = build_semantic_chunks(pages, segmentation, chunk_max_chars=50000)
    assert len(chunks) == 1
    assert "Контент" in chunks[0].text
    assert chunks[0].page_numbers == [1]
