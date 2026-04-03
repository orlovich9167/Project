"""SSE-стрим прогресса обработки."""

import asyncio
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from server.db import get_task


def create_progress_router() -> APIRouter:
    router = APIRouter()

    @router.get("/progress/{task_id}")
    async def progress_stream(request: Request, task_id: int):
        broker = request.app.state.broker
        db_path = request.app.state.db_path

        task = await get_task(db_path, task_id)
        if task is None:
            raise HTTPException(404, "Task not found")

        async def event_generator():
            queue = broker.subscribe(task_id)
            try:
                # Send current state
                if task.get("langfuse_trace_url"):
                    yield f"data: {json.dumps({'event': 'trace_url', 'url': task['langfuse_trace_url']})}\n\n"
                yield f"data: {json.dumps({'event': 'progress', 'percent': task['progress']})}\n\n"

                if task["status"] in ("completed", "error", "cancelled"):
                    if task["status"] == "completed":
                        yield f"data: {json.dumps({'event': 'done'})}\n\n"
                    elif task["status"] == "cancelled":
                        yield f"data: {json.dumps({'event': 'cancelled'})}\n\n"
                    else:
                        yield f"data: {json.dumps({'event': 'error', 'message': task.get('error', '')})}\n\n"
                    return

                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=30)
                        yield f"data: {json.dumps(event)}\n\n"
                        if event.get("event") in ("done", "error", "cancelled"):
                            break
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                broker.unsubscribe(task_id, queue)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return router
