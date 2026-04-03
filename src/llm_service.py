# src/llm_service.py
from __future__ import annotations

import logging
from typing import Any, TypeVar

import instructor
import litellm
from langfuse import Langfuse
from pydantic import BaseModel

from src.config import Config

logger = logging.getLogger(__name__)


class LLMService:
    """Единая точка для всех LLM-вызовов с мониторингом Langfuse.

    Все вызовы к LLM (completion, structured) проходят через этот сервис,
    который автоматически:
    - выбирает модель по имени этапа pipeline (stage) из config.yaml
    - направляет запросы через LiteLLM → polza.ai
    - записывает иерархию вызовов в Langfuse для observability

    current_trace — корневой span сессии (одна позиция = один trace).
    _span_stack — стек вложенных span-ов. start_span() добавляет уровень,
    end_span() снимает. Новые span-ы и generation-ы автоматически
    становятся потомками вершины стека (или корня, если стек пуст).
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self.langfuse = Langfuse(
            public_key=config.langfuse.public_key,
            secret_key=config.langfuse.secret_key,
            host=config.langfuse.host,
        )
        # instructor оборачивает litellm.completion для structured output (Pydantic)
        self.instructor_client = instructor.from_litellm(
            litellm.completion, mode=instructor.Mode.JSON
        )
        # Корневой span текущей сессии трейсинга. None до вызова start_trace().
        self.current_trace: Any | None = None
        # Стек открытых вложенных span-ов для построения иерархии в Langfuse.
        self._span_stack: list[Any] = []

    def get_model(self, stage: str) -> str:
        """Возвращает имя модели для этапа pipeline (например, 'openai/gpt-4o-mini')."""
        return self.config.models[stage].model

    def get_temperature(self, stage: str) -> float | None:
        """Возвращает temperature для этапа pipeline. None = дефолт модели."""
        return self.config.models[stage].temperature

    def _stage_params(self, stage: str) -> dict[str, Any]:
        """Общие параметры LLM-вызова для stage."""
        params: dict[str, Any] = {
            "model": self.get_model(stage),
            "api_base": self.config.llm.api_base,
            "api_key": self.config.llm.api_key,
            "timeout": self.config.llm.default_timeout,
        }

        temperature = self.get_temperature(stage)
        if temperature is not None:
            params["temperature"] = temperature

        return params

    def _parent(self) -> Any:
        """Определяет родителя для нового span/generation.

        Если стек не пуст — родитель = вершина стека (последний открытый span).
        Если стек пуст — родитель = корневой trace.
        """
        parent = self._span_stack[-1] if self._span_stack else self.current_trace
        if parent is None:
            raise RuntimeError("start_trace() must be called before LLM operations")
        return parent

    def start_trace(self, name: str, metadata: dict[str, Any] | None = None) -> Any:
        """Создаёт корневой trace сессии. Вызывается один раз на позицию.

        Использует start_span с явным trace_id вместо start_as_current_span,
        чтобы избежать привязки к OTel contextvars (ломается при asyncio.to_thread).
        """
        self._trace_id = Langfuse.create_trace_id()
        self.current_trace = self.langfuse.start_span(
            trace_context={"trace_id": self._trace_id},
            name=name,
            metadata=metadata or {},
        )
        self._span_stack = []
        return self.current_trace

    def start_span(self, name: str, **kwargs: Any) -> Any:
        """Открывает вложенный span — потомок текущей вершины стека."""
        parent = self._parent()
        span = parent.start_span(name=name, **kwargs)
        self._span_stack.append(span)
        return span

    def end_span(self, output: Any = None) -> None:
        """Закрывает последний открытый span и снимает его со стека."""
        if self._span_stack:
            span = self._span_stack.pop()
            if output is not None:
                span.update(output=output)
            span.end()

    def completion(
        self, stage: str, messages: list[dict[str, Any]], **kwargs: Any
    ) -> Any:
        """Свободный LLM-вызов (без structured output). Используется для OCR, простых запросов.

        Создаёт generation в Langfuse, отправляет запрос через litellm.completion,
        записывает результат или ошибку.
        """
        params = self._stage_params(stage)
        parent = self._parent()
        generation = parent.start_observation(
            name=stage, as_type="generation", model=params["model"], input=messages
        )
        try:
            result = litellm.completion(
                messages=messages,
                **params,
                **kwargs,
            )
            generation.update(output=result.choices[0].message.content)
            generation.end()
            return result
        except Exception as e:
            generation.update(output=str(e), level="ERROR")
            generation.end()
            raise

    _T = TypeVar("_T", bound=BaseModel)

    def structured(
        self,
        stage: str,
        response_model: type[_T],
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> _T:
        """LLM-вызов с гарантированным structured output (Pydantic-модель).

        Используется для извлечения атрибутов, обогащения схемы, LLM-judge.
        instructor автоматически валидирует и ретраит при невалидном ответе.
        """
        params = self._stage_params(stage)
        parent = self._parent()
        generation = parent.start_observation(
            name=stage, as_type="generation", model=params["model"], input=messages
        )
        try:
            result = self.instructor_client.chat.completions.create(
                response_model=response_model,
                messages=messages,
                max_retries=self.config.llm.default_max_retries,
                **params,
                **kwargs,
            )
            generation.update(output=result.model_dump())
            generation.end()
            return result
        except Exception as e:
            generation.update(output=str(e), level="ERROR")
            generation.end()
            raise

    def end_trace(self, output: Any = None) -> None:
        """Закрывает корневой trace."""
        if self.current_trace is not None:
            if output is not None:
                self.current_trace.update(output=output)
            self.current_trace.end()
            self.current_trace = None

    def flush(self) -> None:
        """Отправляет накопленные данные трейсинга в Langfuse. Вызывать в конце сессии."""
        self.langfuse.flush()
