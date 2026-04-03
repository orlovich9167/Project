"""Запуск обработки, статус, файлы, список процессов."""

import asyncio
import json
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from server.db import create_task, get_all_tasks, get_stats, get_task
from server.tasks import _cancel_events, run_processing, run_processing_unstructured


_STORAGE_LIMIT = 5 * 1024 * 1024 * 1024 * 1024  # 5 TB


def _get_dir_size(path: Path) -> int:
    """Recursively calculate directory size in bytes."""
    if not path.exists():
        return 0
    total = 0
    for entry in path.rglob("*"):
        if entry.is_file():
            total += entry.stat().st_size
    return total


def create_process_router() -> APIRouter:
    router = APIRouter()

    @router.get("/processes")
    async def list_processes(request: Request, limit: int = 10, offset: int = 0):
        return await get_all_tasks(
            request.app.state.db_path, limit=limit, offset=offset
        )

    @router.get("/stats")
    async def get_dashboard_stats(request: Request):
        data_dir = request.app.state.data_dir
        db_stats, uploads_size, output_size = await asyncio.gather(
            get_stats(request.app.state.db_path),
            asyncio.to_thread(_get_dir_size, data_dir / "uploads"),
            asyncio.to_thread(_get_dir_size, data_dir / "output"),
        )
        return {
            "total_matches": db_stats["total"],
            "today_matches": db_stats["today"],
            "storage_used": uploads_size + output_size,
            "storage_total": _STORAGE_LIMIT,
        }

    @router.post("/process")
    async def start_process(request: Request, body: dict):
        db_path = request.app.state.db_path
        data_dir = request.app.state.data_dir
        config = request.app.state.config
        broker = request.app.state.broker
        upload_dir = request.app.state.upload_dir

        requirements_file_id: str = body["requirements_file_id"]
        passport_file_ids: list[str] = body["passport_file_ids"]

        req_dir = upload_dir / requirements_file_id
        if not req_dir.exists():
            raise HTTPException(400, "Requirements file not found")

        req_files = [f for f in req_dir.iterdir() if f.is_file()]
        if not req_files:
            raise HTTPException(400, "Requirements directory is empty")
        req_file = req_files[0]
        req_type = "json" if req_file.suffix == ".json" else "pdf"

        passport_paths = []
        passport_names = []
        for pid in passport_file_ids:
            p_dir = upload_dir / pid
            if not p_dir.exists():
                raise HTTPException(400, f"Passport not found: {pid}")
            p_files = [f for f in p_dir.iterdir() if f.is_file()]
            if p_files:
                passport_paths.append(p_files[0])
                passport_names.append(p_files[0].name)

        task_id = await create_task(db_path, req_file.name, req_type, passport_names)

        # Copy files to task-owned directory
        task_dir = upload_dir / str(task_id)
        task_dir.mkdir(parents=True, exist_ok=True)
        dest_req = task_dir / req_file.name
        shutil.copy2(req_file, dest_req)

        passports_dir = task_dir / "passports"
        passports_dir.mkdir(exist_ok=True)
        final_paths = []
        for pp in passport_paths:
            dest = passports_dir / pp.name
            shutil.copy2(pp, dest)
            final_paths.append(dest)

        output_dir = data_dir / "output" / str(task_id)

        running_tasks = request.app.state.running_tasks

        def _on_done(t: asyncio.Task):
            running_tasks.pop(task_id, None)

        if req_type == "json":
            with open(dest_req, encoding="utf-8") as f:
                schema = json.load(f)
            task = asyncio.create_task(
                run_processing(
                    task_id,
                    schema,
                    final_paths,
                    output_dir,
                    config,
                    db_path,
                    broker,
                )
            )
        else:
            parsed_dir = data_dir / "parsed_requirements" / str(task_id)
            parsed_dir.mkdir(parents=True, exist_ok=True)
            task = asyncio.create_task(
                run_processing_unstructured(
                    task_id,
                    dest_req,
                    final_paths,
                    output_dir,
                    parsed_dir,
                    config,
                    db_path,
                    broker,
                )
            )

        running_tasks[task_id] = task
        task.add_done_callback(_on_done)

        return {"task_id": task_id, "log_url": None}

    @router.post("/process/{task_id}/cancel")
    async def cancel_process(request: Request, task_id: int):
        task = await get_task(request.app.state.db_path, task_id)
        if task is None:
            raise HTTPException(404, "Task not found")
        if task["status"] != "running":
            raise HTTPException(400, "Можно отменить только запущенную задачу")
        cancel_event = _cancel_events.get(task_id)
        if cancel_event:
            cancel_event.set()
        asyncio_task = request.app.state.running_tasks.get(task_id)
        if asyncio_task:
            asyncio_task.cancel()
        return {"status": "cancelling"}

    @router.get("/process/{task_id}/status")
    async def get_process_status(request: Request, task_id: int):
        task = await get_task(request.app.state.db_path, task_id)
        if task is None:
            raise HTTPException(404, "Task not found")
        return task

    @router.get("/process/{task_id}/files")
    async def get_process_files(request: Request, task_id: int):
        task = await get_task(request.app.state.db_path, task_id)
        if task is None:
            raise HTTPException(404, "Task not found")

        task_dir = request.app.state.upload_dir / str(task_id)
        requirements_info = None
        passports_list: list[dict] = []

        if task_dir.exists():
            for f in task_dir.iterdir():
                if f.is_file():
                    requirements_info = {
                        "name": f.name,
                        "type": task["requirements_type"],
                        "size": f.stat().st_size,
                    }
                elif f.is_dir() and f.name == "passports":
                    for p in sorted(f.iterdir()):
                        passports_list.append(
                            {"name": p.name, "size": p.stat().st_size}
                        )

        return {"requirements": requirements_info, "passports": passports_list}

    return router
