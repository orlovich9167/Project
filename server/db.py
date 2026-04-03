"""SQLite: инициализация и CRUD для tasks.

Два соединения: _writer для записей (сериализованные), _reader для чтений
(не блокируются записями благодаря WAL).
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id INTEGER PRIMARY KEY AUTOINCREMENT,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    finished_at TEXT,
    duration_seconds REAL,
    progress INTEGER DEFAULT 0,
    requirements_name TEXT,
    requirements_type TEXT,
    passport_names TEXT,
    passport_count INTEGER,
    langfuse_trace_url TEXT,
    report_path TEXT,
    error TEXT
)
"""

_writer: aiosqlite.Connection | None = None
_reader: aiosqlite.Connection | None = None


async def _init_conn(db_path: Path) -> aiosqlite.Connection:
    conn = await aiosqlite.connect(db_path)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA journal_mode=WAL")
    await conn.execute("PRAGMA busy_timeout=5000")
    return conn


async def init_db(db_path: Path) -> None:
    global _writer, _reader
    _writer = await _init_conn(db_path)
    await _writer.execute(_CREATE_TABLE)
    # Зависшие задачи: running/pending без активного процесса после рестарта сервера
    await _writer.execute(
        "UPDATE tasks SET status = 'error', error = 'Прервано перезапуском сервера' "
        "WHERE status IN ('running', 'pending')"
    )
    await _writer.commit()
    _reader = await _init_conn(db_path)


async def close_db() -> None:
    global _writer, _reader
    for conn in (_writer, _reader):
        if conn is not None:
            await conn.close()
    _writer = _reader = None


def _get_writer() -> aiosqlite.Connection:
    assert _writer is not None, "init_db() not called"
    return _writer


def _get_reader() -> aiosqlite.Connection:
    assert _reader is not None, "init_db() not called"
    return _reader


async def create_task(
    db_path: Path,
    requirements_name: str,
    requirements_type: str,
    passport_names: list[str],
) -> int:
    db = _get_writer()
    now = datetime.now(timezone.utc).isoformat()
    cursor = await db.execute(
        """INSERT INTO tasks (status, created_at, requirements_name,
           requirements_type, passport_names, passport_count)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            "pending",
            now,
            requirements_name,
            requirements_type,
            json.dumps(passport_names),
            len(passport_names),
        ),
    )
    await db.commit()
    assert cursor.lastrowid is not None
    return cursor.lastrowid


async def get_task(db_path: Path, task_id: int) -> dict | None:
    db = _get_reader()
    cursor = await db.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,))
    row = await cursor.fetchone()
    if row is None:
        return None
    result = dict(row)
    if result["passport_names"]:
        result["passport_names"] = json.loads(result["passport_names"])
    return result


async def get_all_tasks(db_path: Path, *, limit: int = 10, offset: int = 0) -> dict:
    db = _get_reader()
    cursor = await db.execute("SELECT COUNT(*) as cnt FROM tasks")
    total = (await cursor.fetchone())["cnt"]

    cursor = await db.execute(
        "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (limit, offset),
    )
    rows = await cursor.fetchall()
    tasks = []
    for row in rows:
        task = dict(row)
        if task["passport_names"]:
            task["passport_names"] = json.loads(task["passport_names"])
        tasks.append(task)
    return {"items": tasks, "total": total}


async def update_task(db_path: Path, task_id: int, **fields) -> None:
    if not fields:
        return
    db = _get_writer()
    set_clause = ", ".join(f"{key} = ?" for key in fields)
    values = list(fields.values())
    values.append(task_id)
    await db.execute(f"UPDATE tasks SET {set_clause} WHERE task_id = ?", values)
    await db.commit()



async def get_stats(db_path: Path) -> dict:
    db = _get_reader()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cursor = await db.execute(
        "SELECT COUNT(*) as total,"
        " COUNT(CASE WHEN DATE(created_at) = ? THEN 1 END) as today"
        " FROM tasks",
        (today,),
    )
    row = await cursor.fetchone()
    return {"total": row["total"], "today": row["today"]}
