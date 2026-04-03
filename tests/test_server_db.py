import asyncio

import pytest

from server.db import create_task, get_all_tasks, get_task, init_db, update_task


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def run():
    def _run(coro):
        return asyncio.run(coro)

    return _run


class TestDB:
    def test_create_and_get_task(self, db_path, run):
        run(init_db(db_path))
        task_id = run(
            create_task(
                db_path,
                requirements_name="req.json",
                requirements_type="json",
                passport_names=["s1.pdf", "s2.pdf"],
            )
        )
        assert isinstance(task_id, int)
        task = run(get_task(db_path, task_id))
        assert task["status"] == "pending"
        assert task["passport_count"] == 2

    def test_update_task(self, db_path, run):
        run(init_db(db_path))
        task_id = run(create_task(db_path, "req.json", "json", ["s1.pdf"]))
        run(update_task(db_path, task_id, status="running", progress=50))
        task = run(get_task(db_path, task_id))
        assert task["status"] == "running"
        assert task["progress"] == 50

    def test_get_all_tasks_ordered(self, db_path, run):
        run(init_db(db_path))
        run(create_task(db_path, "a.json", "json", ["s1.pdf"]))
        run(create_task(db_path, "b.pdf", "pdf", ["s2.pdf"]))
        result = run(get_all_tasks(db_path))
        tasks = result["items"]
        assert len(tasks) == 2
        assert tasks[0]["requirements_name"] == "b.pdf"
