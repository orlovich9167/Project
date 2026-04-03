# tests/test_smoke_api.py
"""Smoke: реальный вызов polza.ai + trace в Langfuse.
Запуск: uv run pytest tests/test_smoke_api.py -v -m smoke
"""

import pytest
from pathlib import Path
from pydantic import BaseModel

pytestmark = pytest.mark.smoke


class SimpleExtract(BaseModel):
    name: str
    value: float


def test_smoke_completion():
    from src.config import load_config
    from src.llm_service import LLMService

    config = load_config(Path("config.yaml"))
    service = LLMService(config)
    service.start_trace("smoke-completion")
    result = service.completion(
        stage="extraction_primary",
        messages=[{"role": "user", "content": "Ответь одним словом: привет"}],
    )
    assert len(result.choices[0].message.content) > 0
    service.flush()


def test_smoke_structured():
    from src.config import load_config
    from src.llm_service import LLMService

    config = load_config(Path("config.yaml"))
    service = LLMService(config)
    service.start_trace("smoke-structured")
    result = service.structured(
        stage="extraction_primary",
        response_model=SimpleExtract,
        messages=[{"role": "user", "content": "Манометр КМ-22Р, давление 0.25 МПа"}],
    )
    assert isinstance(result, SimpleExtract)
    service.flush()
