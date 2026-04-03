"""Async task runner: параллельная обработка паспортов."""

import asyncio
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from src.extraction import extract_attributes_chunked
from src.config import Config
from src.llm_service import LLMService

from src.parsing import parse_pdf
from src.pipeline import _format_required_value, _match_attribute, _recalculate_scores
from src.report_generator import generate_report

logger = logging.getLogger(__name__)

# task_id → threading.Event для отмены обработки
_cancel_events: dict[int, threading.Event] = {}


class TaskCancelledError(Exception):
    """Задача отменена пользователем."""


def _public_trace_url(service: "LLMService") -> str | None:
    """Формирует trace URL с публичным хостом Langfuse (если задан)."""
    url = service.langfuse.get_trace_url(trace_id=service._trace_id)
    if not url:
        return None
    public_host = os.environ.get("LANGFUSE_PUBLIC_URL")
    if public_host:
        internal_host = service.config.langfuse.host
        url = url.replace(internal_host, public_host.rstrip("/"))
    return url


class SSEBroker:
    """Pub/sub для SSE-подписчиков. Единственное in-memory состояние."""

    def __init__(self) -> None:
        self._subscribers: dict[int, list[asyncio.Queue]] = {}

    def subscribe(self, task_id: int) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers.setdefault(task_id, []).append(queue)
        return queue

    def unsubscribe(self, task_id: int, queue: asyncio.Queue) -> None:
        subs = self._subscribers.get(task_id, [])
        self._subscribers[task_id] = [q for q in subs if q is not queue]

    def notify(self, task_id: int, event: dict) -> None:
        for queue in self._subscribers.get(task_id, []):
            queue.put_nowait(event)


def _process_single_passport(
    passport_path: Path,
    schema: dict,
    config: Config,
    parent_service: LLMService,
    cancel_event: threading.Event | None = None,
) -> dict | None:
    """Обработка одного паспорта. Вызывается в отдельном потоке.

    Каждый паспорт получает свой LLMService для thread-safety.
    """
    service = LLMService(config)
    service.current_trace = parent_service.current_trace
    service._span_stack = []

    service.start_span("passport", input={"pdf": passport_path.name})
    try:
        if cancel_event and cancel_event.is_set():
            raise TaskCancelledError()
        parsed = parse_pdf(service, passport_path)

        if cancel_event and cancel_event.is_set():
            raise TaskCancelledError()
        extracted = extract_attributes_chunked(
            service,
            schema["attributeRequirements"],
            parsed["pages"],
            config.pipeline.chunk_max_chars,
        )
        if not extracted:
            service.end_span(output={"failed": True})
            return None

        source_evidence = extracted.get("source_evidence")
        service.start_span("matching")
        try:
            match_results = [
                _match_attribute(service, attr, extracted, source_evidence)
                for attr in schema["attributeRequirements"]
            ]
        finally:
            service.end_span()

        result = {
            "name": passport_path.stem,
            "pdf_file": passport_path.name,
            "match_results": match_results,
        }
        service.end_span()
        return result
    except Exception as exc:
        logger.exception("Error processing %s", passport_path.name)
        service.end_span(output={"error": str(exc)})
        return {"_error": True, "name": passport_path.stem, "error": str(exc)}


async def _run_passports_parallel(
    passport_paths: list[Path],
    schema: dict,
    config: Config,
    service: LLMService,
    task_id: int,
    broker: SSEBroker,
    db_path: Path,
    cancel_event: threading.Event | None = None,
    progress_offset: int = 0,
    progress_weight: int = 100,
) -> list[dict]:
    """Параллельная обработка паспортов."""
    from server.db import update_task

    completed = 0
    total = len(passport_paths)
    suppliers: list[dict] = []
    failed: list[dict] = []
    lock = asyncio.Lock()

    async def process_one(path: Path):
        nonlocal completed
        if cancel_event and cancel_event.is_set():
            return
        result = await asyncio.to_thread(
            _process_single_passport,
            path,
            schema,
            config,
            service,
            cancel_event,
        )
        async with lock:
            completed += 1
            percent = progress_offset + int((completed / total) * progress_weight)
            broker.notify(task_id, {"event": "progress", "percent": percent})
            await update_task(db_path, task_id, progress=percent)
            if result and result.get("_error"):
                failed.append(result)
            elif result:
                suppliers.append(result)

    async with asyncio.TaskGroup() as tg:
        for passport_path in passport_paths:
            if cancel_event and cancel_event.is_set():
                break
            tg.create_task(process_one(passport_path))

    if cancel_event and cancel_event.is_set():
        raise TaskCancelledError()

    return suppliers, failed


async def _finalize(
    task_id: int,
    suppliers: list[dict],
    failed: list[dict],
    schema: dict,
    output_dir: Path,
    service: LLMService,
    broker: SSEBroker,
    db_path: Path,
    start_time: float,
) -> None:
    """Генерация отчёта и обновление статуса."""
    from server.db import update_task

    if not suppliers:
        if failed:
            failed_names = ", ".join(f["name"] for f in failed)
            error_msg = f"Обработка паспортов завершилась с ошибками: {failed_names}"
        else:
            error_msg = "Нет релевантных поставщиков"
        broker.notify(task_id, {"event": "error", "message": error_msg})
        await update_task(db_path, task_id, status="error", error=error_msg)
        return

    _recalculate_scores(suppliers)

    required_display_values = {
        attr["name"]: _format_required_value(attr)
        for attr in schema["attributeRequirements"]
    }
    report_path = output_dir / f"comparison_{task_id}.xlsx"

    service.start_span("report_generation")
    generate_report(
        report_path,
        schema["positionName"],
        schema["attributeRequirements"],
        required_display_values,
        suppliers,
    )
    service.end_span(output={"file": str(report_path)})

    duration = time.time() - start_time
    broker.notify(task_id, {"event": "done"})
    await update_task(
        db_path,
        task_id,
        status="completed",
        progress=100,
        finished_at=datetime.now(timezone.utc).isoformat(),
        duration_seconds=round(duration, 1),
        report_path=str(report_path),
    )


async def run_processing(
    task_id: int,
    schema: dict,
    passport_paths: list[Path],
    output_dir: Path,
    config: Config,
    db_path: Path,
    broker: SSEBroker,
) -> None:
    """Режим 'Структурированные': JSON -> параллельная обработка -> отчёт."""
    from server.db import update_task

    cancel_event = threading.Event()
    _cancel_events[task_id] = cancel_event

    broker.notify(task_id, {"event": "progress", "percent": 0})
    await update_task(db_path, task_id, status="running", progress=0)
    start_time = time.time()

    service = LLMService(config)
    service.start_trace(
        f"web: {schema['positionName'][:50]}",
        {"task_id": task_id, "pdfs": len(passport_paths)},
    )

    trace_url = _public_trace_url(service)
    if trace_url:
        await update_task(db_path, task_id, langfuse_trace_url=trace_url)
        broker.notify(task_id, {"event": "trace_url", "url": trace_url})

    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        suppliers, failed = await _run_passports_parallel(
            passport_paths,
            schema,
            config,
            service,
            task_id,
            broker,
            db_path,
            cancel_event,
        )
        await _finalize(
            task_id,
            suppliers,
            failed,
            schema,
            output_dir,
            service,
            broker,
            db_path,
            start_time,
        )
    except (TaskCancelledError, asyncio.CancelledError):
        broker.notify(task_id, {"event": "cancelled"})
        await update_task(db_path, task_id, status="cancelled")
        logger.info("Task %d cancelled by user", task_id)
    except Exception as exc:
        broker.notify(task_id, {"event": "error", "message": str(exc)})
        await update_task(db_path, task_id, status="error", error=str(exc))
        logger.exception("Processing failed for task %d", task_id)
    finally:
        _cancel_events.pop(task_id, None)
        service.end_trace()
        service.flush()


async def run_processing_unstructured(
    task_id: int,
    tu_pdf_path: Path,
    passport_paths: list[Path],
    output_dir: Path,
    requirements_dir: Path,
    config: Config,
    db_path: Path,
    broker: SSEBroker,
) -> None:
    """Режим 'Неструктурированные': TU -> JSON -> параллельная обработка -> отчёт.

    Единый trace на весь процесс (TU-парсинг + обработка паспортов).
    """
    from server.db import update_task
    from src.tu import parse_tu_requirements

    cancel_event = threading.Event()
    _cancel_events[task_id] = cancel_event

    broker.notify(task_id, {"event": "progress", "percent": 0})
    await update_task(db_path, task_id, status="running", progress=0)
    start_time = time.time()

    service = LLMService(config)
    service.start_trace(
        f"web-tu: {tu_pdf_path.stem[:50]}",
        {"task_id": task_id, "pdfs": len(passport_paths)},
    )

    trace_url = _public_trace_url(service)
    if trace_url:
        await update_task(db_path, task_id, langfuse_trace_url=trace_url)
        broker.notify(task_id, {"event": "trace_url", "url": trace_url})

    # TU parsing (~20%)
    try:
        result_path = await asyncio.to_thread(
            parse_tu_requirements,
            service=service,
            pdf_path=tu_pdf_path,
            output_dir=requirements_dir,
            chunk_max_chars=config.pipeline.chunk_max_chars,
            managed_trace=True,
        )
    except asyncio.CancelledError:
        broker.notify(task_id, {"event": "cancelled"})
        await update_task(db_path, task_id, status="cancelled")
        logger.info("Task %d cancelled by user during TU parsing", task_id)
        service.end_trace()
        service.flush()
        _cancel_events.pop(task_id, None)
        return
    except Exception as exc:
        broker.notify(task_id, {"event": "error", "message": f"TU parsing: {exc}"})
        await update_task(db_path, task_id, status="error", error=f"TU parsing: {exc}")
        service.end_trace()
        service.flush()
        _cancel_events.pop(task_id, None)
        return

    if cancel_event.is_set():
        broker.notify(task_id, {"event": "cancelled"})
        await update_task(db_path, task_id, status="cancelled")
        service.end_trace()
        service.flush()
        _cancel_events.pop(task_id, None)
        return

    if result_path is None:
        broker.notify(
            task_id, {"event": "error", "message": "Не удалось извлечь требования"}
        )
        await update_task(
            db_path, task_id, status="error", error="Не удалось извлечь требования"
        )
        service.end_trace()
        service.flush()
        _cancel_events.pop(task_id, None)
        return

    broker.notify(task_id, {"event": "progress", "percent": 20})
    await update_task(db_path, task_id, progress=20)

    with open(result_path, encoding="utf-8") as f:
        schema = json.load(f)

    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        suppliers, failed = await _run_passports_parallel(
            passport_paths,
            schema,
            config,
            service,
            task_id,
            broker,
            db_path,
            cancel_event,
            progress_offset=20,
            progress_weight=80,
        )
        await _finalize(
            task_id,
            suppliers,
            failed,
            schema,
            output_dir,
            service,
            broker,
            db_path,
            start_time,
        )
    except (TaskCancelledError, asyncio.CancelledError):
        broker.notify(task_id, {"event": "cancelled"})
        await update_task(db_path, task_id, status="cancelled")
        logger.info("Task %d cancelled by user", task_id)
    except Exception as exc:
        broker.notify(task_id, {"event": "error", "message": str(exc)})
        await update_task(db_path, task_id, status="error", error=str(exc))
    finally:
        _cancel_events.pop(task_id, None)
        service.end_trace()
        service.flush()
