"""FastAPI app: роутеры, lifespan, статика."""

import asyncio
import logging
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from server.db import init_db
from server.routes.process import create_process_router
from server.routes.progress import create_progress_router
from server.routes.report import create_report_router
from server.routes.upload import create_upload_router
from server.tasks import SSEBroker
from src.config import load_config

logger = logging.getLogger(__name__)

DATA_DIR = Path("data")
DB_PATH = DATA_DIR / "tasks.db"
CONFIG_PATH = Path("config.yaml")
FRONTEND_DIST = Path("frontend/dist")
CLEANUP_INTERVAL = 3600
ORPHAN_MAX_AGE = 3600


async def _cleanup_orphans(upload_dir: Path) -> None:
    """Удаляет загруженные файлы без привязки к task (UUID-named dirs older than 1h)."""
    if not upload_dir.exists():
        return
    now = time.time()
    for entry in upload_dir.iterdir():
        if not entry.is_dir():
            continue
        try:
            int(entry.name)
            continue  # task-owned directory
        except ValueError:
            pass
        if now - entry.stat().st_mtime > ORPHAN_MAX_AGE:
            shutil.rmtree(entry, ignore_errors=True)
            logger.info("Cleaned orphan upload: %s", entry.name)


@asynccontextmanager
async def lifespan(app: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    await init_db(DB_PATH)

    app.state.db_path = DB_PATH
    app.state.data_dir = DATA_DIR
    app.state.config = load_config(CONFIG_PATH)
    app.state.broker = SSEBroker()
    app.state.upload_dir = DATA_DIR / "uploads"
    app.state.running_tasks: dict[int, asyncio.Task] = {}

    async def cleanup_loop():
        while True:
            await asyncio.sleep(CLEANUP_INTERVAL)
            try:
                await _cleanup_orphans(app.state.upload_dir)
            except Exception:
                logger.exception("Cleanup error")

    cleanup_task = asyncio.create_task(cleanup_loop())
    yield
    cleanup_task.cancel()
    from server.db import close_db

    await close_db()


app = FastAPI(title="Сервис подбора предложений поставщиков", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# API routes BEFORE static mount
app.include_router(create_upload_router(), prefix="/api")
app.include_router(create_process_router(), prefix="/api")
app.include_router(create_progress_router(), prefix="/api")
app.include_router(create_report_router(), prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok"}


# Static files — Vue frontend (only if built)
if FRONTEND_DIST.exists():
    app.mount(
        "/assets",
        StaticFiles(directory=str(FRONTEND_DIST / "assets")),
        name="assets",
    )

    from fastapi.responses import FileResponse

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        """SPA fallback: отдаёт index.html для всех не-API маршрутов."""
        file_path = FRONTEND_DIST / full_path
        if file_path.is_file():
            return FileResponse(file_path)
        return FileResponse(FRONTEND_DIST / "index.html")
