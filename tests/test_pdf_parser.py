# tests/test_pdf_parser.py
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

PASSPORTS = Path("passports")


def test_classify_page():
    from src.parsing.text import classify_page
    import fitz

    pdf = PASSPORTS / "km (1).pdf"
    if not pdf.exists():
        pytest.skip("No test PDF")
    doc = fitz.open(str(pdf))
    assert classify_page(doc[0]) in ("pymupdf", "ocr")
    doc.close()


def test_classify_page_uses_image_coverage():
    """Страница с большим изображением должна уйти на OCR даже при наличии текста."""
    from src.parsing.text import classify_page, _image_coverage_ratio
    import fitz

    pdf = PASSPORTS / "km (1).pdf"
    if not pdf.exists():
        pytest.skip("No test PDF")
    doc = fitz.open(str(pdf))
    page = doc[0]
    ratio = _image_coverage_ratio(page)
    result = classify_page(page)
    # born-digital с мелкими логотипами → pymupdf
    if ratio < 0.4:
        assert result == "pymupdf"
    else:
        assert result == "ocr"
    doc.close()


def test_image_coverage_ratio_returns_float():
    from src.parsing.text import _image_coverage_ratio
    import fitz

    pdf = PASSPORTS / "km (1).pdf"
    if not pdf.exists():
        pytest.skip("No test PDF")
    doc = fitz.open(str(pdf))
    ratio = _image_coverage_ratio(doc[0])
    assert 0.0 <= ratio <= 1.0
    doc.close()


def test_parse_pdf_local():
    from src.parsing.text import parse_pdf_local

    pdf = PASSPORTS / "km (1).pdf"
    if not pdf.exists():
        pytest.skip("No test PDF")
    result = parse_pdf_local(pdf)
    assert result["page_count"] > 0
    assert len(result["full_text"]) > 100
    assert "pages" in result
    assert "needs_ocr_pages" in result


def test_ocr_pages_vision_mock():
    from src.parsing.ocr import _ocr_pages_vision
    from src.config import load_config
    from src.llm_service import LLMService

    pdf = PASSPORTS / "km (1).pdf"
    if not pdf.exists():
        pytest.skip("No test PDF")
    config = load_config(Path("config.yaml"))
    with patch("src.llm_service.Langfuse", return_value=MagicMock()):
        service = LLMService(config)
    service.start_trace("test-ocr")
    mock_result = MagicMock(
        choices=[MagicMock(message=MagicMock(content="OCR текст страницы 1"))]
    )
    with patch.object(service, "completion", return_value=mock_result):
        result = _ocr_pages_vision(service, pdf, [1])
        assert result[1] == "OCR текст страницы 1"


def test_parse_pdf_full_mock():
    from src.parsing.ocr import parse_pdf
    from src.config import load_config
    from src.llm_service import LLMService

    config = load_config(Path("config.yaml"))
    with patch("src.llm_service.Langfuse", return_value=MagicMock()):
        service = LLMService(config)
    service.start_trace("test-parse")
    pdf = PASSPORTS / "km (1).pdf"
    if not pdf.exists():
        pytest.skip("No test PDF")
    mock_ocr_result = {1: "OCR текст"}
    with patch("src.parsing.ocr._ocr_pages_vision", return_value=mock_ocr_result):
        result = parse_pdf(service, pdf)
        assert len(result["full_text"]) > 0
