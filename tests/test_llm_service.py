# tests/test_llm_service.py
from unittest.mock import patch, MagicMock
from pathlib import Path
from pydantic import BaseModel


def _mock_langfuse():
    """Мок Langfuse чтобы тесты не требовали реальных ключей."""
    mock = MagicMock()
    root_span = MagicMock()
    root_span.start_span.return_value = MagicMock()
    root_span.start_observation.return_value = MagicMock()
    mock.start_span.return_value = root_span
    context_manager = MagicMock()
    context_manager.__enter__ = MagicMock(return_value=root_span)
    context_manager.__exit__ = MagicMock(return_value=False)
    mock.start_as_current_span.return_value = context_manager
    return mock


def _make_service():
    """Создаёт LLMService с замоканным Langfuse."""
    from src.config import load_config
    from src.llm_service import LLMService

    config = load_config(Path("config.yaml"))
    with patch("src.llm_service.Langfuse", return_value=_mock_langfuse()):
        service = LLMService(config)
    return service


def test_llm_service_initializes():
    service = _make_service()
    assert service.config is not None
    assert service.instructor_client is not None


def test_llm_service_structured_returns_pydantic():
    class TestModel(BaseModel):
        name: str
        value: int

    service = _make_service()
    service.start_trace("test-trace")

    with patch.object(
        service.instructor_client.chat.completions, "create"
    ) as mock_create:
        mock_create.return_value = TestModel(name="test", value=42)
        result = service.structured(
            stage="extraction_primary",
            response_model=TestModel,
            messages=[{"role": "user", "content": "test"}],
        )
        assert isinstance(result, TestModel)
        assert result.name == "test"
