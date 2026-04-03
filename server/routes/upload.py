"""Загрузка файлов: requirements (JSON/PDF) и passports (PDF)."""

import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, UploadFile


def create_upload_router() -> APIRouter:
    router = APIRouter()

    def _upload_dir(request: Request) -> Path:
        return request.app.state.upload_dir

    @router.post("/upload/requirements")
    async def upload_requirements(request: Request, file: UploadFile):
        filename = file.filename or "unknown"
        ext = Path(filename).suffix.lower()
        if ext not in (".json", ".pdf"):
            raise HTTPException(400, "Допустимы только .json или .pdf файлы")
        file_id = uuid.uuid4().hex[:12]
        save_dir = _upload_dir(request) / file_id
        save_dir.mkdir(parents=True, exist_ok=True)
        content = await file.read()
        (save_dir / filename).write_bytes(content)
        return {
            "file_id": file_id,
            "name": filename,
            "type": "json" if ext == ".json" else "pdf",
            "size": len(content),
        }

    @router.post("/upload/passports")
    async def upload_passports(request: Request, files: list[UploadFile]):
        upload_dir = _upload_dir(request)
        file_ids, names = [], []
        for f in files:
            fname = f.filename or "unknown.pdf"
            if Path(fname).suffix.lower() != ".pdf":
                raise HTTPException(400, f"Допустимы только .pdf: {fname}")
            file_id = uuid.uuid4().hex[:12]
            save_dir = upload_dir / file_id
            save_dir.mkdir(parents=True, exist_ok=True)
            content = await f.read()
            (save_dir / fname).write_bytes(content)
            file_ids.append(file_id)
            names.append(fname)
        return {"file_ids": file_ids, "names": names}

    return router
