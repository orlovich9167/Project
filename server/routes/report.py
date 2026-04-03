"""Скачивание XLSX-отчёта и JSON-данных."""

import json as json_mod
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from server.db import get_task


def create_report_router() -> APIRouter:
    router = APIRouter()

    @router.get("/report/{task_id}")
    async def download_report(request: Request, task_id: int):
        task = await get_task(request.app.state.db_path, task_id)
        if task is None:
            raise HTTPException(404, "Task not found")

        if task["status"] != "completed" or not task.get("report_path"):
            raise HTTPException(400, "Report not available")

        report_path = Path(task["report_path"])
        if not report_path.exists():
            raise HTTPException(404, "Report file not found")

        return FileResponse(
            report_path,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=report_path.name,
        )

    @router.get("/report/{task_id}/data")
    async def report_data(request: Request, task_id: int):
        task = await get_task(request.app.state.db_path, task_id)
        if task is None:
            raise HTTPException(404, "Task not found")

        if task["status"] != "completed" or not task.get("report_path"):
            raise HTTPException(400, "Report not available")

        report_path = Path(task["report_path"])
        json_path = report_path.with_name("report_data.json")
        if not json_path.exists():
            raise HTTPException(404, "Report data not found")

        data = json_mod.loads(json_path.read_text(encoding="utf-8"))
        return data

    @router.get("/report/{task_id}/pdf/{filename}")
    async def serve_passport_pdf(request: Request, task_id: int, filename: str):
        """Отдаёт PDF паспорта поставщика для просмотра в браузере."""
        if ".." in filename or "/" in filename:
            raise HTTPException(400, "Invalid filename")

        task = await get_task(request.app.state.db_path, task_id)
        if task is None:
            raise HTTPException(404, "Task not found")

        if task["status"] != "completed":
            raise HTTPException(400, "Task not completed")

        pdf_path = request.app.state.upload_dir / str(task_id) / "passports" / filename
        if not pdf_path.exists():
            raise HTTPException(404, "PDF not found")

        return FileResponse(pdf_path, media_type="application/pdf")

    return router
